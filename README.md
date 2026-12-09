# WebGamePlay Harbor

用真实网页游戏评测多模态模型：模型看截图、决定下一步，通过一套通用 GUI MCP 操作离线浏览器；Harbor 在同一局中读取游戏原生状态，给出分数。仓库包含两个可复现的任务，以及从更多游戏中自动构建评测任务的实验。

![模型经 GUI 操作离线游戏，独立 verifier 从游戏原生状态判分；下方为批量构建任务的流程](docs/media/overview.svg)

[扩展一 · 批量造题](#扩展一批量造题与难度控制)　·　[扩展二 · 跨游戏泛化](#扩展二同一套-gui-mcp-跨游戏试玩)　·　[扩展三 · 录像与归因](#扩展三录像压缩与失败归因)

## 58 秒看四局模型试玩

![四局同步试玩：推箱子、ARCFIRE、Kimi 魔方和 Astra 魔方；各画面下方标有模型、Harness 与得分](docs/media/four-rollouts.gif)

上方将四局的操作节选各压缩到 12 秒，并排循环播放。下表的时间对应 58 秒的逐局录像。

[四局并排 MP4](docs/media/four-rollouts.mp4) · [58 秒逐局录像](docs/media/agent-rollouts.mp4) · [下载分章播放器](https://github.com/tangjm24/webgameplay-harbor/raw/refs/heads/main/docs/media/watch.html) · [GUI 步骤与原生终态](docs/media/agent-rollouts.json)

| 时间 | 游戏 | 模型 | Coding Harness | GUI 操作 | Harbor 结果 |
|---|---|---|---|---|---|
| 00:00 | 推箱子 | Kimi K3.1 Pro | Kimi Code | 按方向键把箱子推入目标格 | 进入第二关，1 分 |
| 00:12 | ARCFIRE | Kimi K3.1 Pro | Kimi Code | 按住空格并点击，目标为 9 分 | 本局最高 10，1 分 |
| 00:26 | 魔方 | Kimi K3.1 Pro | Kimi Code | 拖动魔方，查看不同面的贴片 | 终态未复原，0 分 |
| 00:39 | 魔方 | GPT-6 Astra | Codex | 连续点击，执行转动序列 | 六面复原，1 分 |

### 完整录像与操作日志

| 任务 | 模型与 Harness | 这一局发生了什么 | 录像与证据 |
|---|---|---|---|
| 三阶魔方 | GPT-6 Astra × Codex | 从截图读六面，在本局 JavaScript 工作区编写求解代码，再用 GUI 执行。35 次 GUI 调用后，游戏进入胜利状态，六面各有 9 枚贴片，得 **1 分**。 | [操作标注录像](docs/examples/cube/trial.mp4) · [动作](docs/examples/cube/actions.json) · [终态](docs/examples/cube/state.json) |
| 键盘推箱子 | Kimi K3.1 Pro × Kimi Code | 首帧截图后用 9 次方向键把箱子推到目标。最后一推触发原游戏切换到第二关，得 **1 分**。 | [操作标注录像](docs/examples/sokoban/trial.mp4) · [动作](docs/examples/sokoban/actions.json) · [终态](docs/examples/sokoban/state.json) |

## 扩展一：批量造题与难度控制

从 Y8 采集 **216 款**候选。每款先固定入口与依赖，在断网浏览器中启动；再发送 GUI 操作，将操作后的画面与静置、重放对照。**71 款**确认可离线交互，其中 **7 款**已在独立 Harbor trial 中取得未完成 0 分、完成 1 分的状态对照。只给 Flash 离线包和自然语言目标、让它自主编写读取器的实验仍在进行，单独统计。[实测状态与分数](docs/state-controls.json) · [自主造题入口](extensions/y8-factory/free_probe_batch.py)

| 出题环节 | 做法与验收依据 |
|---|---|
| 选择游戏 | 要求可离线启动、可重置、GUI 输入有可观察效果，且能用原生状态描述目标。收录图册时保留不合格样本及其筛选结果。 |
| 适配引擎 | Unity WebGL 从发布构建的元数据及 WASM 追踪完成标记；Construct 3 从事件表定位本局变量；同引擎 Canvas 街机复用原生分数读取器。对 Three.js 游戏可沿交互回调追踪关卡状态，这一分支尚待实测。 |
| 控制难度 | 推箱子可按最短解长度分档，已生成的 24 道布局需要 6–23 次按键；街机可改变种子与目标分数，再用空跑和已知轨迹核验。 |
| 检验视觉依赖 | 将同一串动作换到另一种子重放。在 176 次街机交叉回放中，104 次仍过关、72 次失败。前者提示固定脚本可能奏效；后者说明动作依赖局面，是否确实需要看图，还可用遮挡画面的对照实验检验。 |

另一项同引擎实验在本地断网浏览器中验证了 **189 道街机题**，加上 **24 道推箱子题**，得到 213 个任务包，可按分组拆分为训练、开发和测试集。ARCFIRE 另做了 Daytona 云端抽验。这组任务与上面的 Y8 样本分别统计。[生成方法、数据拆分与对照实验](extensions/arcade/README.md)

### 游戏图片墙

[![Y8 游戏图片墙，点击查看全部 216 款游戏](docs/media/game-wall.jpg)](docs/gallery/README.md)

首页展示 30 款已确认离线可玩的游戏。[完整图册](docs/gallery/README.md)收录 **216 款**，包括动作效果尚未确认、停在菜单或遇到阻挡提示的样本。每张图都取自该游戏的离线浏览器记录，游戏名链接到 Y8 原页。[机器可读清单](docs/gallery/catalog.json)

## 扩展二：同一套 GUI MCP 跨游戏试玩

魔方和推箱子共用同一份工具 Schema。接入第二款游戏时，更换离线资产、任务目标和原生状态读取器，模型仍通过同一个 MCP 接收截图、发送操作。[GUI MCP 定义](game_mcp.py) · [推箱子任务组装](extensions/sokoban/prepare.py)

| 游戏 | 实际输入 | 判断成功的原生证据 |
|---|---|---|
| 三阶魔方 | 拖拽改变视角，点击选块和转层 | 游戏进入胜利阶段，原生 `TestWin` 通过，六面各有 9 枚贴片。[终态](docs/examples/cube/state.json) |
| 推箱子第一关 | Kimi 截图后依次按下 `↓↓→→→↑→↓↓` | 最后一推把箱子送入目标，游戏自动切到第二关，`levelId = 2`。因此最后一帧显示的是新关卡。[动作](docs/examples/sokoban/actions.json) · [终态](docs/examples/sokoban/state.json) |

## 扩展三：录像压缩与失败归因

导出器把 GUI 调用时间对齐到原始录像，保留每次输入前后的片段以及有动画的画面，压缩长时间静止的区间。即使一次点击没有可见效果，该次操作仍会出现在录像中。字幕给出动作、坐标或按键，画面上的时间可对应回原局。Astra 的魔方局从约 **16 分 14 秒**压缩到 **4 分 44 秒**。[导出器](dev-tests/export_replay.py) · [操作标注录像](docs/examples/cube/trial.mp4)

**失败局的瓶颈出现在从解法到屏幕操作的转换。** Kimi 的第 9 帧和第 11 帧展示了不同观察角度。转录六面后，颜色总数正确，但模型在自己的表示里构造出了一枚同色棱块。它用物块约束修正转录，在第 18 次 JS 调用得到 22 步解，第 19 次调用在内部模拟中验解成功。下一次调用继续缩短解法；实际 GUI 轨迹却停在第 11 步，游戏最终仍未复原，得 0 分。这一局能确认模型没有执行已经算出的解法，无法从录像断定它执行后一定能成功。[第 9 帧](docs/examples/cube-unfinished/009.jpg) · [第 11 帧](docs/examples/cube-unfinished/011.jpg) · [终态](docs/examples/cube-unfinished/state.json)

**成功局提供了对照。** Astra 同样经历过搜索超时，但在得到候选解后，它计算了中间盘面的预期颜色，随后把转动落实为选块、点击方向和连续点击；最后一批操作触发了游戏自身的胜利判定，得 1 分。58 秒合集中，00:26 和 00:39 分别是两局的节选起点。[GUI 轨迹](docs/examples/cube/actions.json) · [两局录像节选](docs/media/agent-rollouts.mp4)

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

任务组织和评测设计参考了 [Harbor](https://github.com/harbor-framework/harbor) 与 [GameWorld](https://github.com/gameworld-project/GameWorld)。推箱子采用 [Adrien Heisch 的开源实现](https://github.com/AdrienHeisch/Sokoban/tree/50785ddac18a77e397bc7ac8fb10b8910eb7f6df)，魔方来自 [Y8 Rubik’s Cube 3D](https://www.y8.com/games/rubik_s_cube_3d)。
