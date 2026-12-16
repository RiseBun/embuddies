"""Same visual scene and editing prompts for each model. No model-generated scoring."""
import base64
from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
from PIL import Image
from .gateway import Gateway, GatewayError
from ..eua_v2.world_tools import EUA_TOOL_SCHEMAS

MODELS = ["gpt-5.6-terra", "qwen3-vl-plus", "deepseek-v4-pro", "gpt-chat-latest",
          "deepseek-v4.1-flash", "qwen-max", "ZHIPU/GLM-5.4"]


def cases(folder):
    image = Image.open(folder / "eua_obs_step_09.png")
    buf = io.BytesIO()
    image.save(buf, format="JPEG", quality=85)
    url = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    tool = {"type":"function", "function":{"name":"inspect_view",
            "description":"Record observations of the supplied robot scene.",
            "parameters":{"type":"object","properties":{
                "cup_color":{"type":"string","enum":["red","green","blue","white"]},
                "cup_support":{"type":"string","enum":["shelf","table","drawer"]},
                "plate_blocker":{"type":"string","enum":["shelf","drawer","robot","none"]}},
                "required":["cup_color","cup_support","plate_blocker"]}}}
    edits = [t for t in EUA_TOOL_SCHEMAS if t["function"]["name"] in
             {"place_relative","move_object","repair_placement","remove_object","add_asset"}]
    return [
        ("vision", [{"type":"text","text":"Inspect the left image. Which object appears to overlap the plate? Identify the mug color and its support. Call inspect_view once."},
                    {"type":"image_url","image_url":{"url":url}}], [tool], "inspect_view",
         dict(cup_color="blue", cup_support="shelf", plate_blocker="shelf")),
        ("relative", "已有桌面汤罐 can 和盘子 dish。盘子固定，将汤罐移到盘子左侧 18 厘米（中心距），用一次相对关系工具调用完成。", edits,
         "place_relative",dict(object_id="can",anchor_id="dish",relation="left_of",distance_m=.18)),
        ("repair", "桌面盘子 dest_plate 与固定货架 kitchen_shelf 穿透9.6毫米。仅移动盘子，使用一次自动选位工具，在原位置附近搜索间隙至少5毫米的合法位置。", edits,
         "repair_placement",dict(object_id="dest_plate",clearance_m=.005)),
    ]


def probe(model, suite):
    gateway = Gateway(model)
    rows = []
    for case, content, tools, name, expected in suite:
        row = {"case":case, "pass":False}
        try:
            calls = gateway.call([{"role":"user", "content":content}], tools)
            if len(calls) == 1:
                fn = calls[0]["function"]
                args = json.loads(fn["arguments"])
                if fn["name"] == "repair_placement":
                    args.setdefault("clearance_m", .005)
                row["tool"] = fn["name"]
                row["pass"] = fn["name"] == name and all(args.get(k) == v for k,v in expected.items())
        except (GatewayError, KeyError, ValueError, TypeError, AttributeError) as e:
            row["error"] = str(e) if isinstance(e, GatewayError) else type(e).__name__
        rows.append(dict(row, **gateway.calls[-1]))
    print(model, [r["pass"] for r in rows], round(sum(r["seconds"] for r in rows),2), flush=True)
    return model, rows


if __name__ == "__main__":
    import sys
    suite = cases(Path(sys.argv[1]))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = dict(pool.map(lambda name: probe(name, suite), MODELS))
    Path(sys.argv[2]).write_text(json.dumps(results, indent=2))
