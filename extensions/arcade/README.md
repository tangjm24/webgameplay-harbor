# 从原游戏批量生成 Harbor 任务

输入是作者发布的游戏程序、固定的源码版本和我们自己选择的随机种子。产物是一局可运行的 Harbor 任务、一个可信判分目标，以及仅供出题侧验收的输入轨迹。借鉴 GameWorld 的状态与目标分离、AFK-Bench 的无操作探针与脚本准入。这里的任务文本、阈值、推箱子布局和解均由本项目生成。[GameWorld](https://arxiv.org/abs/2604.07429) · [AFK-Bench 附录 E](https://autopilot-harness.github.io/assets/autopilot.pdf)

## 本批实际结果

| 验收口径 | 实测数量 |
|---|---:|
| 导入的不同街机脚本 / 每款种子数 | 131 / 2 |
| 候选得分题 | 262 |
| 通过空跑、静置与冷启动正例回放 | 189 题，覆盖 101 款街机游戏 |
| 探测预算内没有找到超过静置分数的输入 | 57 题 |
| 运行或回放异常，排除 | 16 题 |
| 有两个合格种子、可以交叉回放 | 88 款，176 次有方向的交叉实验 |
| 另一种子的固定动作仍能过关 / 未过关 | 104 / 72 次 |
| 新生成的推箱子布局 | 12 对镜像，24 题全部通过空跑、自解和镜像错解对照 |
| 最终检查 Harbor 文件和逐资产哈希 | **213 个任务包，102 个不同游戏 ID** |

街机的正例是自动探索到的操作串，最多用了 28 次 GUI 调用。推箱子的 BFS 最短解为 6–23 次按键。余下 13 道合格街机题只有一个合格种子，索引用 `null` 表示缺少跨种子实验。所有街机均来自同一作者、同一引擎家族；102 个游戏 ID 包含推箱子。分组拆分得到训练 170、开发 29、测试 14 题。

**云端抽验。** 自动生成的 `arcfire-17` 的目标为原生分数达到 9。Daytona 中空跑保持在标题画面，最高分 0；私有见证经相同 MCP 回放 7 次点击，原生最高分恰为 9。两次 Harbor Trial 均正常收尾。其余任务的批量验收在断网浏览器路由下完成；没有逐一启动 213 个云沙箱。[空跑终态](../../jobs/generated-arcfire-empty-003644/arcfire-17__isaRJ46/verifier/state.json) · [见证终态](../../jobs/generated-arcfire-witness-003644/arcfire-17__CZ6jFBm/verifier/state.json) · [见证录像](../../jobs/generated-arcfire-witness-003644/arcfire-17__CZ6jFBm/verifier/gameplay.webm)

## 如何生成一道题

独立模型抽验使用同一题和同一套 GUI MCP。Kimi K3.1 Pro 通过 Kimi Code 自主调用工具 19 次，原生最高分 10，超过目标 9，Harbor 判为 1。原录像 548.76 秒，带操作标注的回看版 162.32 秒。[录像](../../jobs/generated-arcfire-kimi-004330/arcfire-17__gnrepyD/review/gui-review.mp4) · [动作轨迹](../../jobs/generated-arcfire-kimi-004330/arcfire-17__gnrepyD/agent/actions.jsonl) · [判分状态](../../jobs/generated-arcfire-kimi-004330/arcfire-17__gnrepyD/verifier/state.json)

整批 262 个街机候选在新的浏览器进程中从源码重新生成了一次。逐题比较准入结果、拒绝原因类别、负对照状态；对 189 道合格题还比较了阈值、输入序列、重放终态和截图 SHA-256。上述字段两轮全部一致。[逐字段复现核对](repro-check.json)

魔方提供了第三种目标的例子。它的终点是六面复原，适合固定初态、改变打乱序列，再用原游戏的复原判定验收。推箱子同样有明确终点，但采样局面可能无解，所以在出题端先搜索合法解。街机往往没有唯一终点，因此从原生得分和对照实验中确定每局目标。三者共享的是可重置的初态、真实 GUI 输入、独立的终态判分与验收记录。下表两列是本次已经批量运行的适配器，魔方仍按已有单题统计。

| 步骤 | 街机得分适配器 | 推箱子布局适配器 |
|---|---|---|
| 发现与固定来源 | 枚举 ABA Games 三个 MIT 仓库的游戏脚本，跳过模板、文档示例、重复游戏目录名和相同内容哈希。记录每个文件的来源、提交和哈希。 | 复用已离线的原版 DOM 游戏与换关规则。 |
| 生成 | 固定随机源与引擎版本，以公开的 GUI 操作探索原生得分。保留首次超过两种负对照的得分作为该实例的目标。 | 从种子采样围墙、内部障碍、玩家、箱子和目标；以玩家与箱子的位置为联合状态做 BFS。取最短按键数 6–25 的有解关，再生成左右镜像。 |
| 负对照 | 读空跑状态；另起会话点击开局，之后不给输入推进 1,500 个游戏帧，记录期间的最高原生得分。 | 空跑停在第一关；再开独立会话，把镜像关的最短解原样输入，检查是否仍停在第一关。 |
| 正例 | 在新浏览器上下文从相同种子开始，只回放发现阶段的点击、移动和按住时长；使用正式评分函数检查 0、0、1。记录最终截图哈希。 | 通过真实方向键输入本关最短解，必须触发游戏自己的换关。只接受空跑第一关、自解第二关、交叉回放第一关的实例。 |
| 打包 | 将目标、游戏版本和种子固定到任务，读受保护会话中的原生分数；输出标准 Harbor 目录。 | 只替换原版第一关的布局，保留后继关、移动和换关逻辑，重新计算资源哈希。 |

街机时钟在 GUI 输入和显式等待时推进，在模型思考时暂停。快速验收和录像使用相同数量的引擎更新帧；录像模式在浏览器动画帧中呈现。离线包装关闭音频、回放、回溯和依赖外部库的渲染特效，保留游戏脚本和原生计分逻辑。涉及回溯等特殊机制的游戏可能无法适配，运行异常单独记录。此数据集测的是这种分步控制协议下的表现。

生成器可见原生反馈，只用它选择候选和验收目标。试玩 Agent 沿用原来的截图、键盘、指针工具，组装的容器里没有见证动作或 BFS 解。街机样本能被生成它的固定脚本完成；跨种子回放成功是“可盲打”的直接证据，单次交叉失败不能证明必须依靠视觉。推箱子的镜像对照也仅排除了该条固定解。评估视觉必要性仍需同模型、同预算的正常画面与遮图对照。

## 复现

在项目根目录，安装 Python Playwright 并准备本机可运行的 Chromium。下列命令从随库固定的游戏源码开始，执行发现后的浏览器验收、跨种子探测、两类任务构建和全量资源校验。整批验证在本地浏览器完成，不消耗云沙箱额度。

```powershell
python extensions/arcade/batch.py --chrome "C:/Program Files/Google/Chrome/Application/chrome.exe" --workers 4
```

数据来源和文件哈希见 [catalog.json](catalog.json)。重新导入源码时，用 `import_games.py` 按顺序传入三个 Git checkout；脚本从固定提交读取 Git 对象。 [基础游戏库](https://github.com/abagames/crisp-game-lib) · [12 系列](https://github.com/abagames/crisp-game-lib-12-games) · [11 系列](https://github.com/abagames/crisp-game-lib-11-games)

合格样本索引 [dataset.jsonl](dataset.jsonl) 记录任务目录、公开指令、适配器、分组、拆分、难度代理量和检查结果。街机所有种子按游戏分组，推箱子的左右镜像按同一家族分组，从组名哈希分配训练、开发、测试集合。私有 QA 证据分别在 [街机验收](results.json)、[跨种子回放](transfer-results.json) 和 [布局验收](warehouse-results.json)。发布盲测集时，测试种子和私有见证应由评测端保管。已有公开记录适合复现。

在已配置 Harbor 与 Daytona 的宿主机验证生成的实例，例如：

```powershell
$env:PYTHONPATH = (Get-Location).Path
$env:ARCADE_INSTANCE = "arcfire-17"
harbor run -p build/arcade/arcfire-17 -e daytona -a nop
harbor run -p build/arcade/arcfire-17 -e daytona -a extensions.arcade.oracle:Replay
```

迁入新引擎时，先实现离线初始化、隔离重置、可信状态读取和可验证的目标生成；沿用同一 GUI 契约、浏览器负对照、回放验收与 Harbor 封装。现有两个适配器分别覆盖时间驱动的 Canvas 游戏与离散网格。按游戏 ID 计算覆盖面，另报引擎和来源，避免将同引擎样本数解读为跨引擎覆盖。
