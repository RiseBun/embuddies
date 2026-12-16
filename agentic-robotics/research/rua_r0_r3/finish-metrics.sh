set -eu
d=research/rua_r0_r3
src=research/rua24_dec13/final
run_report() {
 file=$1
 shift
 python scripts/linux/rua-diagnostics.py "$d/$file.json" "$@" >"$d/$file-metrics.log"
 echo "$file OK";date
}
for i in {1..210}; do
 if [[ $(find "$d/test" -name 'ep_t*.json'|wc -l) = 12 ]];then break;fi
 sleep 10
done
run_report holdout --source "$d"/holdout --reference "$d"/test/base --batch "$d"/test/r3
timeout 4200 tail --pid=2295692 -f /dev/null
run_report r1 --source "$src" --batch "$d"/r1 --indices 2 3 6 21
run_report r2 --source "$src" --batch "$d"/r2 --reference "$d"/r1 --indices 2 3 6 21
run_report r3_subset --source "$src" --batch "$d"/r3 --reference "$d"/r2 --indices 2 3 6 21
timeout 2700 tail --pid=2299968 -f /dev/null
timeout 2700 tail --pid=2308443 -f /dev/null
run_report sync --source "$src" --batch "$d"/r3_sync --reference "$d"/r3 --indices 1 3 4 15
python "$d"/tables.py
