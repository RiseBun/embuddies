set -u
cd ../robotics-reference/eua
for r in HorizonRobotics/EmbodiedGen NVlabs/sage Rongxuan-Zhou/mujoco-mcp-server gym-anything/robotics nepfaff/scenesmith;do 
 (set -e; n=${r#*/}; sha=$(git -C "$n" rev-parse --verify HEAD 2>/dev/null || curl -fsSL --max-time 30 "https://api.github.com/repos/$r/commits/HEAD" | python -c 'import sys,json; print(json.load(sys.stdin)["sha"])')
 echo "$r $sha"
 curl --max-filesize 250000000 -fLsS --max-time 135 "https://codeload.github.com/$r/tar.gz/$sha" -o "$n-$sha.tar.gz"
 mkdir -p "$n-$sha"
 tar -xzf "$n-$sha.tar.gz" --strip-components=1 --no-same-owner -C "$n-$sha" --wildcards '*.py' '*/README.md' 
 echo "done $n") &
done
wait
