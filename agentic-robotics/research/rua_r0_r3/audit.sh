set -eu
d=research/rua_r0_r3
src=research/rua24_dec13/final
python scripts/linux/rua-diagnostics.py "$d"/baseline.json >"$d"/baseline.log
timeout 4200 tail --pid=2290386 -f /dev/null
date
python scripts/linux/rua-diagnostics.py "$d"/paired.json --source "$src" --batch "$d"/r3 >"$d"/paired-metrics.log
python -m agentic_cap.scene_factory.dataset "$src" --trial "$d"/r3
python - <<'PY'
import h5py, json
from pathlib import Path
import numpy as np
d=Path('research/rua_r0_r3/r3')
man=json.loads((d/'train.manifest.json').read_text())
rows=json.loads((d/'audit.json').read_text())
seeds={r['seed'] for r in rows if r['reason']=='accepted' and r["split"]=='train'}
assert set(man['train_seeds'])==seeds and man['public_verified_only'] and man['offline_purity_audit']==1.0
with h5py.File(d/'train.h5') as f:
 assert len(f["data"])==len(seeds)
 for demo in f['data'].values():
  assert demo.attrs["seed"] in seeds
  for k in ('obs/agentview_rgb','obs/wrist_rgb','obs/qpos','obs/gripper_pos','obs/tcp_xyz','delta_eef_xyz','ticks','sim_times'):
   assert len(demo[k])==len(demo['actions']) and np.isfinite(demo[k][:]).all()
  print(demo.attrs['seed'], demo.attrs['language'], len(demo['actions']))
print('AUDIT OK')
PY
