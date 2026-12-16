set -eu
d=research/rua_r0_r3
timeout 6000 tail --pid=2295692 -f /dev/null
date
python -u "$d"/paired-sync.py r3_sync --indices 15 3 --workers 1
date
