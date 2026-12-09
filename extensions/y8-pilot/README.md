# Y8 实测与 Harbor 验收

100 款来自 100 个不同详情页，95 款来自官方分发目录前两页，另有 5 款定向样本。20 款按玩法和入口类型目的抽样。未抽中的 80 款保留在候选池。这里统计的是本轮发现和验收的产出，无法推算 Y8 全站通过率。

## Harbor 实测

| 游戏与任务 | 空跑 | 已知解 | 原生终态与原片 |
|---|---:|---:|---|
| 2048 · 经典模式得 8 分 | 0 | 1 | [empty 状态](../../jobs/y8-pilot-2048-empty/y8-2048__BmjiabK/verifier/state.json) · [empty 录像](../../jobs/y8-pilot-2048-empty/y8-2048__BmjiabK/verifier/gameplay.webm) · [known 状态](../../jobs/y8-pilot-2048-known/y8-2048__becAC9Z/verifier/state.json) · [known 录像](../../jobs/y8-pilot-2048-known/y8-2048__becAC9Z/verifier/gameplay.webm) |
| Rubik’s Cube 3D · 单步复原 | 0 | 1 | [empty 状态](../../jobs/y8-pilot-cube-empty/y8-cube-one-turn__J7ok9UH/verifier/state.json) · [empty 录像](../../jobs/y8-pilot-cube-empty/y8-cube-one-turn__J7ok9UH/verifier/gameplay.webm) · [known 状态](../../jobs/y8-pilot-cube-known/y8-cube-one-turn__HFFQ4Yp/verifier/state.json) · [known 录像](../../jobs/y8-pilot-cube-known/y8-cube-one-turn__HFFQ4Yp/verifier/gameplay.webm) |

2048 的五次本地离线对照涵盖菜单空跑、游客开局静置、无效键、已知解与重放。见证在本地得 8，在云端得 20，两端都超过同一阈值。固定了随机数种子，跨平台终态仍有差异。魔方沿用已有游戏接入，固定开局为一次原生层转，空跑和正例使用相同任务包。正例经 GUI 选择两个格子完成逆转，原生判定六面各九格。两种见证均保存在宿主侧。

## 20 款评分与分流

P 可玩性，G 为 GUI 适配，Q 为任务质量，V 为原生验证，E 为扩题价值。各项 0–2，未知记 ?。有未知项时给出总分区间，未证实的硬门槛仍阻止入选。游戏介绍支持判断目标是否清楚，菜单按钮单独不能证实核心玩法。测试者为工具探针和基于画面的人工设计操作，本轮未跑模型。

