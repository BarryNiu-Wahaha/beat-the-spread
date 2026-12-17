# Project Goals & Repository Guidelines

目标整理日期为 **2026-11-21，America/New_York**。最近更新于 **2026-12-17（V5 留出评估完成，真人盲测待收集）**。本文件是本项目的目标、agent 执行指引和进度记录，继续维护本文件，不另建 `agent.md`。

## 每次开始工作时：先读取最新交接

V5 指标口径见[80% 预测区间与实际覆盖率](docs/handoffs/2026-12-17-calibration-results-and-trader-replay.md#reading-the-80-interval)。

每次读取本文件开始或恢复项目工作时，必须检查 [docs/handoffs/](docs/handoffs/) 的文件清单，并阅读与当前任务相关的最新交接文档。不能只依赖之前会话的记忆或本文件中的摘要。

当前交接入口（更新于 2026-12-17，路径相对于仓库根目录）

| 优先级 / 主题 | 当前文档 | 状态 |
| --- | --- | --- |
| V5 当前进度 | [12 月 17 日交接](docs/handoffs/2026-12-17-calibration-results-and-trader-replay.md) · [分布预测与覆盖率图](docs/report/calibration-v5/README.md) | `feature/calibration-blind-replay` 本地完成 297 场、1,188 个时点的留出评估。分差和总分平均 CRPS 从 6.207 降至 6.132，80% 总分区间覆盖率从 72.4% 升至 79.8%。胜负概率和自动节奏调整均未见明确改善。已核验 3 场试测及 37 场正式盲测的基准路径，真人决策分别为 0 和 0。 |
| V5 校准与盲测起点 | [12 月 16 日交接](docs/handoffs/2026-12-16-calibration-and-blind-replay.md) · [冻结参数](data/metadata/calibration_v5_lock.json) | 304 场拟合、299 场验证。提交 `76a168d` 冻结按时点校准分差和总分的方法。12 月 17 日交接取代此前的暂停状态和待办，保留冻结时的证据。 |
| V4 球队更新与场上阵容 | [v4 交接](docs/handoffs/2026-12-16-roster-feature-evaluation.md) · [结果与特征图](docs/report/roster-forecast-v4/README.md) | `feature/roster-aware-forecast` 本地完成。比较 7 种球队更新和 15 项特征，锁定 `update` 加 5 项。2011–12 留出 258 场、2022 年 10–12 月迁移检查 240 场，下一回合 Brier 分别降 0.001118、0.000912。各 80 场的整场预测优先复核只更新球队的方案。未接入界面，未动 AWS。 |
| v4 数据来源与历史 AWS 核查 | [12 月 15 日阵容导出](docs/handoffs/2026-12-15-roster-aware-forecast.md) | 本地导出 11,440 场赛程、3,993,292 行事件。暂停与待办已由 12 月 16 日交接替代。云端状态只代表核查当日。 |
| v3 回合特征 ETL 和筛选 | [v3 交接](docs/handoffs/2026-12-15-context-knn-study.md#emr-possession-feature-etl-and-selection) · [特征逐项比较与历史权重](docs/report/possession-features-v3/README.md) | `feature/possession-feature-selection` 独立分支。EMR 构建并读回核对 947,534 个回合起点。本地在抢断标记和末分钟罚球规则之上筛选 12 类、33 个候选，仅新增 `after_timeout`。2018–19 留出 137,651 个起点，Brier 降 0.000172。80 场整场分布误差差值区间跨零。仅供研究，未接入界面。 |
| 可选本地引擎 v2 | [Context KNN、按日期验证与本地服务](docs/handoffs/2026-12-15-context-knn-study.md#earlier-v2-decision-after-the-holdout) | `feature/context-knn-study` 独立分支。191 场验证后冻结 K=7、主客场、进攻队与对手防守。[148 场留出结果](docs/report/context-knn-v2/README.md)共 888,000 路径，平均 CRPS 7.408，条件基准 7.583，标准化 KNN 7.412。不得用留出集二次调参。[末分钟罚球与抢断标记](docs/report/context-knn-v2/README.md#follow-up-on-turnovers-and-transition-opportunities)在 v2 单独探索，随后在 v3 合并评估。 |
| 作品集与演示入口 | [Portfolio closeout](docs/handoffs/2026-12-14-portfolio-closeout.md) | 已更新[系统架构](docs/architecture.md)、[仓库指南](scripts/warehouse/README.md)、视频时长与入口。两视图现称 Trader Console 和 Intelligence Hub，取代下文旧界面名称；旧截图、运行记录与脚本路径保留。新增模型实验独立分支。 |
| 全部验证运行与最终结果 | [逐跑交接总账](docs/handoffs/2026-12-07-validation-run-ledger.md) | 12 次提交，10 次完成、2 次取消。标准化 K=3、1.2 倍在第六场总分 MAE 改善 0.550 分；后续 K=10 已完成，K=20 已取消。此前三份主题交接保留。 |
| KNN 比赛状态检索与五场验证 | [KNN 分支与五项联合调整结果](docs/handoffs/2026-12-07-knn-state-validation.md) | 用户批准独立 KNN 验证分支。近期权重下五项联合 1.5× 的分差／总分 MAE 为 9.609／21.890。联合 2.0× 已取消，集群保留。 |
| 当前任务：更强 trader 权重 | [1.5／1.8／2.0 复用实验](docs/handoffs/2026-12-07-trader-strength-sweep.md) | Step `s-07050781YNQ8C1GBJ2T1` COMPLETED，50节点／300,000新路径；模型／自动baseline／1.2复用。主对照是自动1.0 vs 人工调整，70%／80%均报告。1.5/80%假设账本平均毛利增量+$1,461.22但范围跨零；预测改善微小不一致，非稳定盈利证据。历史检索权重未改 |
| 当前任务：五场 trader 价值评估 | [假设 70% 判断准确率的批量实验](docs/handoffs/2026-12-07-trader-value-validation.md) | Step `s-08271222GFE5NVHJZ94X` COMPLETED，50/50 时点、150,000 路径、账本独立复算通过。主假设情景增量毛利 −$132.37，成本假设 $250 时 ROI −152.9%；预测误差略增，未证明正向增益。无真实 DraftKings closing spread/total |
| 当前本地数据目录 | [数据分类、路径迁移与 odds 删除](docs/handoffs/2026-12-04-local-data-organization.md) | 新闻归入 collected/news、伤病归入 collected/injuries；SQLite/RAG 活跃路径保持；按用户要求删除本地 odds 四批九文件；旧路径参见 data/metadata 迁移表 |
| 当前 main 集成与 Trader Ops OLTP | [UI 合并与精选 OLTP 建表脚本](docs/handoffs/2026-12-03-ui-main-and-trader-ops-oltp.md) | UI 分支快进合入 `main`；只引入 Trader Ops 核心 OLTP 建表 DDL，未引入该分支 monitor/前端和模拟记录表；未执行数据库 DDL |
| 当前 React 界面与 Python API | [Game Desk 双视图、手动重跑和新 EMR 集群](docs/handoffs/2026-12-03-game-desk-react-ui.md) | 12 月 4 日最新集群 `j-016646326ZM7OEXXH271` 的 Step `s-0197814201CV76WATOWQ` 通过 500+500；本地 API 已切换新 Bridge，浏览器两侧分布实测通过 |
| 当前 EMR 自动化与故障复验 | [现行分支源码上传、单 Step/Bridge 自动验收与新集群实测](docs/handoffs/2026-12-03-emr-monitor-automation-and-retest.md) | 新集群改用 ESS 低于 30 时逐级放宽状态匹配；新 Step 500+500 实测 Baseline ESS 31.62、Scenario ESS 31.49，页面 8505 已切换；178/222 门槛未验收 |
| 当前脚本职责目录 | [Warehouse、Simulation 与 Game Monitor 源码路径](docs/handoffs/2026-12-03-script-responsibility-layout.md) | 用户确认三个同级目录；已调整本地源码、imports、测试与启动说明；不改变已发布 S3 作业 |
| EMR 终止后重启演示 | [500/侧监控页面独立启动手册](docs/handoffs/2026-12-03-emr-monitor-restart-runbook.md) | 旧集群已终止；终止后 S3 模型与脚本读回、本地 223 回合重建通过；新集群与页面启动顺序已记录 |
| 当前 EMR 在线监控试验 | [单场模型、实测耗时与本地连接](docs/handoffs/2026-12-03-emr-online-monitor-live-pilot.md) | 473 万赛前合格回合建模完成；500/侧演示成功但服务随旧集群终止；1× 回放暂停于 52/59，178/222 门槛未验收 |
| 单场监控设计与早期实现 | [SimPy 单场 mock feed 与 What-if 页面](docs/handoffs/2026-12-02-game-monitor-simpy.md) | 设计决定仍有效；其“尚未运行 EMR”进度被 12 月 3 日交接替代 |
| 当前 RAG 本地检索 | [本地建库、查询与后续资料](docs/handoffs/2026-12-01-local-vector-index.md) | 全量 12,762 向量完成；Streamlit 语义检索及 Atlas 原文展开实测通过；`gpt-6-luna` 带引用回答已完成真实端到端验收 |
| 当前 RAG 语料与切分 | [双语 handout：采集、去重、切分与核验](docs/handoffs/2026-12-01-rag-corpus-and-chunking.md) | Atlas 已逐条读回 2,100 份文档、12,762 段；早期新增批次仍在本地，仓库交接继续按原主题使用 |
| 当前全量历史仓库 | [EMR 全量常规赛验收与 S3 读取路径](docs/handoffs/2026-11-29-full-regular-season-warehouse.md) | 60,192 场审核，12,466,438 条常规赛事件，4,820,532 个入仓回合；100 场逐行对照通过 |
| 2026-11-29 球权冲突诊断与 EMR 复跑 | [现行 S3 批次与逐事件实例](docs/handoffs/2026-11-29-possession-boundary-cases.md) | 同批 100 场，43 场完整、55 场部分保留、2 场比分异常隔离；S3 读回 18,325 个回合 |
| 历史试点与运行方式 | [Spark ETL 与 S3 交接](docs/handoffs/2026-11-29-emr-spark-s3-warehouse.md) | 单场及 100 场试点记录；现行全量读取入口见上方全量交接 |
| 当前实施：Workbench 单场 ETL | [试点交接](docs/handoffs/2026-11-28-workbench-etl-pilot.md) | 整场版已在 RDS 核实：466 条事件、188 个整场回合、35 个试点回合，比分 96–82 |
| 当前任务：历史 Warehouse 与队友 OLTP 并行建设 | [docs/handoffs/2026-11-28-parallel-historical-warehouse-and-oltp.md](docs/handoffs/2026-11-28-parallel-historical-warehouse-and-oltp.md) | 用户已确认分工；先做历史 ETL，后接 OLTP；本次仅记录 |
| 技术参考：RDS → EMR HDFS 数据 Pipeline | [docs/handoffs/2026-11-24-rds-to-emr-hdfs-migration.md](docs/handoffs/2026-11-24-rds-to-emr-hdfs-migration.md) | 优先级已被 11 月 28 日交接替代；检查清单保留 |
| 设计参考：Trader operational database 与 simulation warehouse | [docs/handoffs/2026-11-24-trader-operational-database-and-simulation-warehouse.md](docs/handoffs/2026-11-24-trader-operational-database-and-simulation-warehouse.md) | 顺序被新交接替代；表结构与审批仍为未决提议 |

- 先按文件名日期查找新增交接，再核对正文时间戳、状态与明确的替代关系；同日有多份时按主题分别读取，不能把最后一个文件当作整个项目的唯一最新状态。
- 用户当前明确指令优先；新交接中的已确认决定用于更新旧计划。较新的提议不自动成为已批准设计，也不自动扩大当前实施范围。遇到无法消解的冲突时明确指出。
- 开始报告进度或执行任务前，核对交接引用的实际代码、测试与日志；交接文档不是实施完成或云端验证的证明。
- 后续新增、更新或重命名交接文档时，同步维护本表、日期和相关链接，并注明旧文档是否被替代。交接统一放在 `docs/handoffs/`，不重新建立 `documents/` 或另一个 `agent.md`。

**当前 UI（2026-12-17）**　React + Python API 两视图已在 `main` 的 `3f82a62` 更名为 **Trader Console**（比赛监控与场景模拟）与 **Intelligence Hub**（证据检索与 RAG）。早期截图和交接保留原称呼。默认 EMR 条件模型与[本地 Context KNN](docs/game-desk-demo.md#local-context-knn) 继续使用原回放流程。本分支新增[四时点校准回放](docs/game-desk-demo.md#v5-checkpoint-replay)，场景跨时点需重新提交。旧 EMR 集群和 Step 状态均属历史记录。

**盲测与时间隔离（2026-12-17）**　2005–06 赛季截至 3 月 31 日的 V5 测试已查看，禁止回调参数。4 月两组比赛独立保留，球队历史冻结到 3 月底。[练习](docs/game-desk-demo.md#blind-replay)只用虚构数据。[真实判断](docs/handoffs/2026-12-17-calibration-results-and-trader-replay.md#record-real-decisions)只能通过独立盲测服务逐条记录，缺失不能算作保留基准。某组全部锁定前，不查看该组赛果或运行评分。自动节奏规则单列。不要提交原始事件、私有场次映射、路径和判断日志。

**特征与云端预算（2026-12-15）：** 用户提供的 AWS@Emory 集群已在完成核验、确认无其他任务后终止，S3 成果保留。[本次运行记录](docs/handoffs/2026-12-15-context-knn-study.md#cloud-run-and-local-handoff)取代先前只读核查状态。预算可超过原先的 $15，未指定新上限，未核算实际费用。学校指南需独立登录，未更改入站规则。

**时间与阵容（2026-12-16）**　v3 达拉斯回放仍使用截至 2022 年底的冻结历史。v4 研究保留联盟历史，根据本赛季更早完赛且通过审核的比赛更新进攻和防守。入选的五项为 `clock_detail`、`quarter`、`previous_duration`、`late_pressure`、`leader_on`。仅第一个模拟回合可使用当时已知的场上球员，缺失时保持中性。不得通过后续换人反推当时阵容。2011–12 与 2022 年 10–12 月结果已查看，不再用于选特征或调参。2018–19、2023 年 3–4 月既有评估窗口和达拉斯演示场次仍保留隔离。新增比较先确定新的评估样本。

**当前阶段（2026-12-03 EMR 单场实测）：** Spark 已从 S3 既有回合仓库读取并准备 4,732,898 条合格赛前回合，不设 100,000 随机上限，且未预计算每回合预测。每侧 10,000 条完整剩余比赛路径从开场起点计算约 107 秒，不能满足比赛节奏；500/侧与 250/侧的热计算分别约 5.35 与 3.08 秒，但小样本抽样误差更大。已验证本地 S3 桥接双分布响应、本地 Streamlit 两页及真实 EMR 分布图。**用户要求暂停整场 1× 验收以亲自试页面；停于 52/59，178/222 门槛尚未验收。** 旧 EMR 集群现已终止，原 500/侧服务停止；S3 模型与脚本和本地 223 回合重建在终止后核验通过。见[12 月 3 日 EMR 实测交接](docs/handoffs/2026-12-03-emr-online-monitor-live-pilot.md)与[重启手册](docs/handoffs/2026-12-03-emr-monitor-restart-runbook.md)。

**EMR 重启交接（2026-12-03）：** 用户已终止旧集群，要求下次自行恢复相同 500/侧演示。现有模型、warehouse 和服务脚本均在 S3；本地 replay-only 缓存在旧集群终止后成功从 S3 重建。下次须新建 EMR、重新提交常驻服务 Step、使用新的 S3 bridge session，并在本地启动 Streamlit；旧集群 ID、旧 Step ID 与 RAM 缓存均不可复用。见[独立启动手册](docs/handoffs/2026-12-03-emr-monitor-restart-runbook.md)。

**新集群复验（2026-12-03 晚）：** 用户手动创建 `j-02782753PXBK7VG8M0U6`（Primary、Core、Task 各一台 `m4.xlarge`）。`scripts/game_monitor/run_emr_monitor.py` 已将本分支服务和引擎上传到独立 source-hash S3 前缀，并只提交一个常驻 Step；真实 500+500 请求、同 Step 热复查及 Streamlit 点击比较均返回两侧各 500 条路径。首次服务端计算 10.45 秒、S3 请求到回应约 71 秒；第二次热请求本地往返 18.80 秒、服务端计算 16.30 秒。新集群及 Step 在页面验收后仍为 `RUNNING`；不据此宣称 Task 节点提速或 178/222 通过。先前另一集群 `j-02063721O345EYY09L6E` 的终止状态为 `USER_REQUEST` 且 `AutoTerminate=false`；独立空闲终止策略为 90,000 秒，而旧集群约 39 分钟即终止，CloudTrail 查询被拒，不能归因于模拟器或特定操作者。详情见[自动化与复验交接](docs/handoffs/2026-12-03-emr-monitor-automation-and-retest.md)。

**2026-12-03 main 合并：** 用户明确要求将 `feature/emr-online-monitor` 合入 `main`。由于旧 PR 曾被 revert，先恢复那次 revert，再合入 feature 后续提交；合并结果的文件树与 feature 一致。重启手册现以 `main` 为启动分支；feature 分支保留。合并前离线测试 67 项通过、1 项因本地缺 Java 跳过，整场 1× 时限验收仍未完成。

**2026-12-02 earlier feature branch checkpoint:** `feature/emr-online-monitor` first added draft full-history Spark model preparation, distributed path sampling, and a stale-result-safe monitor service. At that checkpoint, the offline suite passed 53 tests with one Spark fixture skipped because Java was absent; the dashboard still used the earlier cache flow. See the dated checkpoints in the single-game handoff.

**2026-12-02 dashboard integration checkpoint:** The same feature branch now has an EMR mode selected by `GAME_MONITOR_SERVICE_URL`. `prepare_game_monitor.py --replay-only` saves just the observed game, with no 100,000-row history cache or precomputed baselines. In EMR mode, one Streamlit page shows the game, five Trader controls, baseline/scenario distributions, and realized adjusted-offense rates with denominators; it requests a new forecast at each confirmed start and hides stale/failed results. The combined page passed a fake-service AppTest; code review then fixed request ownership, idempotent retry, and finite 5/10-team-possession validity. The offline suite passes 65 tests with one local Spark fixture skipped (Java unavailable). A 1x deadline-measurement script exists but has not run on EMR. No model preparation or 10,000-path acceptance test has run on EMR. The default local mode remains the earlier cached demo. See the latest checkpoint in the single-game handoff.

**Operational / warehouse 设计参考（2026-11-24）：** [英文交接 note](docs/handoffs/2026-11-24-trader-operational-database-and-simulation-warehouse.md) 保留 Trader 调整、版本、生效/撤销及运行记录的设计提议。表结构、事实粒度和审批策略尚未确认；其 HDFS 优先及顺序实施要求已被 11 月 28 日并行决定替代。

## 1. 项目目标与范围

项目：**DraftKings NBA Game Monitoring & What-if Simulation Platform**，面向 sportsbook traders / trading analysts。

**目的：Trader 在比赛关键节点调整进攻假设，系统重新模拟剩余比赛，展示对最终分差、总分、胜率及打穿指定 spread 概率的影响，辅助人工判断。** 主线是比赛中的场景分析，不是以“新模型上线评审”为主要业务的研发平台。

- 第一版使用**条件经验分布抽样 + Monte Carlo**，不要求训练 ML 分类器，也不为五个调整项分别建立 ML 模型。
- 一个统一 engine 服务不同比赛和状态，同一批模拟结果产生多种输出。Trader 不需要每个 possession 都调整。
- 最终使用场景是比赛进行中；**第一版通过历史比赛回放演示**。真正的 live 接入需要后续事件源与延迟验证。
- 当前实际赔率样本只有 `h2h` / moneyline。没有对应历史 spread 数据时，使用明确标注的假设让分线，不伪装成真实市场报价。
- 平台辅助研究和判断，不直接修改或发布真实 sportsbook 报价。不把敏感性模拟当作伤病或换人的因果效应。
- 用户要求整体从简。第一版使用 Spark，不额外引入 Pig、Ray 计算框架、Kafka 或复杂 ML；确有需求时再讨论。

### Sources of truth

- [课程 requirements](docs/requirements/The%20project%20requirement.txt)：课程约束与最终交付物。
- **用户最新决定与本文件当前目标**：应用范围、两个主视图、五项调整与推进顺序。实验分支的模型评估与正式演示分开记录。
- [当前 Word proposal，2026-11-21](docs/proposal/DraftKings%20Project%20Proposal.docx)：按课程两页要求重写，包含业务目标、数据来源、架构、三个页面、验证和团队分工。
- [2026-11-20 项目计划](docs/planning/What_If_Simulator_Project_Plan_2026-11-20.html)、[2026-11-19 计划](docs/planning/Next_Steps_2026-11-19.html)：保留作参考；其中独立 Model Validation 主页面、单一零分概率控制、KNN 等旧范围，以本文件的新目标为准。
- KNN 用于逐回合的历史状态检索，已获准在独立分支研究。整场相似比赛搜索（Similar Game Finder）仍不属于当前任务。

## 2. 历史三页方案（现为两个主视图）

下表是早期 Streamlit 设计。现行 React 应用将前两项合并为 Trader Console，第三项更名为 Intelligence Hub。保存、撤销与审查记录等规划功能仍需核对代码，不能视作已上线。

| 页面 | 用户的问题 | 核心内容与操作 |
| --- | --- | --- |
| **Game Monitoring · 比赛监控** | 现在比赛是什么情况，系统目前怎么看？ | 比赛选择、比分、节次、时间、球权、基准预测及随比赛推进的变化。有真实报价时显示报价和时间。点击“进入场景模拟”带入当前状态。 |
| **What-if Simulator · 场景模拟** | 如果我的判断与基准不同，会有什么影响？ | 同页展示当前状态与基准、五项调整控制、调整前后结果。选择球队、有效期和理由，执行“运行比较”“保存并保持生效”“撤销调整”。 |
| **Research & Review · 研究与调整记录** | 调整依据是什么，之前改过什么？ | RAG 研究问答、原文/来源/时间、关联证据、参数版本、生效范围、运行结果与审查记录。可返回模拟页测试假设。 |

**暂不增加第四个主 Dashboard。** Model Validation / Model Performance 放在模拟页的辅助标签或报告中，检查校准、误差、适用范围和计算表现；它不能抢走 trader 场景调整的主流程。

## 3. Engine 与自动预测流程

```text
真实/回放回合结束 → 更新比分、时间、球权 → 进入下一个确认的回合起点
    → 取得当前状态适用的历史基准分布
    → 应用仍生效的 Trader 调整
    → 多次模拟整场剩余比赛
    → 更新基准与调整后的分差、总分、胜率、spread 覆盖概率
```

- **真实比赛层面**：计划每个确认的回合起点触发一次完整预测；吞吐量和界面更新频率在实施时测量。
- **一次预测内部**：运行许多条可能的剩余比赛路径，每条路径包含多个模拟回合。课程未规定硬性次数；用户 2026-12-02 确认每确认回合以基准／场景各 10,000 条完整路径为目标，未达到下一回合前完成至少 80% 的门槛时改测各 1,000 条，始终显示实际预算。现行 250 条预计算基准不满足该目标。
- **Trader 层面**：只在关键节点提交调整，指定球队、开始时点、有效期、理由和证据。调整到期、撤销或替换前自动应用，保留版本与历史记录。
- 持续生效的是调整规则/相对权重。比赛状态改变后，先取得新的基准，再应用规则；不能将某一刻的固定概率复制到所有未来回合。
- 暂停、犯规、换人可以触发关注或提交假设，但规则已确定的比分、罚球和球权变化由系统处理，不需要人工猜概率。
- 第一版只从**确认的回合起点**启动模拟。回合中途或罚球未完成时不能重抽一个完整回合；先在下一个有效起点应用。任意时刻预测需要另行建模当前回合进度。

### 起始状态与预测目标

基础状态为 `home_team_id`、`away_team_id`、`period`、`seconds_remaining_in_period`、`home_score`、`away_score`、`offense_team_id`、`possession_start_type`。由此推导进攻方分差、主客场和状态分组；球队 ID 用来关联历史信息，不把 ID 数值本身当作实力。

- 历史回合的目标为 **`(points, duration)` 及必要事件轨迹**，不是只有“得分/不得分”二分类。
- 第一版按状态分组或加权，构建联合经验分布；小样本结合较大参考群体平滑。时间/分差分组、历史窗口和平滑强度属于待验证 hyperparameters。
- 每次抽取同一历史回合的得分、耗时与必要事件顺序，更新模拟比分、时间和球权，再继续模拟。
- 最终分差与总分由整条路径产生。主队 `-6.5` 的覆盖概率是模拟中主队最终赢至少 7 分的比例；整数线需区分赢盘、走盘、输盘。
- 分布在后台预先构建并按版本保存，页面交互不反复扫描全部原始历史数据。

## 4. 第一版五项 Trader 调整

这些控制项表示**抽样倾向/相对权重**，不承诺倍率等于最终实际频率的同比变化。页面同时展示控制值、调整后的实际事件频率/耗时统计和预测结果。

| 控制项 | 调整方法 | 定义约束 |
| --- | --- | --- |
| **3PT Frequency** | 提高或降低包含三分出手的历史回合权重 | 包含命中与投失；不能用“最终得 3 分”代替“三分出手”。 |
| **2PT Frequency** | 调整包含两分出手的历史回合权重 | 与三分倾向相关，不能当作完全独立的目标比例。 |
| **Turnover Rate** | 调整包含失误事件的回合权重 | 零分不等于失误，必须依据事件识别。 |
| **Pace** | 在适用状态内偏向较短或较长的历史回合 | 保留样本实际比赛时钟耗时；短回合不自动等于快攻；零时长、节末和特殊规则须单独处理。 |
| **FT Frequency** | 调整包含进攻罚球的回合权重 | 区分罚球类型和规则状态；罚球的现实等待时间不等于比赛时钟消耗。 |

- 同一回合可以包含三分投失、进攻篮板、两分尝试与罚球等多个标签，**不能硬划分成五个互斥桶**。
- 保留出手次数、命中、罚球与失误等原始计数/标签。具体权重函数、倍率范围与多项叠加方式在实现前固定定义，再归一化；不要擅自把控件描述成命中率或球员实力的直接因果调整。
- 多项调整共同加权后，显示实际形成的三分/两分出手占比、失误比例、罚球频率和回合耗时，并说明分母。样本不支持的情景或极端集中权重需提示，不生成虚假精度。
- 保留 `(points, duration)` 配对不代表整体 duration 分布固定不变；改变样本权重会使总体耗时分布随之变化。
- 原始历史数据保持不变。基准与场景使用同一比赛起点、模型版本和可比较的模拟预算，保存种子及所有调整记录。

## 5. 课程要求与技术分工

| 必须满足的要求 | 本项目用途与当前状态 |
| --- | --- |
| 至少一个真实数据集超过 100 万条 | 本地 NBA play-by-play **13,592,899** 条。记录过滤前后规模，让 Spark 实际处理百万级合格真实事件；模拟输出明确标为衍生数据。 |
| RDBMS operational data | 复用已有 RDS，新增实验、场景版本、运行状态、有效期和审查关系；尚未实现。历史 NBA 迁移不等于完成运营功能。 |
| NoSQL operational data | 复用 Atlas，保存用户提交的假设说明、证据、研究与审查文档版本；这些新操作待实现。已有新闻/赔率成功入库记录继续保留。 |
| Hadoop/HDFS 和/或 Spark | 使用 **Spark** 做事件清洗、回合重建、条件分布统计、批量模拟/回测和汇总；尚未实现。 |
| ETL/ELT → Star/Snowflake warehouse | 计划独立 schema，包含回合、模拟结果/直方图、基准验证事实及日期、比赛、球队、场景、模型版本维度。明确粒度、唯一键、幂等加载；尚未实现。CSV 不算完成仓库。 |
| Streamlit analytics | 上述三个主页面与辅助模型表现标签；尚未实现。 |
| RAG：embeddings + vector database | 文档切块、embedding、持久化向量索引、检索与带引用回答；尚未实现。可沿用前期 Qdrant 方案，具体配置按资源确定。 |
| AWS working application | 计划在 EC2 运行应用/计算，EBS 持久化必要文件和向量索引，复用 RDS 与 Atlas。应用、向量服务和 production URL 尚未交付。 |
| 最终交付 | 系统、production URL、报告、视频、代码和课堂展示；每位成员须理解并能演示/修改完整架构。 |

### 分布式计算原则

- 按比赛处理有序事件；按状态聚合分布；按比赛起点、场景和模拟批次并行，单条模拟路径内部仍依赖前一步。
- 共享可缓存的小型模型分布，不把每次滑杆操作变成一次全表扫描，不为凑规模重复制造计算。
- 后续接入 Spark 时实测同一数据与查询语义下的 MySQL / Spark SQL 性能，不作为历史 Warehouse 设计的前置门槛；学校单 Core Node 环境不提供跨 Worker 加速证据。后续只有在资源允许且获得授权时才开展多 Worker 比较。`local[*]` 或单机多个容器不是多机分布式证据。
- 查询多或能并行，不自动证明多机更快。课程要求可扩展处理，不要求声称单机绝对做不了。
- 课程未指定必须使用 S3、Redshift 或 EMR；11 月 24 日 EMR on EC2 + HDFS、不接 S3 的阶段方案已由 11 月 28 日交接调整为先建设历史 Warehouse。S3 持久化已讨论，具体存储、权限与预算待落实，不默认新增付费资源或迁移 Atlas，也不自动引入 Sqoop、Hive、Pig、Kafka。使用 EMR 时须在终止前保存必要成果；HDFS 数据会丢失，必须保留源数据并确保可恢复。

## 6. Research / RAG 的边界

- RAG 为 Trader 查找依据：相关新闻/伤病资料、公开方法资料、模型说明、真实实验报告和历史审查记录。回答带原文片段、来源、发布时间和文档版本。
- **研究助手提供证据，Trader 决定假设，simulator 计算影响。** RAG 不能凭一条新闻直接认定“失误率应提高 5%”；必须区分已知事实、研究解释和人为假设。
- 精确指标、比分、赔率和状态优先用结构化查询；检索文本用于解释和引用。没有足够证据时说明缺失，不伪造自动调参依据。
- 保存 `doc_id`、revision、source、URL、发布时间、获取时间，以及适用的 game_id、run_id、model_version。证据与场景相互关联。
- 历史回放中的即时研究只能使用当时可获得的信息。赛后验证报告可用于赛后模型审查，但不能伪装成比赛当时的证据。
- 当前 2026 年新闻和赔率不能强行关联截至 2023 年的历史比赛。匹配不到的实体/比赛留空，补充来源前先明确日期覆盖、访问条件与预算。
- Guardian 是单一媒体来源，不保证完整球员/伤病覆盖；官方状态与媒体解释分开；`not submitted` 或未被列入报告不能解释为健康。

## 7. 已有数据与验证证据

证据日期保持原样：**2026-11-21 本次只整理文档、检查脚本路径与本地状态日志，未重连云端、重跑迁移或重新扫描原始数据库。** 采集目录的 `20261118` 使用 UTC，对应当时 America/New_York 的 11 月 17 日晚。

| 部分 | 已有证据 | 限制 |
| --- | --- | --- |
| NBA 原始库 | `data/raw/nba.sqlite`，2,349,588,480 bytes；16 表；game 65,698，play_by_play 13,592,899，player 4,815，team 30。 | game 日期 1946-11-01 至 2023-06-12，不代表 play-by-play 全年份覆盖或唯一比赛数。 |
| RDS | 用户确认连接及迁移完成；现有迁移脚本保留。 | 本次未复查云端全部行数、索引和约束，不要重迁。 |
| 赔率 | `data/collected/odds_sample_20261118T0022108258385Z/`：9 场、118 条展开赔率、9 家公司；`odds_mongodb_20261118T021208Z_ccbe3ddf/collection_status.json` 为 completed，历史成功记录为 14 场入库并验证。 | 仅 h2h 快照，不是连续盘口或实时 spread。旧 API 余额不是当前余额。 |
| 新闻 | `data/collected/guardian_mongodb_20261118T025946Z_e999017a/collection_status.json` 为 completed；10 篇有正文并成功入库。 | 当时查询匹配 389 篇不等于下载了 389 篇；样本发布时间为 2026-10-28 至 2026-11-15。 |
| 伤病样本 | `data/staging/injury_reports/` 三份提取文本；`data/collected/injury_news_2026-11-17/` 历史核对为 124 条伤病记录、67 条球队提交状态、25 个本地比赛映射和 1 个状态变化。 | 当时本地原 PDF 数为 0，50 个唯一球员名未匹配；不是完整历史伤病库。 |
| 既有采集测试 | 2026-11-19 记录：`python -m unittest discover -s tests -v`，24 项离线测试通过。 | 不证明当前云端可达；本次纯文档整理未重跑。 |

### 2026-11-20 回合可行性核对

- SQLite 以 `mode=ro` 与 `PRAGMA query_only=ON` 检查。全表 13,592,899 条事件的 `pctimestring` 无 NULL/空字符串，`period` 和 `eventnum` 无 NULL；这是字段存在性检查，不保证时钟、排序或比赛完整性。
- `pctimestring` 是节内比赛时钟，`wctimestring` 是另一个现实时间字符串。存在事件类型、描述、比分更新与参与球员/球队；没有现成的 possession_id、回合耗时、完整场上阵容或投篮时钟列。
- `game_id=0029600012`：1996-11-01 湖人对太阳；Q1 11:43 O'Neal 防守篮板，11:29 湖人三分不中，11:27 Cassell 防守篮板，构成可核对的 16 秒、0 分湖人回合。
- 非得分事件 score 通常为空，需在同场按正确顺序沿用此前已知比分；仅在确认比赛开头时初始化 0–0。两条投篮命中事件缺少 score，重建时需检查。
- `game_id=0032200001` 是 All-Star，样本有连续多个 Q4 `0:00` 事件；game 表该 ID 出现 `All-Star` / `All Star` 两行。先筛选规则一致的比赛、验证关联键，避免 join 膨胀。
- 部分球队 ID 是带 `.0` 后缀的字符串，关联前需规范。事件参与者不代表完整阵容，不能据此直接承诺球员影响模型。

## 8. 数据质量、时间与建模约束

- 原 SQLite、JSON、PDF/提取文本只读保留；派生数据另存，保留源事件 ID、质量标记、数据/模型版本、场景版本和运行种子。
- 回合重建需处理进攻篮板、罚球、技术犯规、同时间事件、重复/乱序、节末和加时。异常记录隔离并报告，不能静默当作零分或零耗时。
- 节末只计入截止时刻发生的模拟得分，不能将超时后的整回合得分加入；必要时保留回合内相对时间和事件顺序。
- 初始状态只能使用当时已知信息；之后的模拟状态由模拟结果更新，不能继续读取真实比赛后续比分。
- 数据按比赛日期划分训练/验证/测试，同场事件不跨集合。概率估计、球队统计和参考分布只能用允许的历史数据；hyperparameters 在验证集选择，测试集不用于调参。
- 检查基准模型的胜率校准、Brier score、log loss、分差/总分误差与区间覆盖率；同场多个时点相关，评估不确定性按比赛处理。
- 人工调整后的情景没有真实反事实标签，不能用原赛果直接证明 override 更准确。Monte Carlo 抽样误差与模型误差分开报告。

## 9. 存储与采集约定

- RDS 复用现有部署，新业务与 warehouse 使用明确隔离的 schema；实验/场景/运行/审查属于 operational data，历史库不用先伪造成交易再入仓。
- Atlas 优先复用现有集群：`nba_project.odds_snapshots`、`nba_project.news_articles`；新增研究/审查文档 collection 时明确稳定 ID、版本与唯一索引。Atlas 不是“Amazon MongoDB”。
- 一场比赛的一次赔率采集快照是一条文档，保留 `raw.bookmakers[].markets[].outcomes[]`；不同采集时刻独立保存，同一快照补传不重复。
- 新闻按来源文章 ID 去重，保存正文、URL、发布时间、获取时间和标签；旧批次不能覆盖更新内容。`rag_ready` 仅表示有正文，不代表已向量化。
- 既定新闻目标范围仍为 **2023-11-17 至 2026-11-17**，尚未完成三年回填。不得静默改成最近七天；该范围也不自动满足历史 simulator 的证据需求。
- 当前开发优先复用样本，不持续轮询；页面刷新读数据库，不每次交互请求外部 API。新增采集先明确用途、时间范围、请求预算。
- Atlas 剩余空间未测量；先量正文、索引及已有数据占用，再决定扩容。不要保证三年资料装得下或自动迁往 EC2。
- 跨 RDS/Atlas 保存场景与证据时使用稳定关联 ID、幂等和可恢复状态；不能假定跨库事务原子完成。

## 10. 当前目录与运行方式

| 路径 | 用途 |
| --- | --- |
| `scripts/data_ingestion/look_at_nba_sqlite.py` | 查看本地 SQLite 结构和行数。 |
| `scripts/data_ingestion/migrate_sqlite_to_rds.py` | 已完成迁移的保留脚本；创建目标库并复制数据，不是日常开发起点。 |
| `scripts/data_ingestion/collect_odds_to_mongodb.py` | 单次采集；支持 `--import-file` 补传、`--dry-run` 预览和 `--check-connection`。 |
| `scripts/data_ingestion/collect_guardian_to_mongodb.py` | 单页 Atlas 入库、`--resume` 补传和 `--backfill` 本地历史回填；`--backfill --plan` 查看计划。 |
| `scripts/data_ingestion/build_injury_news_sample.py` | 从已有文本离线生成伤病样本与映射。 |
| `scripts/data_ingestion/download_injury_pdfs.py` | 已发现三份 PDF 的下载队列，不是三年历史采集器。 |
| `scripts/data_ingestion/collect_odds_sample.ps1` | 早期单次赔率采集与 CSV 导出。 |
| `data/raw/`、`data/staging/`、`data/collected/` | 原始数据、提取文本与带时间的响应/日志。 |
| `data/metadata/`、`tests/`、`docs/` | 数据目录与字典、离线测试、课程要求/当前 Word proposal/历史计划。 |

从仓库根目录运行，优先使用现有 `msba` 环境。当前机器已使用 `D:/Miniconda3/envs/msba/python.exe`；不要假定其他机器路径相同。

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m compileall scripts
python scripts/data_ingestion/look_at_nba_sqlite.py
```

安全的离线预览：

```powershell
python scripts/data_ingestion/collect_guardian_to_mongodb.py --backfill --plan
python scripts/data_ingestion/collect_odds_to_mongodb.py --import-file PATH_TO_SAVED_ODDS_JSON --dry-run
```

`--check-connection` 会连接 Atlas，并可能创建索引；普通采集命令会请求 API/写云端；`--resume` 会补传文档。不要把这些命令当作无副作用的测试。失败后优先复用已有 JSON，保留失败日志，以后续成功记录判断历史进度。

## 11. Agent、代码与配置约束

- 用户说 `simple ds` 时使用 readable-data-science skill；说 `grill me` 时使用 grilling skill。默认中文解释，保留必要英文术语。
- 保持 Python 简单、可追踪：4 空格缩进、snake_case、清晰文件名、简短 docstring、script-relative paths 和 `main()`；避免无必要框架。
- 用标准库 unittest 和离线 fixture 验证关键行为，不用真实 key 或真实云端写入作为普通测试。纯文档变更无需新增或重跑无关业务测试；语法检查不替代数据库行为验证。
- 区分“代码存在”“离线测试通过”“历史日志成功”“当前云端验证”。报告进度先查对应文件和日志，标注证据日期。
- 新代码使用环境变量或隐藏输入，日志不打印凭据；不提交数据库导出或 API 原始数据。2026-11-19 整理已将 collector 配置改为环境变量/隐藏输入，不再沿用旧的硬编码凭据待办。
- `.gitignore` / `.env.example` 已存在。仓库已有 Git 元数据，当前 `origin` 为 `https://github.com/BarryNiu-Wahaha/beat-the-spread.git`；提交代码、文档、测试与 metadata，排除原始/采集数据、凭据、本地 helper 和 release 包。
- Commit 用简短祈使句；PR 说明行为、验证和数据库影响。文档整理不自动初始化仓库、提交或发布；发布时核实远端结果，不仅凭本地准备声明成功。
- 在已有授权内直接完成准备、可逆修改和离线验证，不重复询问已确认事项；新增付费资源、持续采集或扩大量级须先明确预算与授权。
- 临时工具脚本用完删除；优先直接工具编辑或内联命令。用户要求删旧文档内容时，只清理指定文档范围，不据此删除数据、代码、视频或其他未请求的文件。
- 每次实质工作后维护本文件的日期、证据与下一步，保持一个当前目标，不靠堆叠互相冲突的历史计划记录进度。

## 12. 下一步与本次整理记录

### 2026-12-07 更强 Trader 权重复用实验

- 用户确认新增 1.5、1.8、2.0，原 1.2 不重算；每场仍十个节点、有效十主队回合。复用原模型和预测，新计算 300 份／300,000 条路径，分别汇总七对三错与八对二错。新集群 `j-00983591DA2OAIULI3YF` 已只读检查 WAITING／Spark／AutoTerminate=false。
- 当前尚未改近三年 recency／球队／状态匹配等内部历史样本规则；用户问及该项已明确说明。该改动需另建模型对照，不可将本次 trader 倍率变化冒称检索权重改变。状态及后续实际证据见[强度实验交接](docs/handoffs/2026-12-07-trader-strength-sweep.md)。
- 新Step于17:44:40 America/New_York COMPLETED，三档新权重每份1000路径，八组结果独立复算通过（8640批量、14400逐场账本、1600评分记录）。用户澄清主比较为**自动无调整1.0 vs 同系统加人为判断**，不是用1.2代替自动组。80%假设下自动分差/总分MAE8.290/25.459，1.5为8.267/25.476、1.8为8.319/25.419、2.0为8.266/25.418。报告见[自动 vs 调整](docs/report/2026-12-07-trader-strength-sweep.html)。

### 2026-12-07 五场 trader 价值实验

- 用户为 leadership presentation 确认五场比赛，假设 trader 预测未来十球队回合的行为变化方向有 70% 正确率；当前目录新分支 `feature/trader-validation-70` 准备。每场十个不重叠窗口、七对三错，固定 1.2/倒数权重和二十组错误时点安排。70% 是人为输入，不是实测技能；允许未来信息构造 oracle 方向，baseline 仍只用赛前数据。
- 已本地重建并验证演示场及另外四场；数据质量排除 27 个候选，原因保存 metadata。准备独立有限 Spark 作业、默认 dry-run 的提交器、预测误差和假设 moneyline 账本/ROI 报告。原 monitor/Bridge 与 1× 时限验收不属于本次任务。
- 当前没有五场可核验的 DraftKings 历史 closing spread/total；不将自建 baseline 称为真实市场报价。经济结果须注明投注额、资金比例、客户响应和成本假设，不年化五场结果。用户提供新集群后已只读核对 WAITING、Spark 3.5.8、无活动 Step；实际运行证据见[新交接](docs/handoffs/2026-12-07-trader-value-validation.md)。
- 新集群单个 Step 于 16:03:33 America/New_York COMPLETED，五场全部完成并下载报告。独立复算核对 1,080 条批量账本及 1,800 条逐场账本；本地 99 项测试运行，98 通过、1 因缺 Java 跳过。主情景每场 $100k、双方各 50%、投注量不变，平均增量毛利 −$132.37；整批假设成本 $250 时净增量 −$382.37、ROI −152.9%。Brier/分差 MAE/总分 MAE 均略差。领导层数字文档见[五场报告](docs/report/2026-12-07-trader-value-validation.html)。不把这些情景数字解释为真实 sportsbook 收益或全项目投资 ROI。

### 2026-12-03 EMR 自动化与当前分支复验

- 用户随后要求将 `feature/organize-warehouse-scripts` 合入 `main`。远端 `main` 是该分支的直接祖先，领先的 4 个提交已在本地快进合并，无冲突；feature 与合并后 main 都重新运行 77 项离线测试，76 项通过、1 项因本地缺 Java 跳过。保留 feature 分支以便追溯；EMR 运行中的 Step 与本地页面不因 Git 合并而重启。
- 用户手动查看页面时发现 Baseline ESS 约 14.5；旧引擎只要求分组原始样本数达到 30，即使加权 ESS 低于 30 也会选该窄分组。现改为预计算各分组基准 ESS，低于 30 时依次退到更宽的 state/time/start/period/all 分组，不重建历史 S3 模型。旧服务 Step 已取消，同集群新 Step `s-023061721MB9YDBMWJRT` 使用新源码和独立 Bridge；真实开场 500+500 响应 Baseline ESS 31.62、Scenario ESS 31.49，未使用最宽 all 池。Dashboard 已重启于 `http://127.0.0.1:8505`；完整离线测试 77 项，76 通过，1 项缺 Java 跳过。Scenario 极端权重仍可能触发 ESS 警告；完整 1× 时限门槛仍未验证。详情见[复验交接](docs/handoffs/2026-12-03-emr-monitor-automation-and-retest.md)。
- 同 Step、同开场状态、500+500 与 4 分区连续复测：闲置后第一次 16.07 秒服务端计算／18.76 秒本地往返，紧接着第二次 4.94 秒／7.59 秒。旧单 Core 集群对应为 16.64 秒与 5.31 秒服务端计算；先前新集群的 16–18 秒请求并非连续热运行，不能据此说 Task 节点变慢。Spark 动态分配与 Python worker 复用是待日志核实的可能机制；`--check-existing` 标签改为 `recheck`，只表示复用 Step。
- 用户继续手动创建集群；新增 `scripts/game_monitor/run_emr_monitor.py` 接收已有 Cluster ID，预检 S3/集群、阻止重复 Step、上传当前源码、建立唯一 Bridge、完成 500+500 真机预测并保存 session 记录。`--check-existing` 对同一 Step 复查，`--launch-dashboard` 可随后启动本地页面。它不会创建或终止集群。
- 当前分支在新三节点集群完成 500+500 初次、热复查与真实 Streamlit 点击验收；最终同 Step 热复查服务端计算 17.54 秒、本地往返 20.95 秒。完整离线测试运行 76 项，75 项通过，1 项因本地缺 Java 跳过。旧集群 `USER_REQUEST` 终止的发起方因 CloudTrail 权限不足未确认；完整 1× 178/222 时限仍待单独验收。新集群测试后保持运行，用户用完须主动处理集群运行费用。见[复验交接](docs/handoffs/2026-12-03-emr-monitor-automation-and-retest.md)。

### 2026-12-03 Warehouse / Simulation / Game Monitor 脚本整理

- 用户确认在 `scripts/` 下使用三个同级目录。历史 ETL、回合重建、MySQL/EMR pilot 保留在 `warehouse/`；EMR 模型和路径模拟移至 `simulation/`；单场回放、EMR 服务与客户端、Streamlit 页面和 1× 节奏脚本移至 `game_monitor/`。文件名和已发布 S3 对象 basename 不变，未连接或修改云端。
- 本地 imports、测试引用、README、当前启动手册与交接命令已同步。`D:/Miniconda3/envs/msba/python.exe -m unittest discover -s tests -v`：运行 67 项，66 项通过，1 项因本地缺 Java 跳过。下一次启动仍按[独立重启手册](docs/handoffs/2026-12-03-emr-monitor-restart-runbook.md)创建新 EMR；178/222 的完整 1× 验收仍未完成。完整路径对照见[目录交接](docs/handoffs/2026-12-03-script-responsibility-layout.md)。

### 2026-12-02 Game Monitoring / SimPy 单场演示

- 已核对现行 S3 全量仓库审计与本地游戏快照：`0022201224`（2023-04-09，马刺客场对独行侠）为 `accepted` 且回合时钟有序、得分相符的整场常规赛，223 个回合，终场独行侠 117、马刺 138。原拟 `0022201230` 虽标记 `accepted`，却有一条事件/时钟倒序回合，故不用于精确回放。
- 用户批准 [Game Monitoring 与 What-if Simulator 设计](docs/superpowers/specs/2026-12-02-game-monitor-simpy-design.md)，并明确只需一场比赛用于演示。现行 S3 warehouse 是回放和模拟样本来源，SimPy 充当模拟 API 的事件时钟；S3 重建 223 个 v2 基准、终场比分及真实缓存页面已核对，详见[单场交接](docs/handoffs/2026-12-02-game-monitor-simpy.md)。百万级事件 ETL 属于已完成 EMR/Spark 仓库步骤；当前 1,000 条交互路径在本机运行，不能把它说成 Spark 在线推断或真实直播。历史比赛权重是明确记录的赛前三年半衰期与共同球队启发式规则，尚未回测校准。

### 2026-12-02 scripts 目录与命名整理

- 可执行代码按职责放入 `scripts/data_ingestion/`、`scripts/warehouse/`、`scripts/simulation/`、`scripts/game_monitor/` 和 `scripts/RAG/`。`warehouse/` 只负责历史 RDS/SQL/Spark ETL 和 S3 仓库；`simulation/` 负责模型构建和模拟路径；`game_monitor/` 负责单场回放、服务、页面及节奏验收。见[目录交接](docs/handoffs/2026-12-03-script-responsibility-layout.md)。
- README、测试、当前 handoff、脚本内部运行示例和 `.gitignore` 同步使用新路径；本次只整理结构与引用，不改变 ETL、回合重建、RAG 或采集行为。

### 2026-11-29 EMR 跨赛季 100 场

EMR 处理 10 个赛季、100 场、46,011 条真实事件。S3 验收读回 41 场通过、7,939 个回合，其余 59 场保留逐场隔离原因。最大缺口是 37 场球权冲突；详见[批次交接](docs/handoffs/2026-11-29-emr-spark-s3-warehouse.md)。全量未执行。

### 2026-11-29 EMR 单场验收通过

RDS 源数据已在 EMR 暂存 HDFS。修复 driver 的 SQL 文件路径后，恢复 Step 完成；S3 读回 188 个回合的全字段指纹与 RDS 一致，三张维度表也已写入并读回。批次位置和 Step ID 见[交接](docs/handoffs/2026-11-29-emr-spark-s3-warehouse.md)。下一步为多场验证。

### 2026-11-29 EMR 单场作业准备

单场 PySpark 作业已发布至项目 S3；本地 Spark 3.5.8 重建的 188 行回合全部字段与 RDS 指纹一致。学校用户对作业目录的上传与对象校验通过。下一步在用户创建的 EMR 集群验证 JDBC、HDFS、集群角色的 S3 权限以及四张 Parquet 表读回；单场 pilot 暂不覆盖百万级批处理。[运行命令与验收记录](docs/handoffs/2026-11-29-emr-spark-s3-warehouse.md)

### 2026-11-29 整场回合

单场 SQL 主表已切换到整场重建，35 行试点另存。最终 SQL 在隔离 MySQL 连跑两次，湖人对太阳 466 个事件生成 188 个回合（各 94），四节时钟、得分、出手、罚球与失误核对通过。已在 RDS 的 nba_sim_dw 执行，并通过独立连接读回 466 条事件、35 个试点回合、188 个整场回合；湖人 96–82 太阳。详见[整场基准](docs/handoffs/2026-11-29-emr-spark-s3-warehouse.md)。

### 2026-11-29 Workbench 罚球扩展

新版单场 SQL 在原 24 个防守篮板试点回合外纳入可核对的普通罚球回合。本地临时 MySQL 连跑两次均为 466 条事件、35 个回合（11 个含罚球），事件 361→366 核对为两罚后同队续攻，共 4 分。RDS 已读回 35 个试点回合；EMR 整场对照基准为 188 行。见[本次交接](docs/handoffs/2026-11-29-emr-spark-s3-warehouse.md)。

### 2026-11-28 Workbench 单场 ETL

[Workbench ETL](scripts/warehouse/build_mysql_pilot_warehouse.sql) 默认加载常规赛 0029600012。用户确认已在 RDS 上成功运行，报告比分 96:42、466 条事件、24 个试点回合。本地独立 MySQL 对同一场连续运行两次，计数相同，终场主客比分为 96:82；本地另核对第一节事件 4→6 为 16 秒、0 分、1 次三分出手。下一步按试点交接只读核对 RDS 比赛 ID 与终场比分，再扩展回合规则并验证小批比赛覆盖率。

### 2026-11-28 并行分工交接

- 新增历史 Warehouse 与 OLTP 并行建设交接：用户先做历史 ETL 和分析表，队友负责 OLTP，后续补充业务 ETL；明确关联 ID、版本与回放位置的接口。
- 更新交接入口和两份旧 handoff 的替代说明；Spark 不再是历史 ETL 的强制前提，当前不要求先做 HDFS Pipeline。
- 本次仅修改文档，核对交接内容和 Git 差异；未运行数据处理、数据库或云端操作，不提交或推送。已有暂存改动及其他文件状态保留，实施状态未重新审计。

**当前优先步骤（2026-11-28）：** 按最新交接核对历史源数据，明确回合事实粒度、关联键、五项事件特征和质量规则，以小批比赛验证历史 ETL，再建设新 Warehouse 的历史分析部分。队友并行建设 OLTP，提前对齐比赛/球队、回放位置、版本和运行 ID，后续接入业务 ETL。以下是产品工作项，不再要求先完成 HDFS Pipeline；本次仅保存交接。

1. **回合可行性**：先选一小批常规赛（约 100 场作为起始建议），重建回合和五项事件特征，核对逐节/最终比分、时间、球权及规则边界。
2. **最小模拟内核**：建立条件经验分布、联合抽样、五项权重与有效期；从一个回合起点生成基准/场景对比，验证复现、归一化与规则处理。
3. **最小操作闭环**：实现比赛回放 → 调整 → 比较 → 保存/撤销；RDS 存结构化状态，Atlas 存理由和证据文档。
4. **Spark 与 warehouse**：扩大到百万级真实事件，执行批量回放、基准验证、幂等 ETL 与星型分析；测量单机和多节点表现。
5. **三个页面与 RAG**：完成页面衔接、研究引用、文档/场景版本关联和辅助模型表现标签；根据问题需要补齐同时间范围的研究语料。
6. **AWS 与交付**：明确资源预算后部署，验证 URL、持久化和重启恢复，完成报告、视频、代码与团队展示。实际期限、团队投入和云预算尚未确定。

### 2026-11-21 目标整理

- 按用户要求将最新目标写为 Markdown，并清理旧内容。现已统一为三个主页面、五项 Trader 调整、关键节点人工操作与回合起点自动预测。
- 删除了乱码交接段、过时脚本路径、“无 Git 仓库”、旧凭据待办，以及 KNN/新闻优先等冲突任务；保留仍有效的课程要求、数据与验证证据、配置约束。
- 本次只修改 `AGENTS.md`；检查本地脚本路径、课程原文和状态日志，不改代码、不请求外部 API、不连接云端、不运行模拟、不创建临时脚本。原始数据、已有计划文件、视频和其他工作区改动保留。

### 2026-11-21 Word proposal 更新

- 按用户后续要求，重新生成 `docs/proposal/DraftKings Project Proposal.docx`，不另建问题文档。替代旧 proposal PDF 与旧工作流图，README 同步新目标与现有脚本路径；旧 HTML 计划标为历史参考。
- 用 Microsoft Word 实际打开、重新分页并更新页码，确认 **2 页**；检查导出预览的两页，正文与表格完整。Word 内容为拟实施方案，不宣称系统已经完成。
- 生成和检查采用内联命令，不创建 Python 工具脚本；临时 PDF/PNG 预览检查后删除，不作为交付物。原始数据和本地参考演讲视频不提交。
- 用户已授权本次文档提交并推送；发布完成以 GitHub `main` 与本地 commit 一致为准。本次不改业务代码、不运行采集或数据库迁移。

### 2026-11-24 本地进度核对

- 核对当前代码、测试、课程要求、metadata、采集状态日志及 Word proposal 正文。代码仍集中在数据检查、采集、伤病样本整理与历史迁移；未发现回合重建、模拟内核、三个 Streamlit 页面、Spark、warehouse、RAG 或应用部署实现。
- 使用现有 `D:/Miniconda3/envs/msba/python.exe -B -m unittest discover -s tests -v`，24 项离线测试全部通过。测试覆盖采集/补传、去重、请求预算与失败处理，不代表模拟器或云端可用。
- SQLite 使用 `mode=ro` 与 `PRAGMA query_only=ON` 重新核对：2,349,588,480 bytes、16 表；game 65,698，play_by_play 13,592,899，player 4,815，team 30。game 日期范围仍为 1946-11-01 至 2023-06-12；未重新进行全量事件质量审计。
- 本地历史成功日志仍记录赔率 14 场、新闻 10 篇且均有正文并曾验证入库；伤病 CSV 重新计数为 124 条记录、67 条球队提交状态、25 个比赛映射、1 个状态变化。未请求外部 API、连接云端或重新迁移。
- 检查开始时 Word proposal 已有未提交修改，保留原样；最近本地 commit 为 `ba17c87`（2026-11-21）。本次不提交或推送，不据本地记录声称当前远端一致。
- 当次核对时下一步为小批常规赛回合重建；同日后续用户将优先级调整为先建设 RDS-to-HDFS Pipeline（见本文件顶部及迁移交接 note）。最终产品仍沿用三个页面与五项 Trader 调整。
- 新增 `scripts/data_ingestion/explore_nba_source.sql`：供用户在 RDS MySQL 原始历史库中逐段只读探索表结构、规模、球队、比赛与单场事件。数据库名由用户选择，未假定实际迁移库名；全量事件统计默认注释，并提示迁移未复制索引。`.gitignore` 仅为该 SQL 源文件增加例外。
- 13 条数据查询通过本地只读 SQLite 查询计划核对表/列引用；MySQL 专属 metadata 查询未运行，未连接 RDS，不将该检查描述为 MySQL 实测通过。原有 Word 修改保留。

### 2026-11-24 文档目录与双语交接更新

- 将两份交接说明统一放在 `docs/handoffs/`，按日期和主题命名；更新 README 与本文件的入口，正文保留创建时间。
- 按用户要求在 `2026-11-24-rds-to-emr-hdfs-migration.md` 前部加入完整英文版，后部保留中文原文；README 同步标注双语顺序。仅更新文档，不执行迁移或云端数据操作。用户已授权本次提交并直接推送，发布结果须以远端核对为准。

### 2026-12-01 Research chatbot corpus

Verified 180 official NBA injury-report PDFs (six snapshots per day, November 1-30, 2026), 1,076 pages. Local MongoDB Extended JSON and coverage ledger: `data/collected/rag_2026_11/`. The 10 news documents reuse the existing Guardian batch. Next: finish the three-year Guardian backfill and verify Atlas ingestion when GUARDIAN_API_KEY and MONGODB_URI are configured. Vector indexing follows ingestion.

### 2026-12-01 Guardian historical news backfill

Completed the approved 2023-11-17 to 2026-11-17 NBA-tag query locally in 37 API requests. All 37 monthly windows reconciled: 389 unique records, 388 with body text, one sports quiz with metadata only. The 388 include the original 10. MongoDB-ready corpus: `data/collected/guardian_2023-11-17_2026-11-17_body/news_articles.mongodb.jsonl`. Next: verify Atlas ingestion of the news and injury-report batches.

### 2026-12-01 Historical RAG corpus, 2020-2023

All 48 Guardian NBA-tag monthly windows checked, 577 distinct records, 574 with text. Local batch: `data/collected/guardian_2020-01-01_2023-12-31_body/`. NBA injury-report sample: 128 verified PDF documents across all four years from 195 sampled slots (67 HTTP 403). PDF files, searchable text and coverage ledger in `data/collected/replay_2020_2023/`. Current task is historical document collection only.
2026-12-01 RAG chunking: 953 distinct Guardian articles and 308 official report versions produced 7,502 local chunks (5,951 news, 1,551 injury-report pages). Verified unique chunk IDs and coverage of all 1,261 documents. Input for embeddings: data/collected/rag_chunks/chunks.jsonl. Embeddings and Qdrant ingestion remain pending.

2015-2019 local backfill: 834 Guardian NBA-tag records with text, 60 monthly windows. Reused existing 2020 data. NBA PDF download attempts returned HTTP 403; five separately labeled factual injury summaries reference the official sources. Combined corpus now has 2100 documents including summaries and 12762 chunks.
2026-12-01 MongoDB preparation: data/collected/rag_mongodb/ contains research_documents.jsonl (2,100 source versions) and research_chunks.jsonl (12,762 referenced chunks) in Extended JSON. Local readback confirmed unique IDs and every chunk matched its source text. Combined BSON payload 30,728,633 bytes before indexes. Atlas import and readback pending MONGODB_URI.

### 2026-12-01 Earlier research sources

Local collection only: data/collected/guardian_through_2014_body has all 698 pre-2015 sport/nba IDs returned, 606 with text. data/collected/guardian_sport_nba_pre_tag has 155 pre-tag sports keyword candidates with bodies, including incidental mentions. Last API response showed 440/500 daily requests remaining. data/collected/historical_injury_transactions contains a pinned public CSV and 37,665 distinct injury-list/return transaction rows (1951-12-25 to 2023-04-16); publication times unknown. These batches have not been added to the existing chunk or MongoDB exports.
Chunking comparison: scripts/RAG/build_parent_child_chunks.py produced 41,836 local child windows (up to 80 whitespace words, 16-word overlap within each parent) from the 12,762 existing parent chunks. Readback verified unique IDs, spans, overlap, parent coverage and 2,100 version links. A/B retrieval quality is unmeasured; compare on identical labeled questions, cutoff, embedder and returned parent context budget.
Trader relevance check: 1,787/1,787 Atlas-export Guardian articles matched the archived Guardian API source IDs, URLs and full-body hashes. Three manually reviewed retrieval cases in data/collected/rag_chunks/trader_evidence_cases.json cover conflicting attributed statements, post-cutoff edits and an off-court distractor. Source matching does not verify every reported claim.
Research & Review implemented in scripts/RAG/research_dashboard.py; Streamlit AppTest passed page rendering and keyword search. Current UI exposes evidence passages, optional player name matching, source type, Atlas full-document readback and semantic retrieval when the local index is available. See current local-vector-index handoff.
Research dashboard now supports explicit OpenAI answer generation with numbered evidence citations. OPENAI_API_KEY is read privately from environment; live provider call remains to be verified. See current vector handoff.
2026-12-01 19:33: 9,432 vectors confirmed. Research dashboard now displays persisted vector progress every 10 seconds; rendering verified with AppTest. See local-vector-index handoff.
Research dashboard progress bar removed at user request; page rendering verified. Current UI status is recorded in the vector-index handoff.
OpenAI live request reached provider but failed with missing api.responses.write scope. Dashboard now exposes the permission-specific error; key permissions need updating.
Research UI now uses one Ask submission for retrieval plus generation; evidence is expandable. Real Qdrant plus mocked provider flow passed. OpenAI key permission still requires live verification.
Research answer model is fixed to gpt-6-luna per user instruction. Existing evidence-grounded instructions are passed to Responses API. Request configuration verified offline.
21:49 live gpt-6-luna test: retrieval succeeded (five passages), provider returned 401 missing api.responses.write; answer generation remains blocked by key/project permission.
22:09 live acceptance supersedes the 21:49 blocker: Qdrant returned five documents and the real Responses API call using fixed `gpt-6-luna` succeeded. The answer was non-empty, evidence-grounded, and included citation `[1]`; the key now has the required write permission.
