# Y8 网页游戏批量造题流水线

输入为 Y8 官方分发目录，输出为通过 Harbor 对照实验的任务和逐游戏去向账本。目录本身决定候选池上界。首轮试点的 100 款名单、20 款人工评审、plans.json、followup.json 和既有游戏解法均不参与选择或生成。沿用旧项目的 GUI MCP、Harbor 运行时和宿主侧重放器。

| 环节 | 所有游戏共用的处理 | 输出或停止原因 |
|---|---|---|
| 发现 | 遍历分发目录分页，记录来源；遇到空页或重复分页结束。SQLite 保存下一页、详情、原始入口。按游戏 ID、canonical 和完全一致的入口去重。 | 唯一候选、重复项、待重试的获取错误。目录覆盖的是分发栏目。 |
| 元数据评审 | 对所有唯一候选使用相同 prompt，按 GUI 可表达性、客观目标清晰度、页面是否明确描述可测结果打 0–2 分；保留模型、请求 ID、输入和 prompt 指纹、逐字引文。 | 排队优先级。入口页支持某种读数只是技术线索。页面资料不足时保留记录。 |
| 寻找判据 | DeepSeek Flash 从发布构建中追踪本局初始化、玩法触发和完成状态。可请求第二轮符号上下文。程序核对每个角色的逐字引文、位置和文件 SHA-256，并为支持的字段生成只读 reader。 | 来源不足、引文不符、已找到候选逻辑但暂不能绑定分别记录。通过后进入独立离线重放。 |
| 试构目标与 GUI 探测 | 捕获同源资源，在全新、只提供本地文件的浏览器中重开。OCR 从 MCP 截图定位开始或游客按钮，按统一键盘/指针策略探索，从实际发生的原生变化提出阈值。 | 形成待验命题及输入轨迹。源码可达、出现截图差异、模型猜出字段名都不足以入库。 |
| 验证判据 | 同一构建、同一种子、每例独立上下文。空跑、开局静置、无关按键、差一个输入的反例均得 0，完整序列两次重放均得 1。多点点击拆到最后一次点击。缩短后仍成功时，继续向前找触发边界。 | 六组同时通过，才获得出题资格。探测预算内未找到解保留为待探索。 |
| 轨迹评审 | LLM 根据原目标、真实动作和原生状态变化，判断得分是否属于有意义的游戏行为，记录引用的对照和反例。 | 目标不相干或证据不清楚时停止。评审模型无权写入 reward。 |
| Harbor 与扩题 | 打包固定资源、指令、只读判据和 verifier。宿主私有见证经同一 GUI MCP 重放；空跑和已知解分别在独立 Harbor Trial 中运行。 | 仅在完整 Trial 的 reward 为 0/1、无异常且有录像时入库。第一题通过后才按预算派生下一种子，每个实例重新经历独立验收。 |

### 实现范围

源码评审读取网页入口、同目录脚本和可解析的静态模块引用，包括 Construct 2 发布的事件表。模型只收到带文件名和偏移的代码片段。返回的字段可以绑定到 Construct 2 事件变量、Phaser 场景 registry 或显式 window 属性路径。自动出题目前覆盖非负整数得分。模型识别到的关卡或胜利条件可标记为已定位、待绑定。扫描有文件数量、大小和片段预算，私有源码、WASM 内部逻辑、未解析的动态依赖可能落在覆盖范围外。模型报告是候选线索，原生状态与独立正反例才构成准入证据。

OCR 内置英语菜单词，探索器覆盖方向键与点击。拖拽、长按、实时动作和无文字按钮的游戏可能有解但搜索失败。不同种子通过同一串操作仍可能达标，因此产量只表明目标可重放，视觉决策难度需单独对照。两次成功重放也不能证明跨浏览器版本的任意轨迹完全确定。

### 运行

从项目根目录执行。主 Python 环境需安装 requests 和 beautifulsoup4，并在 PATH 上提供 curl。浏览器 Python 需安装项目所用 FastMCP、Playwright、rapidocr_onnxruntime，宿主需有 Chromium、已配置的 Harbor CLI 和选用的云平台凭据。Y8_BROWSER_PYTHON、Y8_CHROME 和 Y8_HARBOR 可覆盖本机自动发现的路径。Y8_JUDGE_KEY 通过进程环境传入，Y8_JUDGE_URL 和 Y8_JUDGE_MODEL 可指向支持 JSON 输出的兼容服务。

```powershell
python extensions/y8-factory/pipeline.py --out build/y8-auto --pages 3 --discover-only
python extensions/y8-factory/pipeline.py --out build/y8-auto --pages 0 --probe-budget 10 --variants 2
```

