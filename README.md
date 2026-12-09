# WebGamePlay Harbor

用真实网页游戏评测多模态模型：模型看截图、决定下一步，通过一套通用 GUI MCP 操作离线浏览器；Harbor 在同一局中读取游戏原生状态，给出分数。仓库包含两个可复现的任务，以及从更多游戏中自动构建评测任务的实验。

![模型经 GUI 操作离线游戏，独立 verifier 从游戏原生状态判分；下方为批量构建任务的流程](docs/media/overview.svg)

## 58 秒看四局模型试玩

[![推箱子、ARCFIRE 和两局魔方的实机画面，点击播放轨迹节选](docs/media/agent-rollouts.jpg)](docs/media/agent-rollouts.mp4)

[播放 MP4](docs/media/agent-rollouts.mp4) · [剪辑片段、GUI 步骤与原生终态](docs/media/agent-rollouts.json)

| 时间 | 模型的操作 | Harbor 结果 |
|---|---|---|
| 00:00 | Kimi 连续按方向键，把箱子推入目标格 | 进入第二关，1 分 |
| 00:12 | Kimi 在 ARCFIRE 中按键和点击，尝试达到 9 分 | 本局最高 10，1 分 |
| 00:26 | Kimi 拖动魔方，从多个角度读取贴片 | 终态未复原，0 分 |
| 00:39 | Astra 在魔方上执行一组连续点击 | 六面复原，1 分 |

### 完整录像与操作日志

| 任务 | 模型与 Harness | 这一局发生了什么 | 录像与证据 |
|---|---|---|---|
| 三阶魔方 | GPT-6 Astra × Codex | 从截图读六面，在本局 JavaScript 工作区编写求解代码，再用 GUI 执行。35 次 GUI 调用后，游戏进入胜利状态，六面各有 9 枚贴片，得 **1 分**。 | [操作标注录像](docs/examples/cube/trial.mp4) · [动作](docs/examples/cube/actions.json) · [终态](docs/examples/cube/state.json) |
| 键盘推箱子 | Kimi K3.1 Pro × Kimi Code | 首帧截图后用 9 次方向键把箱子推到目标。最后一推触发原游戏切换到第二关，得 **1 分**。 | [操作标注录像](docs/examples/sokoban/trial.mp4) · [动作](docs/examples/sokoban/actions.json) · [终态](docs/examples/sokoban/state.json) |

录像压缩了长时间静止的片段，并标注 GUI 操作。动作记录保留相对时间，可与画面对应。两个任务使用同一份 [GUI MCP 定义](game_mcp.py)。

在另一局魔方试玩中，Kimi K3.1 Pro 从不同视角转录贴片，发现盘面包含一枚不可能存在的同色棱块。它修正转录并在内部模拟中验过一组 22 步解，但游戏终态仍未复原，得 0 分。[第 9 帧](docs/examples/cube-unfinished/009.jpg) · [第 11 帧](docs/examples/cube-unfinished/011.jpg) · [终态](docs/examples/cube-unfinished/state.json)

## 复现

**本地打开魔方**。需要 Python 3 和 curl。首次获取游戏资产时会按清单校验哈希；之后可离线启动。

```shell
python fetch_game.py
python serve_game.py
```

打开 [本地游戏](http://127.0.0.1:8765/index.html?key=y8&value=default)，点 **START** 进入对局。

**运行一次 Harbor 对照**。以下 PowerShell 命令使用 Python 3.12、Harbor 0.28.0 和已认证的 Daytona。推箱子附带固定版本的游戏，适合先验证整条链路。两次 trial 的预期分数分别为 0 和 1。

```powershell
python -m pip install harbor==0.28.0 fastmcp==4.2.7 daytona==0.240.0
python extensions/sokoban/prepare.py
$env:PYTHONPATH = (Get-Location).Path
harbor run -p build/sokoban -e daytona -a nop
harbor run -p build/sokoban -e daytona -a extensions.sokoban.oracle:KnownSolution
```

**让模型玩魔方**。准备好上述魔方资产、Node.js、已登录的 Codex CLI 和 Modal 凭据。在同一终端运行：

```powershell
python -m pip install modal==1.7.0
npm ci --prefix harness --ignore-scripts
harbor run -p . -e modal -a game_agent:CodexGame -m gpt-6-astra --agent-timeout-multiplier 2
```

可将模型名替换为当前账号可用的多模态模型。每次运行的录像、动作与奖励保存在 `jobs/` 下。

## 收集了哪些游戏？

[![Y8 游戏图片墙，点击查看全部 216 款游戏](docs/media/game-wall.jpg)](docs/gallery/README.md)

首页展示 30 款已确认离线可玩的游戏。[完整图册](docs/gallery/README.md)收录 **216 款**，包括动作效果尚未确认、停在菜单或遇到阻挡提示的样本。每张图都取自该游戏的离线浏览器记录，游戏名链接到 Y8 原页。[机器可读清单](docs/gallery/catalog.json)

## 如何扩展到更多游戏

从 Y8 采集的 **216 款**候选中，**71 款**已确认能在离线浏览器中启动并响应 GUI 操作。通过点击或按键确认可玩之后，还要找到能反映任务目标的原生状态。例如，排序游戏可以检查关卡完成标记，计分游戏可以检查本局分数是否达到目标。

已有 **7 款**在独立 Harbor trial 中观察到未完成得 0、完成得 1。另一个进行中的实验只给 DeepSeek Flash 离线游戏包和一句任务目标，由模型自主探索并编写读取器。该实验的代码交付数与 Harbor 验收数分别统计。[7 款游戏的实测状态与分数](docs/state-controls.json) · [自主批量实验入口](extensions/y8-factory/free_probe_batch.py)

任务组织和评测设计参考了 [Harbor](https://github.com/harbor-framework/harbor) 与 [GameWorld](https://github.com/gameworld-project/GameWorld)。推箱子采用 [Adrien Heisch 的开源实现](https://github.com/AdrienHeisch/Sokoban/tree/50785ddac18a77e397bc7ac8fb10b8910eb7f6df)，魔方来自 [Y8 Rubik’s Cube 3D](https://www.y8.com/games/rubik_s_cube_3d)。
