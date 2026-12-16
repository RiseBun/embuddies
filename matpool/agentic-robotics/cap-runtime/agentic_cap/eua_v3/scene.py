"""Branchable scene snapshots and persistent constraints on a shared support."""
import copy
from dataclasses import asdict
import json
import math
from pathlib import Path

from ..eua_v2.world_tools import DIRECTIONS, EUAWorldToolbox
from ..scene_factory.asset_spec import AssetSpec
from ..scene_factory.world_spec import PlacementNode, SupportSurface, TaskSpec, WorldSpec


class Scene:
    def __init__(self, folder, parent=None):
        self.folder = Path(folder)
        self.tb = EUAWorldToolbox(folder, world_id="eua3", live_viser_sync_url=None,
                                  memory_path=self.folder / "memory.json")
        self.links = {}
        self.kinds = {}
        if parent:
            state = json.loads((Path(parent) / "state.json").read_text())
            raw = state["world"]
            raw["placements"] = [PlacementNode(**x) for x in raw["placements"]]
            raw["surfaces"] = [SupportSurface(**x) for x in raw["surfaces"]]
            raw["task"] = TaskSpec(**raw["task"]) if raw["task"] else None
            self.tb.world = WorldSpec(**raw)
            self.tb.asset_specs = {k:AssetSpec(**v) for k,v in state["assets"].items()}
            self.links = state["links"]
            self.kinds = state["kinds"]
            self.tb.revision = state["revision"]

    def save(self):
        state = dict(world=asdict(self.tb.world), revision=self.tb.revision,
                     assets={k:asdict(v) for k,v in self.tb.asset_specs.items()},
                     links=self.links, kinds=self.kinds)
        (self.folder / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2))
        return self.tb._compile_spec_file("final")

    def graph(self):
        return dict(self.tb.tool_inspect_scene_graph(), links=self.links, kinds=self.kinds)

    def solve(self):
        tb = self.tb
        nodes = {p.object_id:p for p in tb.world.placements}
        pending = set(self.links)
        while pending:
            ready = sorted(k for k in pending if pending.isdisjoint(self.links[k]["anchors"]))
            if not ready:
                raise ValueError("Cycle in placement constraints")
            for key in ready:
                link = self.links[key]
                node = nodes[key]
                anchors = [nodes[k] for k in link["anchors"]]
                if any((a.parent_id,a.surface_name) != (node.parent_id,node.surface_name) for a in anchors):
                    raise ValueError("All linked objects must share one support surface")
                if link["relation"] == "between":
                    node.local_xy = [sum(v)/2 for v in zip(*(p.local_xy for p in anchors))]
                else:
                    _, yaw = tb.world.resolve_world_pose(node)
                    angle = yaw - node.yaw_rad
                    dx,dy = DIRECTIONS[link["relation"]]
                    c,s = math.cos(angle),math.sin(angle)
                    distance = link["distance_m"]
                    ax,ay = anchors[0].local_xy
                    node.local_xy = [ax+distance*(c*dx+s*dy),ay+distance*(c*dy-s*dx)]
                pending.remove(key)
        for key, link in self.links.items():
            node = nodes[key]
            conflict = tb._placement_conflict(node, *node.local_xy, link["clearance_m"])
            if conflict:
                raise ValueError(f"{key}: {conflict}")

    def edit(self, name, args):
        tb = self.tb
        original = copy.deepcopy((tb.world,tb.asset_specs,self.links,self.kinds,tb.revision,
                                  tb.last_physics_ok,tb.last_reachability))
        try:
            key = args.get("object_id") or args.get("fixture_id")
            if name in ("place_relative","between"):
                anchors = [args["anchor_id"]] if name == "place_relative" else [args["first"],args["second"]]
                if len(set([key]+anchors)) != len(anchors)+1:
                    raise ValueError("Use distinct IDs")
                relation = args["relation"] if name == "place_relative" else "between"
                distance = args["distance_m"] if name == "place_relative" else 0
                gap = args.get("clearance_m",0)
                if not 0 <= gap <= 1 or (name == "place_relative" and
                                        (relation not in DIRECTIONS or not 0 < distance <= 2)):
                    raise ValueError("Invalid direction or distance")
                self.links[key] = dict(anchors=anchors,relation=relation,distance_m=distance,clearance_m=gap)
            elif name == "unlink":
                self.links.pop(key)
            else:
                if name not in {"add_fixture","add_asset","move_object","remove_object",
                                "compose_blender_asset","define_task","repair_placement"}:
                    raise ValueError("Unregistered edit")
                if name in ("move_object","repair_placement") and key in self.links:
                    raise ValueError("First unlink this dependent or replace its relation")
                if name in ("add_asset","add_fixture","compose_blender_asset"):
                    if key in self.kinds:
                        raise ValueError("Existing ID. Use move_object or remove first")
                    self.kinds[key] = args.get("asset_type") or args.get("fixture_type") or "blender"
                if name == "remove_object":
                    self.links.pop(key,None)
                    self.kinds.pop(key,None)
                result = tb.execute_tool(name,args)
                if not result["ok"]:
                    raise ValueError(str(result.get("error",result))[:400])
                for part in result.get("parts",[]):
                    self.kinds.setdefault(part,"lid")
            self.solve()
            if tb.world == original[0] and self.links == original[2] and self.kinds == original[3]:
                tb.revision,tb.last_physics_ok,tb.last_reachability = original[4:]
                return {"ok":True,"revision":tb.revision,"unchanged":True}
            tb.revision = original[4]+1
            tb.last_physics_ok = False
            tb.last_reachability.clear()
            return {"ok":True,"revision":tb.revision}
        except Exception as e:
            (tb.world,tb.asset_specs,self.links,self.kinds,tb.revision,
             tb.last_physics_ok,tb.last_reachability) = original
            return {"ok":False,"error":str(e)[:400]}

    def check(self):
        tb = self.tb
        task = tb.world.task
        if not task:
            return {"ok":False,"error":"Define the task first"}
        self.solve()
        report = {"physics":tb.execute_tool("verify_physics",{})}
        if report["physics"]["ok"]:
            for name in (task.target_id,task.destination_id):
                tb.execute_tool("check_reachability",{"object_id":name})
        return {**tb.acceptance(), **report, "ik":copy.deepcopy(tb.last_reachability)}
