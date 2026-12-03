# Single-game SimPy monitor and what-if dashboard · 2026-12-02

## 已确认的下一版设计与验收 · 2026-12-02

用户通过 grill me / superpowers 需求澄清确认以下决定；本节是**目标设计，不是已实施结果**。现有 S3 `fact_possession` warehouse 已完成，含 `accepted` 9,603 场／1,833,121 回合与 `partial` 16,442 场／2,987,411 个保留回合，共 4,820,532 回合。后续直接使用该 Parquet 仓库，不重跑 RDS → 回合 ETL。历史回放只使用比赛日期之前的合格回合；`partial` 中已保留的可用回合也纳入。取消当前 100,000 条随机 reservoir 上限，不通过缩窄历史日期、球队或状态范围来应对模拟耗时。

- **准备阶段**：Spark 从现有 S3 回合事实读取全部合格赛前历史，建立带版本的条件经验抽样模型与基础权重；这一步不预先计算任一未来回合的胜率或终场分布。基础权重暂用现行三年半衰期（recency 下限 0.1）乘以每共享一支球队 1.5 倍；近期同队自然得到更高权重，不额外叠加未经验证倍率。Trader 当前只调三分、两分、失误、节奏、罚球五项及生效范围。
- **在线触发**：mock/live API 每送达一个确认的 possession，保持当时已发生的比分与时间，从下一个确认起点触发新计算。常驻 EMR Spark driver 把独立模拟路径分批交给 executors；**一条路径内部逐回合模拟剩余比赛直到终场**。不在每回合新建 EMR 集群或重扫原始 13,592,899 条 play-by-play。默认目标为基准 10,000 条、Trader 场景另 10,000 条；固定的是基准模型/权重规则，预测结果必须随当前起点重新算。没有生效的 Trader 场景时只显示基准分布；有场景时在终场分差图中叠加两条可交叉曲线，并提供终场总分的对应分布，标出实际路径数、模型版本和起点。
- **预算与延迟验收**：先在 EMR 实测每侧 10,000 条；若未达到下述 80% 门槛，就把两侧预算均设为 1,000 条并重新实测，不减少合格历史参考池。对这场 223 个确认起点的 1× 回放，前 222 个起点有“下一个确认起点”作为截止时刻；至少 **178/222（≥80%）** 个起点的当前结果须在下一起点到达前完成。验收有生效场景时，基准与场景两组都完成才算该起点成功；无场景时只计基准。最后一个起点没有下一个回合，单独记录延迟，不纳入该比例。若 1,000 条仍达不到门槛，继续优化，不宣称通过。记录每次提交、完成、超时、丢弃和实际路径数；回放照常推进，过期结果直接丢弃，页面绝不把上一回合分布标为当前结果。
- **计算位置与内存**：EMR/Spark 同时用于准备模型和在线并行路径计算；前者输出可复用的条件抽样数据，后者由常驻 executors 处理 live 触发。S3 保留完整事实/模型版本；可以在 executor RAM 缓存压缩后的模型或所需分区，**不要求把 13.6m 原始事件或 4.82m 回合原样复制到每台机器的 RAM**。实际内存和 Spark 调度延迟尚待集群验收。用户要求现在先把逻辑与脚本写好，之后才配置、启动 EMR 并处理数据；截至本记录未启动新集群、未执行新的全量模拟。

此决定替代下文旧段落把 10,000 当作非约束示例、默认只保留 100,000 回合、预先计算每个回合结果的实施方向。下文的 250／1,000 路径与本机耗时仍是**现有代码状态**，不能被描述成已达到本节目标。

## 最新需求差距 · 每回合 10,000 条路径

用户 2026-12-02 重申目标：每个真实比赛的确认回合到达后，基于经过全量历史事件处理得到的合格回合分布，初始目标运行 **10,000 条完整剩余比赛路径**并在监控页展示终场结果分布；后续明确了 80% 延迟门槛和 1,000 条回退预算，以上方最新决定为准。现行演示**没有达到该要求**：S3 建仓曾用 Spark 处理 13,592,899 条原始 play-by-play（其中常规赛 12,466,438 条），但 dashboard 只从当前比赛日期之前的 1,826,131 个合格历史回合中固定种子保留 100,000 条；每个监控起点的基准事先只跑 250 条路径，播放时读缓存；手动 What-if 默认每侧 1,000 条，最大 5,000 条。当前本地 SimPy 模拟单进程运行，没有 10,000 条路径的并行批次。

