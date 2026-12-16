python - <<'PY'
from pathlib import Path
import json
from agentic_cap.scene_factory.env_agent import build_and_validate_hybrid_scene
from agentic_cap.scene_factory.pipeline import ASSETS
p=Path('research/eua_loop_20261214/green')
design=json.loads(Path('research/eua_hybrid_e2e_20261214/design.json').read_text())
r=build_and_validate_hybrid_scene(design,libero_assets_root=ASSETS,out_dir=p,seed=6132,dr_level=1)
(p/'preflight.json').write_text(json.dumps(r,indent=2))
print(r)
PY
