set -eu
d=research/eua_loop_20261214
base="$d/probe/control"
ab=research/sim2real_data_factory_v3_20261214
python - <<'PY'
from agentic_cap.scene_factory.env_agent import build_and_validate_hybrid_scene
from agentic_cap.scene_factory.pipeline import ASSETS
from pathlib import Path
import hashlib,json
p=Path('research/eua_loop_20261214/probe/control')
p.mkdir(parents=True,exist_ok=False)
design=dict(procedural_assets=[],target_id="alphabet_soup",destination_id="plate",relation="on",extra_libero_props=["red_ramekin"],rationale="Fixed development control for the can-on-plate ACT student.")
r=build_and_validate_hybrid_scene(design,libero_assets_root=ASSETS,out_dir=p,seed=6131,dr_level=1,split='train')
(p/'preflight.json').write_text(json.dumps(r,indent=2))
print(r,flush=True)
PY
RUA_TRIAL=r3 node scripts/linux/run-libero-pilot.mjs --mode verified_v3 --factory-scene "$base"/scene_spec.json --seeds 6131 --max-decisions 9 --record-dataset --out "$base"/teacher >"$base"/teacher.log 2>&1 &
teacher=$!
python scripts/linux/eval-student-policy.py --ckpt "$ab"/arm_b_full_dr/act_full_dr.pt --suite scene_factory --v2s-scene "$base"/scene_spec.json --seeds 6131 --max-steps 560 --temporal-ensemble --out "$base"/student.json >"$base"/student.log 2>&1
echo 'student done';wait "$teacher"
echo 'teacher done'
