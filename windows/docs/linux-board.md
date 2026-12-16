# Linux 板子本机工作台

部署位置：`user@thor`，源码在 `/home/li/projects/agentic-robotics`。
板子是 Ubuntu 24.04 / ARM64 / NVIDIA Thor / CUDA 13.2。

## 日常使用

在板子的应用菜单打开 **Agentic Robotics**，或在板子浏览器打开
**http://127.0.0.1:8787**。选择场景，输入方块目标，开始任务。
停止、换目标、事件与代码查看、记录导出沿用同一个工作台。

浏览器、任务编排、MuJoCo 仿真、SAM3、Contact GraspNet 与 PyRoKi 均在板子。
主模型沿用配置的模型 API；这次迁移不包含离线部署主语言模型。
SSH 仅用于这次迁移和维护，日常任务没有 Windows 进程或 SSH 隧道依赖。

## 文件与服务

| 内容 | 板子路径或地址 |
|---|---|
| 源码与 Git 历史 | `/home/li/projects/agentic-robotics` |
| Python 环境 | `/home/li/projects/agentic-robotics/.venv` |
| Node | `/home/li/.local/share/agentic-robotics/tools/node/bin/node` |
| 网页 | `127.0.0.1:8787` |
| CaP Runtime | `127.0.0.1:8120` |
| SAM3 / 抓取 / IK | `127.0.0.1:8114` / `8115` / `8116` |
| 工作台配置与任务 | `/home/li/.local/share/agentic-robotics/data` |
| 物理执行记录 | `/home/li/.local/share/agentic-robotics/robot-records` |
| 服务日志 | `/home/li/.local/share/agentic-robotics/logs` |
| 用户服务 | `/home/li/.config/systemd/user/agentic-*.service` |

服务绑定回环地址；无需打开板子的防火墙端口。在其他电脑访问其 Tailscale IP
不会打开工作台。

Windows 源码及旧用户数据保留；当前未提交的架构改动也已复制。
模型密钥在迁移中解密后经已认证 SSH 输入流重新写入板子的加密存储，
没有复用 Windows 密文。密钥与本机加密 key 均不进入 Git。

## 本机维护

```bash
cd /home/li/projects/agentic-robotics
systemctl --user status agentic-robotics-web agentic-cap-runtime
tail -n 60 ~/.local/share/agentic-robotics/logs/runtime.log
```

修改前端后重建；修改 Python 或编排代码后，先停止并结束任务，再重启对应服务：

```bash
export PATH="$HOME/.local/share/agentic-robotics/tools/node/bin:$PATH"
cd /home/li/projects/agentic-robotics/frontend
npm run build
systemctl --user restart agentic-robotics-web
systemctl --user restart agentic-cap-runtime
```

注册服务用 `python3 scripts/linux/install-user-services.py`。此脚本只启用网页；
真实依赖和三个推理服务验收后再启用 Runtime：

```bash
systemctl --user enable --now agentic-cap-runtime.service
```

Runtime 启动会等待三个本地推理服务，最长 180 秒；失败查看各自日志。
服务重启不重放任务或代码。服务在用户登录后启动。

## ARM64 依赖

没有复制 x86 虚拟环境。保留 CaP-X 原锁文件，单独使用
`scripts/linux/install-simulation.py` 和 `requirements-simulation.txt` 安装当前执行路径，
不安装训练与 x86 专属组件。Thor 先安装 CUDA 对应版本：

```bash
.venv/bin/python -m pip install torch==2.13.0+cu132 torchvision==0.28.0+cu132 \
  --index-url https://download.pytorch.org/whl/cu132
.venv/bin/python scripts/linux/install-simulation.py
```

需要已迁入的 CaP-X、SAM3、Contact GraspNet、PyRoKi、jaxls 与 Panda 描述资源。
SAM3 的 SHA256 必须是
`9999e2341ceef5e136daa386eecb55cb414446a00ac2b55eb2dfd2f7c3cf8c9e`。

相对原 IAC 环境的主要版本变化为 PyTorch 2.9.1 → 2.13.0+cu132、
torchvision 0.24.1 → 0.28.0+cu132、Open3D 0.19 → 0.20（ARM64 wheel）。
JAX 0.4.29、MuJoCo 3.5.0、NumPy 1.26.4、SciPy 1.15.3 和 Matplotlib 3.10.8 保持原版本。
pyrender 使用与 IAC 相同的 0.1.45 / PyOpenGL 3.1.6 组合，单独忽略其过时的
PyOpenGL 精确依赖元数据；不声称全量上游依赖满足 `pip check`。

SAM3 的图像推理导入链会导入训练数据类，并意外要求 ARM64 没有 wheel 的
视频解码器 decord。`optional-sam3-video.py` 仅把该导入延迟到实际读取视频的分支；
没有伪造模块、修改权重或替换图像推理。视频训练仍需另装真实 decord。

## 测试边界

迁移初始版本在板子通过 Python **234** 项、Node **97** 项。
前端在板子通过 9 项测试及构建（含 TypeScript 检查）。
这些属于接口与逻辑验证，不代表真实物理任务成功。

`scripts/linux/smoke-browser.mjs` 检查本机浏览器入口；加 `--run-task` 会使用
现有主模型和真实 Runtime 提交一次抬起任务、截图并导出，然后关闭场景。
执行前要求没有其他活动场景。结果保存在 `.tmp/linux-browser-smoke`，
任务失败会如实记录，不改验证阈值。

2026-11-21 板子迁移验收：

| 检查 | 结果 |
|---|---|
| 最终依赖下的逻辑测试 | Python 234、Node 97、前端 9 项通过 |
| 真实浏览器 | 页面和设置可用；无 JavaScript 错误 |
| 任务导出按钮 | 浏览器成功下载约 2.24 MB 的 JSON 任务包，含 Runtime ZIP |
| 真实主模型 + 本地 CaP | 抬起任务公开确认成功；3 次决策、7 次调用、122 个运动步，任务完成时 25.38 秒 |
| 固定程序 / 开发种子 12 | 抬起、堆叠独立物理验收通过；重堆叠未完成、公开 `unknown`，无错误完成声明 |
| 持续仿真 | 三个场景等待约 5 秒，仿真各推进约 5 秒，倍率 0.999 左右 |
| 每场景环境重置 | 各 1 次创建，恢复没有重置 |

这是迁移验收，不是新种子对照或成功率结论。保留第一轮绘图库兼容失败；
固定 Matplotlib 后使用新目录运行第二轮，没有覆盖失败结果。
重堆叠的证据/恢复不足仍属系统能力缺口；迁移没有解决它。

板子原始证据：`.tmp/thor-fixed-v1`、`.tmp/thor-fixed-v2`（含独立评测）、
`.tmp/thor-browser-ui-v1`、`.tmp/thor-browser-task-v1`（主模型流程、截图和导出）、
`.tmp/thor-browser-download-v1`（导出按钮验收）。
