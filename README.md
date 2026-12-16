# embuddies

EUA 与 RUA 机器人研究项目，包含环境生成、技能执行、闭环评估和反事实实验代码。

## 目录

- [主项目](agentic-robotics/README.md) 包含 CaP Runtime、Studio、前端和实验脚本。
- [实验记录](agentic-robotics/research/) 包含选定的实验脚本和已归档的研究结果。
- [MatPool](matpool/) 和 [Windows](windows/) 保留不同节点上的代码与补充文件，以主项目为默认入口。
- [环境清单](envs/) 记录原环境的软件包版本。不同架构的清单应分别使用。

## Linux 服务

在仓库根目录执行。需要预先准备 Python 环境、NVIDIA 驱动、EGL、MuJoCo、RoboCasa 与场景资产。请按 activate.sh 或 activate312.sh 中的路径放置外部依赖，另见[依赖说明](agentic-robotics/docs/dependencies.md)。

~~~bash
bash start-studio.sh
curl -fsS http://127.0.0.1:8125/health
curl -fsS http://127.0.0.1:8090/api/state
~~~

在独立终端中启动本地推理。请先将 vLLM 安装至 vllm-venv，并将 Qwen/Qwen3.8-27B-FP8 放在 agentic-robotics/models/qwen3.8-27b-fp8。默认显存预算按 H200 设置。

~~~bash
bash serve-qwen-h200.sh
~~~

模型加载后检查 http://127.0.0.1:8000/v1/models 。仓库不包含模型、虚拟环境、外部仿真资产或原始训练数据。部署脚本须根据本机路径及显存调整。
