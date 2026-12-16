set -eu
d=research/rua_r0_r3
timeout 5400 tail --pid=2290386 -f /dev/null
date
sha256sum -c "$d"/control.sha256
python -u scripts/linux/rua-paired.py base r3 --source "$d"/holdout --out "$d"/test --workers 3
date
python -u scripts/linux/rua-paired.py r1 r2 --indices 2 3 6 21 --workers 3
date