本机只读缓存测量：第 101 个回合起点，现有 100,000 条样本池的 **10,000 条完整剩余比赛路径耗时 20.806 秒**；此场 223 个回合时长中位数 12 秒，有 45 个回合不超过 7 秒。因此现实现不能保证每回合重新计算 10,000 条路径并在下一回合前更新。该测量只证明当前单进程性能，不证明多进程或远端方案的性能。13.6m 是原始事件数，不是每条路径的抽样池行数；历史回放必须排除比赛当时尚未发生的比赛及质量不合格记录。

早期约定见 [2026-11-20 计划](../planning/What_If_Simulator_Project_Plan_2026-11-20.html) 的 Monte Carlo 10,000 次示例、分布直方图、按“比赛起点 × 场景 × 模拟批次”分发，以及 [2026-11-28 并行交接](2026-11-28-parallel-historical-warehouse-and-oltp.md) 的 Spark 历史查询/分布统计与缓存。原计划曾将 10,000 视为可配置示例；当前用户已确定 10,000 为首选预算、1,000 为延迟不达标时的回退预算。下一步需要去掉固定 100,000 reservoir 的统计偏差，用全量合格赛前历史构建可复用条件分布，并验证并行计算与回合更新延迟；不应在每个回合重扫 13.6m 原始事件。

## Auto-play 1× 比赛时钟 · 2026-12-02 更新

用户确认 Auto-play 按真实比赛时钟耗时播放，**不包含暂停和节间休息**。现已改为根据 `replay_states()` 的 SimPy `feed_elapsed` 时间线触发回合送达：例如首回合耗时 18 秒，播放约 18 秒后才显示下一确认起点；每秒更新比赛倒计时，比分与基准只在已确认回合到达后变化。暂停/继续保留当前比赛时钟位置；手动跳回、跳前和重启会停止自动播放。回合途中仍显示上一个确认起点的基准并明确标注。223 个回合的时钟耗时合计 2,880 秒，即四节 48 分钟。

最终 `python -m unittest discover -s tests -v` **47 项通过**；Auto-play 的 1× 耗时、暂停/继续、迟到轮询都有测试，`compileall -q` 和 `git diff --check` 退出码 0。真实缓存 Streamlit AppTest 开启 Auto-play 后，约 1.58 秒比赛时钟已推进而首个 18 秒回合尚未送达，页面无异常。此数据只有比赛时钟耗时，不代表真实转播墙上时间。

## 恢复验收 / Resumed verification

用户随后要求继续。2026-12-02 从同一固定 S3 warehouse 批次完整重建本地缓存，命令退出码 0：比赛 `0022201224` 的 223 个回合与 223 个基准、100,000 条赛前样本（1,826,131 条合格回合的固定种子 reservoir）、5,348 条无效样本排除，模型版本 `simpy_empirical_v2`。本地只读读回核对终场 Dallas 117、San Antonio 138；每个基准的版本与 250 条路径预算匹配。真实缓存 Streamlit AppTest 打开监控、进入模拟页，并完成 1,000 条基准与 1,000 条调整路径比较，分差和总分图显示正常，零异常。

新增赛前历史比赛权重：日期按三年半衰期衰减（下限 0.1），与目标比赛每共享一支球队乘 1.5；每场历史比赛的回合继承该权重，条件状态池和 Trader 五项特征倍率在其上叠加。基准与场景都使用相同赛前权重。规则写入 manifest，仍是未经回测校准的演示启发式，不代表学得的相似度或因果影响。页面可导出当前场景、两组结果和起始状态的 JSON。

暂停后的旧进度仅作为历史记录；当前运行以本节和下文最新验证为准。

## 历史暂停记录 / Earlier paused state

用户要求先停止后续计算和验收，只把工作状态与 TODO 留在仓库。已用 Ctrl+C 停止正在运行的 S3 准备/223 个基准重算进程；该次命令退出码为 1，**不能视为验收成功**。准备脚本会先更新 `.local/game-monitor/` 的游戏、回合、样本和 manifest，再写 `baselines.json`。因此中断后本地 cache 可能混有新快照和旧基准，**下次运行页面前须重新完成准备并核对**；不要把当前 cache 当作最新模型的已验收成果。

暂停前，首次完整版本的 39 项离线测试、真实缓存的 1,000×2 页面比较和本地 HTTP 200 已通过。随后代码审查指出 pace=0、极端权重有效样本量、相邻回合时钟重叠和节末样本复用四处问题。已新增回归测试并修正；这些修正后的 `tests.test_game_simulation`（10 项）和 `tests.test_game_monitor_data`（5 项）分别通过，但**修正后的完整测试集、真实 S3 重建与页面验收尚未重跑完成**。下文较早的成功记录只对应审查前版本，不能覆盖本段暂停状态。

### 当时的 TODO（第 1–3 项已在本次恢复完成）

