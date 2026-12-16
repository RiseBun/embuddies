"""One JSON request per process. Revisions never overwrite an earlier run."""
import json
import re
import sys
from .agent import run, ROOT


def main():
    req = json.load(sys.stdin)
    goal = req.get("goal","").strip()
    if not goal:
        raise SystemExit("A scene request is required")
    parent = req.get("parent")
    if parent:
        if not re.fullmatch("scene_[a-z0-9_]+",parent) or not (ROOT/parent/"state.json").is_file():
            raise SystemExit("Unknown parent scene")
        parent = ROOT / parent
    if "positions" in req:
        from .variants import variants
        if not parent:
            raise SystemExit("Select a parent scene for batch editing")
        report = variants(parent,req["anchor"],req["positions"],collect=not req.get("preview"))
        print("Unique demonstrations:",report["unique_demos"])
        return 0 if req.get("preview") or report["unique_demos"] else 2
    r = run(goal,model=req.get("model"),parent=parent or None,collect=not req.get("preview"))
    print(json.dumps({k:r[k] for k in ("scene_id","model","approved","planning_seconds","acceptance")}))
    if not r["approved"]:
        print(r.get("gateway_error","Not approved. Inspect report.json before editing this draft."))
        return 1
    if "demo" in r:
        print(json.dumps(r["demo"]))
        if not r["demo"]["demo_saved"]:
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
