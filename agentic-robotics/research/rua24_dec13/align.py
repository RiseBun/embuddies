from agentic_cap.scene_factory.batch import execute
import json,time
from pathlib import Path
root=Path("research/rua24_dec13")
plan=json.loads((root/"plan.json").read_text())
aligned=root/"aligned"
aligned.mkdir()
for row in plan:
    scene=root/f"s{row['index']:02d}"
    if not (scene/"scene_spec.json").exists() or json.loads((scene/"scene_spec.json").read_text())["table"].get("offset")==[0,0,.9]:
        continue
    while len(list(root.glob("s??/report.json"))) < 23:
        time.sleep(20)
    execute(aligned,row)