1. 已完成：固定 S3 批次重建退出码 0，223 个基准、终场 117–138 与严格时钟规则核对通过。
2. 已完成：v2 模型与缓存版本匹配；`period_end` 排除、pace 正值、低有效样本量提示都有回归测试。
3. 已完成：完整测试、语法检查、真实缓存 AppTest 和差异检查见下文最新验收。
4. 与用户确认交易员期望的每回合更新延迟及课堂展示是否要求交互计算运行在 EMR。当前基准是预计算即时展示；开场 1,000 条 what-if 路径的旧版本机测量为 4.867 秒，不是实时服务承诺。确认后再决定优化本机内核或设计远端批处理。
5. 模型日期切分回测与校准、真实事件源/延迟验证、Trader OLTP 持久化仍是后续工作；当前不要声称 live、准确率或生产 URL 已交付。

### 本次恢复的验证证据

- `python -m unittest discover -s tests -v` 在最终显示/导出改动后 **46 项通过**；修改过的 Python 文件 `compileall -q` 与 `git diff --check` 均退出码 0。
- 真实 S3 prepare 命令退出码 0；manifest 含 `baseline_runs=250`、`replay_possessions=223`、`retained_samples=100000`、`model_version=simpy_empirical_v2`。
- 真实缓存只读核对：223 个回合、223 个同版基准，终场 Dallas 117、San Antonio 138；真实缓存 AppTest 1,000×2 比较退出码 0。
- 当前 v2 模型在本机 warm index、起点 101 的 1,000×2 比较实测 7.319 秒；这是一次本机测量，不是实时服务延迟保证。监控页的每回合基准从预计算缓存读取。

## Current result

The dashboard uses only the existing verified S3 warehouse batch `s3://draftkings-datalake/nba-sim/warehouse/regular-season/regular-20261129-mx2nzjyg/` for historical game and possession data. SimPy releases one recorded possession at a time as a mock API feed. Streamlit has Game Monitoring, What-if Simulator, and a retrospective Research & Review entry. No EMR cluster or RDS connection is used during dashboard interaction.

One replay game is fixed for the demonstration: **`0022201224`, San Antonio Spurs at Dallas Mavericks, 2023-04-09**. Its `game_audit` row is `accepted` with 223 possessions and zero technical free-throw attempts. The 223 `fact_possession` rows pass chronological event/clock checks and sum to **Dallas 117, San Antonio 138**. SimPy produces 224 states: 223 confirmed possession starts and the final 117–138 state. The originally proposed `0022201230` was rejected for this purpose because one supposedly accepted row has `start_event=97`, `end_event=16`, and a clock jump from 297 to 650 seconds in Q1. Audit acceptance alone is insufficient for a strictly ordered replay.

The preparation script scans accepted games before 2023-04-09, drops 5,348 invalid possession rows, and uses a fixed-seed reservoir of 100,000 from 1,826,131 eligible possessions. It precomputes a 250-path experimental baseline at each of the 223 starts. A trader comparison runs 1,000 baseline and 1,000 adjusted paths by default with the same seed, current state, and model. Each historical draw retains points, game-clock duration, shot/turnover/FT labels together. The adjusted team, five relative weights, effective duration, reason, and hypothetical spread are session settings. Final margin and total distributions use five-point histogram bins; the page also shows win and cover probabilities, 10th/50th/90th percentiles, and achieved target-offense rates with denominators.

## Runtime and limits

On this workstation, a real-cache comparison from possession start 101 with 1,000 baseline plus 1,000 adjusted paths took **5.704 seconds**, including building the 100,000-row in-memory index. A 1,000-path adjusted scenario alone from the opening start took **4.867 seconds** after indexing. These are local observations, not a live-service latency guarantee. Moving to the next replay possession reads a precomputed baseline from disk/memory; it does not rerun 1,000 paths. Spark/EMR already handled the million-row event ETL and warehouse construction. Batch backtesting across many games is a separate candidate for EMR.

The model is uncalibrated. Broad state fallback, simple possession alternation, and a fixed historical reservoir limit predictive claims. A post-implementation code review led to stronger adjacent-clock validation, exclusion of period-ending examples from in-period sampling, a positive pace-weight range, and a visible effective-sample-size warning when weights concentrate support. The what-if weights change sampling likelihoods, not player or injury effects. The dashboard has no true live feed, actual market spread, saved trader adjustment, or validated production URL. Research results may postdate the replay and are labeled retrospective; they cannot be attached as contemporaneous evidence yet.

## Run and verify

From the repository root with the project Python environment:

```powershell
aws sso login --profile 699092321599_msba-699092321599-student-role
python scripts/game_monitor/prepare_game_monitor.py --aws-profile 699092321599_msba-699092321599-student-role --destination .local/game-monitor
python -m streamlit run scripts/game_monitor/game_dashboard.py
python -m unittest tests.test_game_monitor_data tests.test_game_simulation tests.test_game_dashboard -v
```

