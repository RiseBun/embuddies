export GIT_TERMINAL_PROMPT=0 GIT_LFS_SKIP_SMUDGE=1
cd ../robotics-reference/eua
for r in HorizonRobotics/EmbodiedGen NVlabs/sage Rongxuan-Zhou/mujoco-mcp-server gym-anything/robotics nepfaff/scenesmith;do 
 (n=${r#*/};timeout 115 git -c http.version=HTTP/1.1 clone --depth 1 --single-branch "https://github.com/$r.git" "$n-src" && git -C "$n-src" log -1 --format='%h %s') &
done
wait
