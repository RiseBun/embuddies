python - <<'PY'
from agentic_cap.scene_factory.eua import *
root=Path('research/eua_loop_20261214/probe').resolve()
folder=root/'control'
spec=folder/'scene_spec.json'
ckpt=Path('research/sim2real_data_factory_v3_20261214/arm_b_full_dr/act_full_dr.pt')
scene=read(spec)
row=dict(name="control", offset_mm=0,scene_sha256=digest(spec),scene=str(spec),**score(folder,scene,ckpt))
report=dict(seed=scene["seed"],ckpt_sha256=digest(ckpt),results=[row])
write_report(root, report)
test_pair(root,ckpt,report,'qwen')
PY
