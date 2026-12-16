"""Generate XY variants without another model call, revalidate, and deduplicate actions."""
import hashlib
import json
import math
from pathlib import Path
from tempfile import mkdtemp

from .agent import ROOT, trial
from .scene import Scene


def digest(path):
    import h5py
    with h5py.File(path, "r") as h5:
        return hashlib.sha256(h5["data/demo_0/actions"][:].tobytes()).hexdigest()


def variants(parent, anchor, positions, collect=True):
    parent = Path(parent)
    if not json.loads((parent/"report.json").read_text()).get("approved"):
        raise ValueError("Use an approved parent")
    if not 1 <= len(positions) <= 32:
        raise ValueError("Specify 1 to 32 XY pairs")
    for xy in positions:
        if len(xy) != 2 or not all(math.isfinite(v) for v in xy):
            raise ValueError("Invalid XY pair")
    folder = Path(mkdtemp(dir=ROOT.resolve(),prefix="batch_"))
    print(folder,flush=True)
    known = set()
    original = parent / "demonstration.h5"
    if original.exists():
        known.add(digest(original))
    rows = []
    for i, (x,y) in enumerate(positions):
        dest = folder / f"variant_{i:02d}"
        scene = Scene(dest, parent)
        row = dict(xy=[x,y],demo_saved=False)
        rows.append(row)
        edit = scene.edit("move_object",dict(object_id=anchor, local_x=x,local_y=y))
        row["edit"] = edit
        if edit["ok"] and not edit.get("unchanged"):
            row["validation"] = scene.check()
            spec = scene.save()
            if row["validation"]["ok"] and collect:
                result = trial(dest,spec)
                row["episode"] = result
                if result["demo_saved"]:
                    path = dest/"demonstration.h5"
                    key = digest(path)
                    row["action_sha256"] = key
                    if key in known:
                        path.unlink()
                        result.update(demo_saved=False, duplicate=True)
                        result.pop("path",None)
                        (dest/"episode.json").write_text(json.dumps(result,indent=2))
                    else:
                        known.add(key)
                        row["demo_saved"] = True
        report = dict(parent=parent.name,anchor=anchor,requested=len(positions),
                      unique_demos=sum(r["demo_saved"] for r in rows),rows=rows)
        (folder/"batch.json").write_text(json.dumps(report,indent=2,default=str))
        print(i, row["xy"], row["demo_saved"],flush=True)
    return report
