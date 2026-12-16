import time, json,subprocess,sys
from pathlib import Path
r=Path("research/rua24_dec13")
def done(p):
 try:
  data=json.loads((p/"report.json").read_text())
  return "error" in data or "status" in data
 except (OSError,ValueError):
  return False
while not all(done(r/("aligned" if i<5 else "")/f"s{i:02d}") for i in range(24)):
 time.sleep(15)
for m in ("dataset","acceptance"):
 subprocess.run([sys.executable,"-u","-m","agentic_cap.scene_factory."+m,str(r)],check=True)
print("FINISHED")
