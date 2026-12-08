# 五场比赛：假设 trader 70% 判断准确率的价值评估

日期：2026-12-07，America/New_York。状态：**五场 EMR 批量实测完成，50/50 时点，结果已下载并独立复算；主情景未显示正向增益。** 本交接新增经济价值实验，不替代原 Game Desk 启动手册，也不表示旧集群仍运行。

面向 leadership 的完整数字文档：[Five-Game Pilot Briefing](../report/2026-12-07-trader-value-validation.html)。原始完整网格报告位于 `.local/trader-validation-70/20261207T203114Z-af1e9658/report.md`，并保留在下方 S3 前缀。

## 可用于 presentation 的实测数字

下表对比本项目 baseline 与假设 trader 70% 判断正确的场景，后者取二十组错误时点安排的平均。指标越低越好；不能把这当作真实 DraftKings 的比较。

| 指标 | Baseline | Scenario | 结果 |
| --- | ---: | ---: | --- |
| 主队胜率 Brier score | 0.14310 | 0.14403 | 略差 |
| 最终分差 MAE | 8.290 分 | 8.332 分 | 略差 |
| 最终总分 MAE | 25.459 分 | 25.530 分 | 略差 |

主经济情景：每场投注 $100,000，主客各 50%，场景投注量保持 100%，五场共 $500,000 新投注；整批假设增量成本 $250。

| 金额 / 比率 | 数值 |
| --- | ---: |
| Baseline 五场毛利 | $106,715.24 |
| Scenario 五场平均毛利 | $106,582.87 |
| 平均增量毛利 | **−$132.37** |
| 二十组错误时点的增量毛利范围 | −$2,762.14 至 +$2,044.17 |
| 扣除假设成本 $250 后的平均净增量 | **−$382.37** |
| 该成本假设下的平均 ROI | **−152.9%** |
| 定价 overround | 4.712%（固定 4.5% 定价参数） |
| 五场实现 hold，baseline / scenario | 21.343% / 21.317% |

实现 hold 来自假设投注账本的五场赛果，不是市场平均或理论保证利润。七个极端概率报价被裁剪；两策略均为七个。不能将二十组错误安排的范围当作置信区间；这些小幅预测差异也尚未排除 Monte Carlo 误差。结论仅为：**当前固定权重映射与报价协议下，没有测出正向增益**。不据此断言整个项目无价值，也不将该实验的假设增量成本等同于完整开发投资。

## 用户确认与证据边界

目的是给 leadership presentation 提供数字。用户确认先测五场，假设 trader 对未来十个球队回合某一行为相对基准的变化方向判断准确率为 70%；每场十个决策时点。当前目录新分支 `feature/trader-validation-70`，不创建 worktree。允许按用户新建集群执行该批量评估。

这是 hindsight-assisted sensitivity experiment：用未来真实行为构造方向，再强制每场七次正确、三次反向。不是测得真实 trader 技能，不是因果效应，也不保证盈利。20 组错误时点安排是敏感性范围，不是置信区间。五场及同场多个时点不能证明长期稳定 ROI。

当前项目**没有这五场可核验的 DraftKings 历史 closing spread/total 或 moneyline**。旧采集证据是 2026 年 h2h 快照；本地旧赔率批次已于 12 月 4 日按用户要求删除。故不能把自建 baseline 称为 DraftKings 预测，不能声称跑赢真实历史报价。分差/总分误差对照真实赛果，经营账本采用明确假设的 moneyline 报价。

若后续取得真实 closing line，应仅与开场前状态作时间匹配的比较；比赛中的预测须另取相同时点 live 报价。Spread/total 是市场合约线，不应未经说明直接视为 sportsbook 的精确均值预测。

## 冻结五场与数据质量筛选

| game_id | 日期 | 比赛 |
| --- | --- | --- |
| 0022201224 | 2023-04-09 | San Antonio at Dallas，原演示场 |
| 0022200626 | 2023-01-12 | Oklahoma City at Philadelphia |
| 0022200674 | 2023-01-18 | Indiana at Oklahoma City |
| 0022200892 | 2023-02-23 | Oklahoma City at Utah |
| 0022201170 | 2023-04-02 | San Antonio at Sacramento |

