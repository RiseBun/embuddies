set -eu
d=research/rua_r0_r3
timeout 7200 tail --pid=2295692 -f /dev/null
date
python -u "$d"/paired-sync.py r3_sync --indices 1 4 --workers 2
date