| 游戏 | P/G/Q/V/E | 总分或区间 | 去向与证据 |
|---|---|---:|---|
| [Rubik's Cube 3D](https://www.y8.com/games/rubik_s_cube_3d) | 2/2/2/2/1 | 9 | **入选**。固定单步打乱，错误行转动保持未复原，正确列转动触发原生胜利。原游戏也支持随机打乱。 [调用](evidence/rubik_s_cube_3d/followup/log.json) · [末帧](evidence/rubik_s_cube_3d/followup/12.jpg) · [离线](evidence/rubik_s_cube_3d/offline) |
| [Daily Sokoban](https://www.y8.com/games/daily_sokoban) | 0/?/1/?/1 | 2–6 | **未稳定进入有效操作**。三次在线冷启动均停留仓库标题/加载提示，未取证方向键推动箱子。详情页提供按日期和难度选题。 [调用](evidence/daily_sokoban/followup/log.json) · [末帧](evidence/daily_sokoban/followup/16.jpg) · [离线](evidence/daily_sokoban/offline-har/08.jpg) |
| [Unblock Cube 3D](https://www.y8.com/games/unblock_cube_3d) | 1/?/1/?/? | 2–8 | **原生判据或正反例待验**。出现立方体与旋转提示，部分轮次有同意横幅或黑屏。未验到清关信号和固定初态。 [调用](evidence/unblock_cube_3d/followup/log.json) · [末帧](evidence/unblock_cube_3d/followup/20.jpg) · [离线](evidence/unblock_cube_3d/offline-har/10.jpg) |
| [3D Sokoban](https://www.y8.com/games/3d_sokoban) | 0/?/1/?/? | 1–7 | **未稳定进入有效操作**。Flash 条目缺少直接 HTML 游戏入口，MCP 观察到的是门户播放器、加载或推荐画面，未证实推箱操作。 [调用](evidence/3d_sokoban/followup/log.json) · [末帧](evidence/3d_sokoban/followup/08.jpg) · [离线](evidence/3d_sokoban/offline-har/log.json) |
| [2048](https://www.y8.com/games/2048) | 2/2/2/2/1 | 9 | **入选**。方向键改变棋盘并产生合并得分；开局静置和 Escape 都是 0。菜单支持切换棋盘尺寸，本轮只验经典模式。 [调用](evidence/2048/followup/log.json) · [末帧](evidence/2048/followup/06.jpg) · [离线](evidence/2048/offline) |
| [Jewels Kingdom](https://www.y8.com/games/jewels_kingdom) | 1/?/1/?/? | 2–8 | **原生判据或正反例待验**。进入棋盘和三消教程，画面出现 22 步。尚未配对验证合法交换、无效交换和目标完成。 原始二进制离线复测也能进入教程棋盘。 [调用](evidence/jewels_kingdom/followup/log.json) · [末帧](evidence/jewels_kingdom/followup/20.jpg) · [二进制离线复测](evidence/jewels_kingdom/offline-binary/11.jpg) · [离线](evidence/jewels_kingdom/offline-har/10.jpg) |
| [Happy Farm Crush Saga](https://www.y8.com/games/happy_farm_crush_saga) | 1/?/1/?/1 | 3–7 | **原生判据或正反例待验**。进入 Level 1 和水果盘。关卡目标有画面证据，尚无原生完成值与正确交换序列。 重新下载 Unity 构建后，在阻断外联的浏览器中也到达棋盘。 [调用](evidence/happy_farm_crush_saga/followup/log.json) · [末帧](evidence/happy_farm_crush_saga/followup/20.jpg) · [二进制离线复测](evidence/happy_farm_crush_saga/offline-binary/11.jpg) · [离线](evidence/happy_farm_crush_saga/offline-har/10.jpg) |
| [Warrior Defends](https://www.y8.com/games/warrior_defends) | 1/?/1/?/? | 2–8 | **原生判据或正反例待验**。原始构建离线复测进入防守地图；在线轮次还遇到广告。没有获得原生防守成功阈值及正例。 [调用](evidence/warrior_defends/followup/log.json) · [末帧](evidence/warrior_defends/followup/20.jpg) · [二进制离线复测](evidence/warrior_defends/offline-binary/11.jpg) · [离线](evidence/warrior_defends/offline-har/10.jpg) |
| [Snake Rush 3d](https://www.y8.com/games/snake_rush_3d) | 1/1/1/1/? | 4–6 | **原生判据或正反例待验**。原始构建离线进入跑道并出现 FAILED / Retry。可辨认失败信号，缺少可重放的获胜轨迹与可信终态读取。 [调用](evidence/snake_rush_3d/followup/log.json) · [末帧](evidence/snake_rush_3d/followup/20.jpg) · [二进制离线复测](evidence/snake_rush_3d/offline-binary/11.jpg) · [离线](evidence/snake_rush_3d/offline-har/10.jpg) |
| [Halloween Style Fit](https://www.y8.com/games/halloween_style_fit) | ?/?/1/?/? | 1–9 | **客观目标待定义**。开始界面可点，游戏目标是造型搭配。需定义可独立验证的客观终点，并排除广告弹层干扰。 [调用](evidence/halloween_style_fit/followup/log.json) · [末帧](evidence/halloween_style_fit/followup/20.jpg) · [离线](evidence/halloween_style_fit/offline-har/10.jpg) |
| [Hero Tower Clash](https://www.y8.com/games/hero_tower_clash) | 1/?/1/?/? | 2–8 | **原生判据或正反例待验**。从开始页进入 Hold and Drag 引导，尚未取证胜利或失败时的原生状态。 [调用](evidence/hero_tower_clash/followup/log.json) · [末帧](evidence/hero_tower_clash/followup/20.jpg) · [二进制离线复测](evidence/hero_tower_clash/offline-binary/11.jpg) · [离线](evidence/hero_tower_clash/offline-har/10.jpg) |
| [Tile Connect Puzzle](https://www.y8.com/games/tile_connect_puzzle) | ?/?/1/?/? | 1–9 | **原生判据或正反例待验**。游客窗和关卡 Start 可见；缺少有效配对、错配与原生过关的成组证据。 直接重放原始压缩资源可离线显示关卡 Start。 [调用](evidence/tile_connect_puzzle/followup/log.json) · [末帧](evidence/tile_connect_puzzle/followup/24.jpg) · [二进制离线复测](evidence/tile_connect_puzzle/offline-binary/11.jpg) · [离线](evidence/tile_connect_puzzle/offline-har/12.jpg) |
| [Word Connect](https://www.y8.com/games/word_connect_webgl) | 1/?/1/?/? | 2–8 | **原生判据或正反例待验**。进入字母连线提示，个别轮次有广告；尚未验证合法词、错误词和关卡推进信号。 [调用](evidence/word_connect_webgl/followup/log.json) · [末帧](evidence/word_connect_webgl/followup/16.jpg) · [二进制离线复测](evidence/word_connect_webgl/offline-binary/10.jpg) · [离线](evidence/word_connect_webgl/offline-har/08.jpg) |
| [Block Sort](https://www.y8.com/games/block_sort) | 1/1/1/?/? | 3–7 | **原生判据或正反例待验**。补齐压缩构建后，离线到达带两个容器的交换教程；规则提示可见，尚无分类完成的原生正负例。 [调用](evidence/block_sort/followup/log.json) · [末帧](evidence/block_sort/followup/28.jpg) · [二进制离线复测](evidence/block_sort/offline-binary/11.jpg) · [离线](evidence/block_sort/offline-har/13.jpg) |
| [Animal Jigsaw Puzzle](https://www.y8.com/games/animal_jigsaw_puzzle) | 1/?/1/?/1 | 3–7 | **原生判据或正反例待验**。观察到多关选择和带计时的拼图区，输入可进入第一关；缺少拼块落位与关卡结束的原生判据。 原始构建断网也能进入带计时的拼图区。 [调用](evidence/animal_jigsaw_puzzle/followup/log.json) · [末帧](evidence/animal_jigsaw_puzzle/followup/16.jpg) · [二进制离线复测](evidence/animal_jigsaw_puzzle/offline-binary/10.jpg) · [离线](evidence/animal_jigsaw_puzzle/offline-har/08.jpg) |
| [Dot Connect Puzzle](https://www.y8.com/games/dot_connect_puzzle) | 1/?/1/?/1 | 3–7 | **原生判据或正反例待验**。原始构建离线进入多个关卡包的选择页。尚未验证合法连线、无效连线及原生终点。 [调用](evidence/dot_connect_puzzle/followup/log.json) · [末帧](evidence/dot_connect_puzzle/followup/20.jpg) · [二进制离线复测](evidence/dot_connect_puzzle/offline-binary/11.jpg) · [离线](evidence/dot_connect_puzzle/offline-har/10.jpg) |
| [Color Ball Sort](https://www.y8.com/games/color_ball_sort) | 1/1/1/?/? | 3–7 | **原生判据或正反例待验**。离线复测进入试管盘面，可见同色收集反馈；尚未验证整关完成对应的原生状态和错误倒球对照。 [调用](evidence/color_ball_sort/followup/log.json) · [末帧](evidence/color_ball_sort/followup/24.jpg) · [二进制离线复测](evidence/color_ball_sort/offline-binary/11.jpg) · [离线](evidence/color_ball_sort/offline-har/12.jpg) |
| [Paint Swipe 3D](https://www.y8.com/games/paint_swipe_3d) | 1/2/1/?/? | 4–8 | **原生判据或正反例待验**。断网游客模式可开局，拖动后涂色面积改变。抽查 Unity 存档只见会话字段，尚无可重放的原生过关判据。 [调用](evidence/paint_swipe_3d/followup/log.json) · [末帧](evidence/paint_swipe_3d/followup/20.jpg) · [离线](evidence/paint_swipe_3d/offline) |
| [Moto Flip Race](https://www.y8.com/games/moto_flip_race) | ?/?/1/?/? | 1–9 | **原生判据或正反例待验**。可见开始页和横屏游客面板，未获得可重复的成功落地或越线判据。 离线二进制复测返回标题，未证实落地反馈。 [调用](evidence/moto_flip_race/followup/log.json) · [末帧](evidence/moto_flip_race/followup/20.jpg) · [二进制离线复测](evidence/moto_flip_race/offline-binary/11.jpg) · [离线](evidence/moto_flip_race/offline-har/10.jpg) |
| [Circle Jump](https://www.y8.com/games/circle_jump_html5) | 1/1/1/1/? | 4–6 | **原生判据或正反例待验**。补齐 Brotli 资源后，MCP 离线进入圆环，末帧显示计数 2。缺少独立原生计数读取及排除静置得分的正负例。 [调用](evidence/circle_jump_html5/followup/log.json) · [末帧](evidence/circle_jump_html5/followup/20.jpg) · [二进制离线复测](evidence/circle_jump_html5/offline-binary/11.jpg) · [离线](evidence/circle_jump_html5/offline-har/10.jpg) |

## 怎样复核

[100 款采集记录](inventory.jsonl) · [全部 100 款逐项去向 CSV](funnel.csv) · [四次 Harbor Trial](harbor-results.json) · [私有 QA 操作见证](witness.json) · [评分量表](../y8-pipeline.md)

每个被测游戏的 evidence 目录含三次独立冷启动的 MCP 逐步 JPEG、操作和请求日志。17 款额外试了首次加载阶段同源 GET 的 HAR 捕获，在新浏览器上下文回放，所有未收录请求直接失败。该探测能发现资源缺口；截止时间内只录到加载页或 SDK 缺失时，不能据此断言玩家真实环境不可玩。另外三款直接从磁盘版断网测试。

复现入口为 collect.py、probe.py、offline_probe.py。2048 先运行 fetch_2048.py，再运行 prepare.py，对照 2048.sha256 校验资源。魔方运行 prepare_cube.py。组装的两个任务位于 build/y8-2048 和 build/y8-cube-one-turn；使用原 GUI Server 与 Harbor verifier 生命周期。未向外发布游戏资产。

## 各阶段分母

100 个详情页进入候选池，20 款做实机探测，80 款留作候补。三轮在线 MCP 有效调用分别为 100、194、390 次，含截图和等待。
20 款都做了独立离线探测。3 款使用本地构建，17 款尝试同源 HAR 回放，其中 13 款另以原始 Unity 构建文件复核。HAR 的 WebAssembly 空响应会让本来可玩的游戏停在加载页，应以二进制复测的操作和末帧为准。
20 款的主去向为入选 2 款，未稳定进入有效操作 2 款，原生判据或正反例待验 15 款，客观目标待定义 1 款。每款只计一次，额外障碍写在明细中。
两个入选任务的空跑和已知解共四个独立 Trial。游戏级入选数、任务数、Trial 数分别为 2、2、4。