固定名单复测使用原始账本，以游戏 ID 为单位保存进度。可以重启同一条命令续跑。最终统计将入口抓取失败、主脚本缺失、加载器缺少玩法证据、源码链不足、已定位待绑定、GUI 或 Harbor 问题分开。

```powershell
python extensions/y8-factory/recheck.py build/y8-factory-run/ledger.jsonl build/y8-chain-v2/catalog --retry-incomplete
python extensions/y8-factory/summarize_chain.py build/y8-factory-run/ledger.jsonl build/y8-chain-v2/catalog
```

三款回归使用本仓库已知 GUI 轨迹。用主 Python 运行 `regression_chain.py source <case>`，再用具备 GUI MCP 与 Playwright 的 Python 运行 `regression_chain.py replay <case>`。case 取 cube、sokoban 或 2048。运行 `certify_regression.py` 核对源码、绑定、正反例的实际输入差异及四组得分。魔方使用固定单步打乱、已有符号锚点与构建专用 reader，推箱子使用已有 reader，2048 使用 Construct 2 字段 reader。三款回归单独统计。

第一条只发现目录，第二条处理已发现的队列。省略 --pages 将抓到目录末端，省略 --probe-budget 会处理所有已命中 reader 的候选。预算只限制本次投入；候选总数没有 100 或 20 的固定截断。--variants 表示每款游戏最多认证几个种子。--refresh 从目录首页重新检查，--retry-probes 在修改 reader 或探测策略后重新验证。相同输出目录同一时间运行一个写入进程。

账本位于输出目录 ledger.jsonl，数据库为 queue.sqlite。每个候选记录元数据、judge 原始判断、资格或停止原因。合格实例在 candidates 下保留本地对照状态轨迹、模型轨迹评审、种子和输入见证、构建哈希及 Harbor Trial 路径。技术异常和未获预算的候选独立于失败分数。

### 运行结果

**历史试验（引擎名匹配版）。** 连续三页发现 216 个条目，216 个详情和 LLM 评审全部落盘。DeepSeek Flash 提出 47 个得分、48 个换关、22 个解谜假设，另有 99 个目标不清。入口探测没有命中已支持的 reader，216 款都停在 needs_native_adapter，零款进入实机造题与 Harbor。134 个条目的入口路径含 unity_webgl。这个停止原因表示缺少机器可验证的适配证据。[全量逐款账本](../../build/y8-factory-run/ledger.jsonl) · [分母与阶段计数](../../build/y8-factory-run/summary.json)

独立工程回归使用 Y8 2048。程序从原站捕获 49 个文件，OCR 定位按钮，通过方向键自动探索出原生目标 4 分及 10 次工具调用的见证。门槛检查为 0/0/0/1/1，轨迹评审给出 aligned、质量 1/2。Daytona 两次 Trial 分别停在菜单 0 分和游戏中 16 分，奖励 0/1。重复本地搜索生成了相同目标与见证；跨种子盲打也达到 4 分。这一实例适合作为可运行性回归。它单独计数，三页新游戏的入库数保持为零。[本地对照与跨种子重放](../../build/y8-factory-regression-current/qualification.json) · [轨迹评审](../../build/y8-factory-regression/trajectory-review.json) · [云端判分](../../build/y8-factory-regression/certification.json)

源码发现版在 Y8 2048 的线上入口定位到 Construct 2 的当前分数变量 `score`，报告保留写入与读取两处源码引用。按同一绑定生成的 reader 在原始离线资源上重放，空跑、等待、错误输入均得 0，已知见证两次均得 1。Paint Swipe 3D 的网页和 Unity loader 未提供足够的玩法证据。上述检查未重新运行整批 216 款。[2048 在线源码报告](../../build/y8-source-check/live/source-reviews/2048.json) · [2048 本地重放](../../build/y8-source-check/replay/qualification.json) · [Paint Swipe 3D 源码报告](../../build/y8-source-check/paint-loader.json)

### 断网交互优先的全量筛选

固定输入为 `build/y8-factory-run/ledger.jsonl`。以下命令使用装有 Playwright、Chrome、FastMCP、Pillow、requests 和 Brotli 的 Python。视觉接口读取环境变量 `PARATERA_API_KEY`。源码接口使用 `Y8_JUDGE_KEY`、`Y8_JUDGE_URL`、`Y8_JUDGE_MODEL`。本轮源码端点为 `https://llmapi.paratera.com/v1`，模型为 `DeepSeek-V4.1-Flash`。

```powershell
python extensions/y8-factory/offline_screen.py --workers 8
python extensions/y8-factory/offline_results.py --review
python extensions/y8-factory/construct3_qualification.py
```