从本地保存的全量 warehouse 审核表及原提取快照中，筛选 2023 年 accepted 且回合数至少 210 的候选（不含固定演示场共 53 场），按 SHA256(`trader70-v1:<game_id>`) 排序。用现行 batch_v3 重建，并检查十个不重叠的十主队回合窗口、时钟、重复、比分和审核回合数。顺序中 27 场未通过更严格的完整回放检查，按数据质量排除；不按赛果或收益筛选。首次仅按 accepted 的四场候选尚未跑模型，完整预检后即替换；现行配置已冻结以上五场。

- 配置：`data/metadata/trader_validation_70.json`。
- 选场/排除审计：`data/metadata/trader_validation_70_selection.json`。
- 本地派生预检：`.local/trader-validation-70/preflight/<game_id>/{game,replay,decisions}.json`。
- 原始 SQLite、提取快照和云端 warehouse 未修改；本地重建不等于本次从 S3 读回，EMR driver 仍会重新验证实际 warehouse 数据。

## 实现与默认预算

- `scripts/simulation/trader_value.py`：纯 Python 定义决策窗口、oracle 方向、七对三错安排、预测指标、投注结算和报告。
- `scripts/simulation/emr_trader_validation.py`：有限时长 Spark 批处理，每场严格用比赛日期之前的历史建模；基准/上调/下调各计算一次并保存证据，之后复用预测组合错误安排。
- `scripts/simulation/run_trader_validation.py`：默认 dry-run；显式 `--submit --cluster-id` 才上传并提交一个 Step；拒绝已有活动 Step；不创建/终止集群、不取消其他 Step、不改 Bridge。
- `emr_simulation_engine.run_paths` 新增可选 `diagnostic_possessions`，批量实验用十回合统计。原有默认整场统计不变，完整路径及最终比分不截断。回归测试验证相同种子完整比分一致。
- 初始每份预测 1,000 条完整剩余比赛路径，四分区；50 个时点 × 3 份 = 150 份、150,000 条路径。20 组错误安排复用这些预测，不再重复 Spark 计算。这个离线预算不替代原在线 10,000 路径/178-of-222 时限目标。
- 每个时点只改一个控制，按 3pt、2pt、turnover、ft、pace 各两次轮换。上调 1.2，下调 1/1.2，有效十主队回合；幅度没有按结果调优。

## 报价与 ROI 假设

只考虑包含加时的主客 moneyline。将基准/场景胜率裁剪至 [0.05,0.95]，按赔率 `(1-0.045)/p` 生成报价；裁剪保证赔率大于 1，输出裁剪计数。4.5% 是定价参数，overround 约 4.71%，实际 hold 另行结算，不混为一谈。

每场总投注额 $25k/$100k/$500k，平均分到十时点。主队投注占比 30%/50%/70%，场景调价后投注量保留 75%/100%，双方同样的资金比例。均属假设，不是客户实测。已接受投注不重定价；基础情景假设在接单前及时完成预测。按实际赛果结算总收入、含本金赔付及毛利润，不用场景自己的胜率充当真实概率计算“已验证期望利润”。

成本 $50/$250/$1,000 是**整批五场**的假设增量成本，不是 AWS 账单或全部项目投资。ROI=(增量毛利润-成本)/成本。逐场盈亏与五场汇总均保存，不挑正收益，不年化。若要评估开发投资回报，须另外补齐真实建设与运维成本及使用量假设。

主展示采用网格的中间情景：每场 $100,000、主客各 50%、场景投注量保留 100%、整批增量成本 $250。其余网格完整呈现，不按最高收益选择主结果。该展示口径在最终汇总生成前确定；仍属情景假设。

## 命令与结果路径

从仓库根目录执行：

```powershell
& 'D:/Miniconda3/envs/msba/python.exe' scripts/simulation/run_trader_validation.py --run-id preparation-only

& 'D:/Miniconda3/envs/msba/python.exe' scripts/simulation/run_trader_validation.py --cluster-id j-0187249Q34BHS7S3OBZ --submit
```

