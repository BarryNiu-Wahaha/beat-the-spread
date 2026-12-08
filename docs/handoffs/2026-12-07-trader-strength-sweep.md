# 更强 Trader 权重：复用五场模型的对照实验

日期：2026-12-07，America/New_York。状态：**Step COMPLETED，50/50 节点、300,000 新路径已读回并独立复算**。来源是[已完成的五场实验](2026-12-07-trader-value-validation.md)，旧结果与模型保留，不被本次覆盖。

领导层数字文档：[自动 vs Trader 调整对照](../report/2026-12-07-trader-strength-sweep.html)。用户最后澄清主对照是“无人为调整、系统自动走” vs “同系统加入人为判断”；因此主表是 **自动权重1.0 vs 人工调整1.5/1.8/2.0**，1.2仅保留为历史参考，不作为替代自动组。

## 自动组 vs 加入人为判断：实际结果

自动组使用原 engine 的未调整分布，随着每个已观测比赛状态更新。人工组使用同一模型、状态、种子与预算，假设80%方向判断正确；不是测得真实 trader 能力。五场各十节点、二十组错误位置安排，游戏等权。以下误差越低越好。

| 策略 | Brier | 分差 MAE | 总分 MAE |
| --- | ---: | ---: | ---: |
| 自动，无人为调整（1.0） | 0.14310 | 8.290 | 25.459 |
| 自动系统 + Trader 1.5 | 0.14254 | 8.267 | 25.476 |
| 自动系统 + Trader 1.8 | 0.14545 | 8.319 | 25.419 |
| 自动系统 + Trader 2.0 | 0.14457 | 8.266 | 25.418 |

相对自动组，平均预测变化绝对值随强度增加：1.2的分差/总分约0.327/0.485分，1.5约0.462/0.654分，1.8约0.631/0.887分，2.0约0.684/0.993分。但是更大变化没有一致转化为更小误差；差异尚未排除MC与小样本影响，不能声称稳定优越。

### 同一假设账本的八组结果

每场$100,000、主队/客队各50%、调价后资金量不变，五场总$500,000；整批假设增量成本$250。增量均相对自动组，不是真实DraftKings原报价或真实客户盈亏。

| 倍率 | 假设正确率 | 平均增量毛利 | 平均净增量 | 该成本假设下ROI |
| --- | ---: | ---: | ---: | ---: |
| 1.2（复用） | 70% | −$132.37 | −$382.37 | −152.9% |
| 1.2（复用） | 80% | +$363.42 | +$113.42 | +45.4% |
| 1.5 | 70% | +$1,499.34 | +$1,249.34 | +499.7% |
| 1.5 | 80% | +$1,461.22 | +$1,211.22 | +484.5% |
| 1.8 | 70% | −$2,081.69 | −$2,331.69 | −932.7% |
| 1.8 | 80% | −$2,407.31 | −$2,657.31 | −1,062.9% |
| 2.0 | 70% | −$521.92 | −$771.92 | −308.8% |
| 2.0 | 80% | −$1,255.25 | −$1,505.25 | −602.1% |

1.5/80%的增量毛利错误位置范围为 **−$4,964.39 至 +$5,634.64**；所有组的范围均跨零。不能把范围当置信区间，也不能把选出的这五场开发结果当长期盈利证明。1.5/1.8/2.0下遇到的历史池最小有效样本量分别约27.28/25.16/19.90，强权重使部分历史支持变弱，须保留这一限制。

## 本轮确认的范围

用户要求只新增 **1.5、1.8、2.0** 三档 trader 权重。原 1.2 已有，不重跑。每场十个调整节点、每次有效十个主队回合；五场和五十个节点、种子、1,000 路径预算均保持一致。此前用户提出 80% 判断正确率，因此同一批预测分别汇总 70% 和 80%，不增加模拟预算。80% 是人为设定的八次正确、两次反向；不是测得真实 trader 能力。

用户后来询问内部历史检索权重，已明确回答：**本轮没有改变历史模型的 recency、球队加权或状态匹配规则**。此前提出提高近三年数据权重仍需另组模型对照；当前强度实验不将其混入，以隔离 trader 倍率效果。不要声称本次已实施近期数据加权。

## 复用与新增计算

- 复用 source run `20261207T203114Z-af1e9658` 的五场模型、所有 baseline 与 1.2 up/down 预测、方向标签和 RNG seeds。
- 只计算五十节点 × 三强度 × 上/下两方向 = **300 份新预测、300,000 条完整剩余比赛路径**。
- 将每节点六份预测放到一个 Spark job；每 partition 构建一次模型，不使用跨比赛的隐式 worker cache。
- 70% 七次正确 masks 与旧结果完全一致；80% 每组从其三次错误中固定随机修复一次，构成成对比较。所有倍率使用同一组判断安排。
- 1.2/80% 直接从保存预测重新组合，不重新模拟。输出包含四倍率 × 两准确率，共八组结果。

