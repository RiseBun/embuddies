set -u
export GIT_TERMINAL_PROMPT=0 GIT_LFS_SKIP_SMUDGE=1
cd ../robotics-reference/eua
for name in HorizonRobotics/EmbodiedGen NVlabs/sage Rongxuan-Zhou/mujoco-mcp-server gym-anything/robotics nepfaff/scenesmith; do
 dest="${name#*/}"
 if [ ! -e "$dest" ];then
 timeout 125 git clone --filter=blob:none --depth=1 --sparse "https://github.com/$name.git" "$dest" || echo "failed $name"
 fi
 git -C "$dest" log -1 --format="%h %s"
done