第一步可按互不重叠的 `--ids` 分片。每个游戏分别执行资源捕获和只读回放。游戏只能获得本地缓存的响应，视觉评审比较主动操作、独立空等和独立重放三组前后帧。视觉分数记录 GUI 可操作性、目标清晰度、反馈可辨性，每项 0–2。源码评审需要同一构建中的初始化、触发和完成证据。Construct 3 的加验核对事件表的数字变量 ID，并通过引擎启动回调读取当前布局和原生分数。此适配覆盖主线程运行、公开数值变量的构建。

对生成 `native-test/qualified.json` 的条目运行 `python extensions/y8-factory/harbor_controls.py <native-test目录> --environment daytona`。四个独立 trial 分别运行 nop、少最后一次输入、完整输入及重复完整输入。最后再运行 `offline_results.py` 更新[筛选账本](../../build/y8-offline-screen/report.md)。逐款证据在同目录，包括下载清单、截图、实际动作和评审响应 ID。

### Unity IL2CPP / WebAssembly 验收

输入名单由 `unity_metadata_audit.py` 生成，资源来自同一次离线筛选的 manifest。工具依赖为 .NET 6 版 Il2CppDumper 6.7.46（解压到 `build/y8-wasm/dumper`，关闭 RequireAnyKey 和 GenerateDummyDll），以及通过 `npm install --prefix build/y8-wasm/tooling wabt@1.0.39` 安装的 WABT。源码模型使用上一节的 Paratera 环境变量。

```powershell
python extensions/y8-factory/unity_flash.py block_sort
python extensions/y8-factory/unity_trials.py block_sort
python extensions/y8-factory/harbor_controls.py build/y8-wasm/block_sort --environment daytona
python extensions/y8-factory/unity_batch.py --workers 5
```

请使用包含项目 GUI MCP、Playwright 和 Harbor 依赖的 Python。Flash 先选 IL2CPP 方法，再从 WASM 函数表与反汇编提出只读状态路径。运行时校验类型槽、单例和字段。GUI 试玩独立产生成功见证，截去最后一个输入并保留等待时间后重放。负例必须与完整轨迹到达相同的完成前原生状态。每个通过本地对照的构建继续运行四个独立 Harbor trial，判分、原生终态、录像都保存在对应任务目录。批量流程使用本轮支持的单例字段读取方式；源码未绑定、未找到 GUI 见证和 Harbor 基础设施异常分别记录。
## 通用批处理入口

`game_verifiers.py` 读取离线采集目录中的游戏清单。每个游戏独立进入取证、本地对照、Harbor 验收，单款失败只写入该款记录。传游戏 ID 可运行子集，省略 ID 则处理整个清单。以下命令需在仓库根目录、使用已安装 Harbor 和 GUI MCP 依赖的 Python 执行。

```powershell
python extensions/y8-factory/game_verifiers.py --through inventory
python extensions/y8-factory/game_verifiers.py --through source --workers 5 --browsers 2
python extensions/y8-factory/game_verifiers.py --through harbor --provider daytona
```

Flash 从实机画面提取结算文字、局内进度和下一关线索。没有看到结算时可继续探索，默认最多再做 8 次视觉决策，可用 `--terminal-actions` 调整。Unity 适配器沿元数据和 WASM 检查字段或事件。Construct 3 适配器查事件表中同一分数变量的初始化和写入。Unity 的单局结算分数如果还缺少可执行读取器与明确评测阈值，会标为 `unsupported_goal`。截图本身不产生奖励。

每一阶段的逐款结果和汇总位于 `build/game-verifiers/<provider>/<stage>/`。记录区分离线未确认、构建不支持、目标类型不支持、源码证据不足、本地轨迹失败、执行异常和 Harbor 结果。已有云端裁决的条目保留原结果及证据路径。新增入库需要空跑、差一步、完整轨迹、独立重放依次取得 0、0、1、1。
### 源码取证的探索预算

源码请求使用 `thinking.type=enabled` 和 `reasoning_effort=max`。Flash 每轮选择最多 4 个只读查询。Unity 支持检索方法名、翻阅方法体、找直接调用方和读类型字段；Construct 3 支持按变量名、变量 ID 或事件文字查找原始上下文并翻页。默认最多 5 轮，通过环境变量 `Y8_SOURCE_ROUNDS` 可设为 2–12 轮。若证据充足或没有新查询，会提前停止。

每次探索另存于对应游戏的 `source-exploration/<run>/`。查看 `trace.json` 可核对查了哪些源位置；每轮响应记录模型、请求 ID 以及接口返回的 token 用量。模型的结论仍需通过 WASM 指令或事件表引用校验，生成的源码候选继续接受 GUI 与 Harbor 对照。