## 文件与命令

- 配置：`data/metadata/trader_validation_strength.json`。
- Pure helper：`scripts/simulation/trader_strength.py`；批量入口：`scripts/simulation/emr_trader_strength.py`。
- 提交器复用 `scripts/simulation/run_trader_validation.py`，检测 reuse config 后只打包强度 driver/helpers/engine；不上传模型构建脚本。
- 新集群：用户提供 `j-00983591DA2OAIULI3YF`，已只读检查 WAITING、Spark 3.5.8、AutoTerminate=false，初次检查无活动 Step。提交前还会复查，不创建/终止集群、不改 Bridge。

```powershell
& 'D:/Miniconda3/envs/msba/python.exe' scripts/simulation/run_trader_validation.py --config data/metadata/trader_validation_strength.json --run-id strength-preparation-only
& 'D:/Miniconda3/envs/msba/python.exe' scripts/simulation/run_trader_validation.py --config data/metadata/trader_validation_strength.json --cluster-id j-00983591DA2OAIULI3YF --submit
```

## 证据与限制

已执行新增测试先失败后通过；trader 相关 25 项离线测试通过。真实旧结果在新 helper 下重算：七次正确 masks 和全部 1,080 条 ROI 均复现不变。测试覆盖源数据缺失/重复、预算/种子变化、未来模型/错误路径拒绝、六份合批预测与逐份运行一致、默认 dry-run 预算正确。

历史 DraftKings closing/live odds 与真实投注流水仍然缺失。财务账本仍为明确假设：每场 $25k/$100k/$500k，主队资金 30%/50%/70%，场景资金保留 75%/100%，整批假设成本 $50/$250/$1,000。主展示 $100k/game、50:50、资金不变、成本 $250。更强权重可以放大正确或错误判断，不保证更准或盈利。

这些仍是已经看过结果的五场 development sensitivity case，不是新的盲测。新结果不覆盖原始负收益试点，不按结果修改旧配置。

## 实际提交记录

- 新集群 `j-00983591DA2OAIULI3YF` 到 WAITING 后，复查无活动 Step，Spark 3.5.8、AutoTerminate=false、独立 idle policy 90,000 秒。
- 完整离线套件 **106 项，105 通过、1 缺 Java 跳过**；语法与 git diff --check 通过。独立 reviewer 重跑强度测试 7/7 通过，无本次固定配置的阻断问题。
- 于 **2026-12-07 17:31:01 America/New_York** 提交 Step **`s-07050781YNQ8C1GBJ2T1`**，读回 RUNNING。
- Run ID：`20261207T223057Z-10b1e20e`。源码前缀后缀 `sources-f1ad229ca795a0b6`；configuration SHA256 `0a238e155bbf4fd368117066c4beb96e7888ddeafab59ae28bdd9b87d3065aa9`。
- 输出：`s3://draftkings-datalake/nba-sim/simulation/validation/trader70/20261207T223057Z-10b1e20e/`。
- 本地 receipt、最终下载目录：`.local/trader-validation-70/20261207T223057Z-10b1e20e/`。
- 每个完成节点写 `progress/<game_id>/<decision>.json`，三份权重 evidence 分别保存；复用模型 manifest 下 `reused=true`。最终 root report/summary/comparison.csv、各 `weight-X/accuracy-Y/` 完整报告与 `_SUCCESS.json` 为验收依据。
- Step 于 **2026-12-07 17:44:40 America/New_York COMPLETED**。Step墙钟约13分39秒；driver elapsed767.64秒，完成于22:44:37 UTC。
- `_SUCCESS.json` 已读回：games5、decisions50、new_forecasts300、new_paths300000。根report/summary/comparison.csv/evidence与八组完整report/summary/CSV均已下载。
- 独立复算：全部 **8,640条批量账本、14,400条逐场账本、1,600条评分记录**匹配；旧baseline/1.2证据、状态、seed、方向、窗口与reference逐字段不变。旧1.2/70%的全部ROI完整复现。模型未重建，baseline及1.2未重算路径。摘要保存`verified-highlights.json`。
- 本轮代码与agent未创建或终止集群、未改Game Desk Bridge；没有执行近期历史权重重建。源码及配置hash在新receipt和S3 source前缀保留。