The preparation command reads S3 and writes only the ignored `.local/game-monitor/` cache. The app can run offline after that cache exists. The real-cache Streamlit AppTest opened both pages with zero exceptions and completed a 1,000-versus-1,000 comparison with margin and total charts. Focused offline tests cover accepted-game rejection, score and boundary failures, pregame sample selection, exact replay score, no scoring after the buzzer, deterministic neutral weights, weight effect, adjustment interval, and navigation. On 2026-12-02, `python -m unittest discover -s tests -v` finished with **39 tests passed**; `compileall` and `git diff --check` also exited 0. A temporary local Streamlit server on port 8502 returned HTTP 200, then was stopped. These checks do not establish an external production URL.

## Next step

Measure and improve cold-start and per-possession scenario latency against a target agreed with the trader. Backtest and calibrate the baseline before presenting probabilities as reliable. Then connect persistent scenario versions and evidence to the teammate's OLTP/Atlas work. A real live feed remains a separate integration and latency-validation phase.

## 2026-12-02 implementation checkpoint (feature branch)

Commit `5e73594` was pushed to `origin/main`, including the existing dashboard, approved design, and the corrected `AGENTS.md`/README repository URL (`BarryNiu-Wahaha/beat-the-spread`). At this earlier checkpoint, the subsequent EMR work was on `feature/emr-online-monitor` and had not yet been pushed.

New scripts: `build_emr_simulation_model.py` reads pregame accepted and retained partial S3 facts with no reservoir cap and writes weighted, paired outcome pools; `emr_simulation_engine.py` samples complete remaining-game paths in Spark partitions and merges baseline/scenario outcomes; `emr_monitor_service.py` provides a private possession request endpoint that discards superseded results. The full offline suite passed 53 tests with one Spark fixture skipped because this workstation has no Java runtime; syntax checks passed. No EMR job, full S3 model preparation, 10,000-path latency trial, or dashboard service integration has occurred yet. The existing dashboard still uses its 100,000-row cache and precomputed baseline; do not present it as the new trigger implementation.

## 2026-12-02 combined dashboard code checkpoint

The feature branch now includes a second, opt-in EMR dashboard mode. `prepare_game_monitor.py --replay-only` saves only the verified replay game's state; it does not build a historical reservoir or precompute baseline forecasts. Setting `GAME_MONITOR_SERVICE_URL` selects a single Game Monitoring + What-if Simulator page: SimPy releases confirmed starts at 1x game-clock pace, the left panel holds five Trader weights, and the right panel requests the current EMR forecast and plots baseline plus any active Trader scenario. The client submits once per state/settings, checks game ID, state index, revision and model version, and never displays an older result as current. If the service is unavailable, the page shows an error instead of falling back to the legacy cache. The legacy no-EMR mode still has separate pages and cached predictions.

The combined page passed a fake-service Streamlit AppTest, including a possession change and a scenario submission. Replay-only Parquet fixture tests and request-ownership tests passed. The full offline suite now reports 60 tests passed and one Spark fixture skipped because Java is not installed locally. No EMR cluster was opened, no real S3 model was prepared, no 10,000-path real-game run was performed, and the 178/222 timing gate remains unmeasured. Planned run commands and private connectivity notes are in `scripts/README.md`.

Code review then found and fixed three behavioral issues: concurrent requests now acknowledge their own stable request ID and revision, a timed-out POST retries with the same idempotency key, and a Trader setting for the next 5/10 affected-team possessions counts down across observed replay starts rather than restarting at each start. The EMR result also includes realized adjusted-offense feature rates, their sampled-possession denominator, mean clock duration and low-effective-sample-size warning. `measure_emr_monitor_pace.py` encodes the next-start deadline and 80% gate for a later 1x cluster trial; it has not sent a real request. After these fixes, the full offline suite passed **65 tests, with one Spark fixture skipped** because local Java is absent; warehouse script syntax checks and `git diff --check` passed. The earlier 60-test statement above is a prior checkpoint, not the latest result.

## 2026-12-02 GitHub branch status

PR #1 for `feature/emr-online-monitor` was merged into `main`, then the user requested that the feature remain on its branch. Commit `2427c68` reverted the merge on `main` and was pushed. The resulting `main` file tree matches pre-PR commit `5e73594`; the feature branch still contains the EMR dashboard scripts and must remain separate until the user requests another merge. Closing PR #1 cannot undo its completed merge; the revert is the effective withdrawal.

The feature branch now also has `GAME_MONITOR_PREVIEW=1`: the existing local game cache opens the combined page without EMR, with a prominent UI preview banner and sample distribution curves. This is a visual preview only; the S3/EMR simulation path remains unvalidated.