提交生成唯一 run-id。凭据使用既有 AWS profile，不打印 key。Receipt 位于 `.local/trader-validation-70/<run-id>/submission.json`，包含 Step ID、源文件 hash、完整 Spark 参数、S3 输出和配置 hash。默认输出为 `s3://draftkings-datalake/nba-sim/simulation/validation/trader70/<run-id>/`。已有输出前缀会被拒绝，失败后用新 run-id，保留失败证据。

单个 checkpoint 完成即写 `evidence/<game_id>/<decision>.json`；每场模型保存在 `models/<game_id>/`，含训练最大日期和规模。最终 `report.md`、`summary.json`、`predictions.csv`、`game-ledgers.csv`、`ledgers.csv` 和 `_SUCCESS.json`。失败写 `_FAILED.json`，不能把部分输出当完整评估。集群未配置 S3 LogUri 时，业务进度仍能从这些对象读取；必要时另查 EMR Step 的失败原因。

下载（替换 RUN-ID）：

```powershell
aws s3 cp s3://draftkings-datalake/nba-sim/simulation/validation/trader70/RUN-ID/report.md .local/trader-validation-70/RUN-ID/report.md --profile 699092321599_msba-699092321599-student-role --region us-east-1
```

## 已执行验证

- 改动前完整离线套件 80 项，79 通过、1 项缺 Java 跳过。
- 新增 trader 测试 18 项通过；引擎定长诊断回归覆盖在 8 项引擎测试中并通过。
- 五场本地完整回放预检均有十个合法、互不重叠的窗口。
- 默认 CLI dry-run 已实际执行，显示 150 份预测/150,000 条路径，没有 AWS 调用或 receipt 写入。
- 独立代码审查已完成，修正十回合诊断分母后无剩余重大问题；实际 Spark/cloud 成功须看后续运行记录。
- 最终完整离线套件运行 **99 项，98 通过、1 项因本地缺 Java 跳过**；四个相关 Python 源文件的 py_compile 通过。

## 实际云端运行记录

- 用户提供新集群后，2026-12-07 15:31:18 America/New_York 提交 **一个** Step `s-08271222GFE5NVHJZ94X`，读回状态 RUNNING。
- Run ID：`20261207T203114Z-af1e9658`；本地 receipt：`.local/trader-validation-70/20261207T203114Z-af1e9658/submission.json`。
- 输出：`s3://draftkings-datalake/nba-sim/simulation/validation/trader70/20261207T203114Z-af1e9658/`。源码 hash 与完整配置保存在 receipt 和独立 S3 source 前缀。
- 集群 Spark 3.5.8，AutoTerminate=false，idle policy 90,000 秒，无既有活动 Step。没有创建/终止集群或修改 Game Desk Bridge。
- Step 于 **2026-12-07 16:03:33 America/New_York COMPLETED**，Step 运行约 32 分 15 秒。Driver 报告耗时 1,879.47 秒，完成时间 21:03:28 UTC。
- `_SUCCESS.json` 实际读回 games=5、decisions=50；已下载 report.md、summary.json、predictions.csv、game-ledgers.csv、ledgers.csv、evidence.json。
- 独立本地复算验证 50 个时点、150 份各 1,000 路径的预测，五个模型训练最大日期均早于目标日，每组每场恰好七次正确。全部 **1,080 条**批量账本/ROI 与本地重算一致；逐场账本 **1,800 条**。读回统计及摘要保存 `verified-highlights.json`。
- 本批作业及 agent 未调用集群终止。最终只读检查发现集群在 **16:09:17 America/New_York TERMINATED**，状态原因为 `USER_REQUEST / Terminated by user request`，AutoTerminate=false；未通过审计确认具体操作者。终止发生在 Step 完成之后，S3 与本地结果已保留。没有提交额外 Step、重跑 1× 验收或启动/改写 Game Desk Bridge。完整投资 ROI、实际交易量与真实 DraftKings 市场优越性仍未验证。
