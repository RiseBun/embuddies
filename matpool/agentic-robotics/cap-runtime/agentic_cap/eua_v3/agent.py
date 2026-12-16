"""EUA 3.0: versioned editing, deterministic checks, visual review and independent trial."""
import copy
import json
import re
import time
from pathlib import Path
from tempfile import mkdtemp
from ..eua_v2.world_tools import EUA_TOOL_SCHEMAS
from ..eua_v2.core import trial
from .gateway import Gateway, GatewayError
from .scene import Scene

ROOT = Path("research/eua3")
EDITS = {"add_fixture","add_asset","move_object","remove_object","define_task",
         "repair_placement","compose_blender_asset","place_relative"}


def function(name, description, keys=()):
    return {"type":"function","function":{"name":name,"description":description,
            "parameters":{"type":"object","properties":{k:{"type":"string"} for k in keys},
                          "required":list(keys)}}}


TOOLS = [copy.deepcopy(t) for t in EUA_TOOL_SCHEMAS if t["function"]["name"] in EDITS] + [
    function("between","Persistently center object_id between first and second on the same surface.",
             ("object_id","first","second")),
    function("unlink","Remove the object's persistent constraint, retaining its current position.", ("object_id",)),
    function("review","Render both cameras and check physics and both task endpoints. Call after edits."),
    function("finish","Approve the current reviewed scene for independent trial execution."),
]
for tool in TOOLS:
    if tool["function"]["name"] == "place_relative":
        tool["function"]["description"] = ("Persist same-surface center distance and direction until unlink. "
                                           "World +X right, +Y behind. Distances in metres.")
PROMPT = """You edit tabletop robotics scenes. Use only tool calls. Group independent tool calls in order.
Use the supplied inventory. Preserve unspecified objects, task and poses when editing an existing scene.
Use short ASCII IDs. Distances are center-to-center in metres. World +X right and +Y behind.
IMPORTANT: place_relative creates a PERSISTENT link. A later anchor move also moves dependents.
Use place_relative to replace a link or unlink before independent moves. between binds to the midpoint.
For Panda tasks prefer central x [-0.13,0.10], y [-0.18,0.18]. Use plate ID type plate.
Keep a single target and a distinct destination object. Use on for plates, inside for basket.
Add or edit objects, define the task if needed, then call review. Inspect both images and check the graph.
If there is overlap repair only the offending tabletop object with repair_placement or move_object.
Do not finish until a successful review meeting the user's constraints. Then call finish alone.
Never invent missing assets or claim an action succeeded. Do not output prose."""


def public(obj):
    if isinstance(obj, dict):
        return {k:public(v) for k,v in obj.items() if k not in {"spec_path","image_path","_image_b64"}}
    if isinstance(obj, list):
        return [public(x) for x in obj]
    if isinstance(obj,str):
        return re.sub(r"/(?:root|home|tmp)/[^\s'\"]+", "[local]", obj)
    return obj


def run(goal, model=None, parent=None, max_turns=8, collect=True, gateway=None):
    provider = gateway or Gateway(model)
    ROOT.mkdir(exist_ok=True, parents=True)
    folder = Path(mkdtemp(dir=ROOT.resolve(),prefix="scene_"))
    print(folder.name,provider.model,flush=True)
    scene = Scene(folder, parent)
    tb = scene.tb
    report = dict(version="3.0",model=provider.model,goal=goal,parent=parent.name if parent else None,
                  calls=provider.calls,events=[],approved=False,scene_id=folder.name)
    start = time.monotonic()
    feedback = []
    picture = None
    reviewed = None
    attempted = None
    inventory = tb.tool_list_available_assets()
    try:
        for turn in range(1,max_turns+1):
            state = dict(inventory=inventory, graph=scene.graph(), previous=feedback, revision=tb.revision,
                         reviewed=reviewed == tb.revision)
            text = json.dumps(public(state),ensure_ascii=False) + "\nUSER REQUEST: " + goal
            if reviewed == tb.revision:
                text += ("\nFINAL VISUAL REVIEW: the current revision passed physics and both IK tests."
                         " If the graph and image meet the request, call finish now. Otherwise edit the discrepancy.")
                available = [t for t in TOOLS if t["function"]["name"] != "review"]
            elif attempted == tb.revision:
                text += ("\nREVIEW ALREADY COMPLETED AND FAILED for this revision. "
                         "Repair now using the error details. Use repair_placement on a colliding tabletop item.")
                available = [t for t in TOOLS if t["function"]["name"] not in {"review","finish"}]
            else:
                text += "\nEdit only outstanding details. Once ready, call review."
                available = [t for t in TOOLS if t["function"]["name"] != "finish"]
            if feedback and any(isinstance(f,dict) and f["result"].get("unchanged") for f in feedback):
                text += " Repeated edit had no effect. Do not repeat. Use review if correct."
            content = [{"type":"text","text":text}]
            if picture:
                content.append({"type":"image_url","image_url":{"url":"data:image/jpeg;base64,"+picture}})
            calls = provider.call([{"role":"system","content":PROMPT},
                                   {"role":"user","content":content if picture else text}], available)
            feedback = []
            if not calls:
                feedback.append("Use a registered tool. If reviewed and correct call finish.")
            for call in calls[:16]:
                fn = call.get("function") or {}
                name = fn.get("name")
                args = {}
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                    if not isinstance(args,dict) or name not in {t["function"]["name"] for t in available}:
                        raise ValueError("Invalid tool or arguments")
                    if name == "review":
                        if attempted == tb.revision:
                            raise ValueError("Edit this revision before reviewing again")
                        attempted = tb.revision
                        obs = tb.execute_tool("observe_world",{})
                        picture = obs.pop("_image_b64",None)
                        if not picture or obs.get("preview_only"):
                            result = {"ok":False,"diagnostic":obs}
                        else:
                            result = scene.check()
                            result["image_path"] = obs["image_path"]
                        reviewed = tb.revision if result["ok"] else None
                    elif name == "finish":
                        ok = reviewed == tb.revision and tb.acceptance()["ok"] and len(calls)==1
                        result = {"ok":ok,"action":"finish" if ok else "Review current revision and finish alone"}
                        report["approved"] = ok
                    else:
                        result = scene.edit(name,args)
                        if result["ok"] and not result.get("unchanged"):
                            picture = reviewed = None
                except (ValueError, KeyError, TypeError) as exc:
                    result = {"ok":False,"error":str(exc)[:240]}
                feedback.append({"tool":name,"args":args,"result":result})
                report["events"].append(dict(turn=turn,tool=name,args=args,result=result))
                print(turn,name,result["ok"],flush=True)
            if report["approved"]:
                break
    except GatewayError as exc:
        report["gateway_error"] = str(exc)
    finally:
        spec = scene.save()
        report["acceptance"] = tb.acceptance()
        report["planning_seconds"] = round(time.monotonic()-start,2)
        path = folder / "report.json"
        path.write_text(json.dumps(report,indent=2,ensure_ascii=False))
    if report["approved"] and collect:
        report["demo"] = trial(folder,spec)
        path.write_text(json.dumps(report,indent=2,ensure_ascii=False))
    return report
