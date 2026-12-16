from agentic_cap.scene_factory.eua import *
from statistics import mean
import numpy as np
d=Path("research/eua_loop_20261214").resolve()
out=d/"deliver"
out.mkdir(exist_ok=True)
ckpt=Path("research/sim2real_data_factory_v3_20261214/arm_b_full_dr/act_full_dr.pt")
allrows=[]
runs=[]
for name in ["probe","hybrid"]:
    root=d/name
    report=read(root/"report.json")
    assert digest(ckpt)==report["ckpt_sha256"]
    assert len(report["results"])==3
    control=read(root/"control/scene_spec.json")
    for row in report["results"]:
        folder=root/row["name"]
        spec=folder/"scene_spec.json"
        scene=read(spec)
        assert digest(spec)==row["scene_sha256"]
        if row["offset_mm"]:
            assert scene==edit(control,report["plan"]["axis"],row["offset_mm"])
        pre=read(folder/"preflight.json")
        assert pre["settled"] and len(pre["preflight"])==2
        if row["label"]!="error":
            audit=score(folder,scene,ckpt)
            for key,value in audit.items():
                assert row.get(key,value)==value,(key,row.get(key),value)
            row.update(audit)
        print(name,row["name"],row["label"],row.get("quality_issue"),row.get("phase"),row.get("teacher_sec"))
        allrows.append(dict(group=name,seed=scene["seed"],axis=report["plan"]["axis"],**row))
    write_report(root,report)
    for r in read(root/"curriculum.json")["review_candidates"]:
        runs.append(root/r["name"]/"teacher/arm_verified_v3")
    save(out/(name+".json"),report)
save(out/'results.json',dict(ckpt_sha256=digest(ckpt),results=allrows,review_count=len(runs)))
print("avg",mean(x["teacher_sec"] for x in allrows if "teacher_sec" in x))
dest=out/'eua_review.h5'
if not dest.exists():
    subprocess.run([sys.executable,'scripts/linux/build-curation-dataset.py','--runs',*runs,'--out',dest,'--max-grip-flips','2'],check=True)
by_id={r["episode_id"]:r for r in allrows if r["label"]=="teacher_only" and r["quality_issue"] is None}
with h5py.File(dest,"r+") as f:
    assert len(f["data"])==len(by_id)
    for demo in f["data"].values():
        row=by_id[demo.attrs['episode_id']]
        for key in ("scene_sha256","axis","offset_mm","group","raw_sha256"):
            demo.attrs[key]=row[key]
        assert np.isfinite(demo["actions"][:]).all()
        assert len(demo["actions"])==len(demo["obs/agentview_rgb"])==len(demo["obs/wrist_rgb"])
    print("curated steps",f.attrs['total_steps'])

