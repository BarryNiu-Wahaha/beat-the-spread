# 常规赛全量历史 Warehouse 已在 EMR 完成

现行全量 S3 批次为 `s3://draftkings-datalake/nba-sim/warehouse/regular-season/regular-20261129-mx2nzjyg/`。从该路径下的 `fact_possession/` 读取回合；`season_summary/` 给出每个赛季、每种状态的比赛、事件与回合数。`game_audit/` 可查单场状态，`excluded_segments/` 可查部分保留场次跳过的片段。日期和球队维度全库共享。本次尚未接入 simulator。

2026-11-29，本机通过 MySQL login path 对 RDS 做一次只读流式提取，扫描 13,592,899 条 play-by-play；筛出常规赛事件 12,466,438 条并按赛季写入私有 S3 输入快照。EMR 集群 `j-0783625HYPYHLZ00ZOU` 的 Step `s-050976817BB1FDX5X7A4` 用时 11 分 42 秒，状态 COMPLETED。Spark 将事件落 HDFS，以赛季和比赛为键并行重建，在 S3 发布按赛季分区的 Parquet。所有赛季由同一个 Step 处理，入口支持指定单季输出到新目录。

| 比赛审核结果 | 场数 | 入仓回合 |
| --- | ---: | ---: |
| 完整 | 9,603 | 1,833,121 |
| 部分 | 16,442 | 2,987,411 |
| 有逐事件数据，整场隔离 | 1,346 | 0 |
| 缺少逐事件数据 | 32,801 | 0 |
| 合计 | 60,192 | 4,820,532 |

RDS 比赛表覆盖 70 个常规赛赛季，其中 26 个赛季有目标比赛的逐事件记录，包括 1996–97 至 2022–23 中除 2012–13 外的赛季；有记录的赛季也存在缺场。隔离最多的原因是比分修正或缺失（961 场），其次为特殊罚球（217 场）。后续按状态抽样时应结合各赛季实际覆盖。

验收时 Spark 从 S3 读回并核对目标比赛、逐赛季事件数、逐场回合数；对 100 场基准的全部审核行和 18,325 个回合做双向逐行多重集比较，结果相同。另从 S3 下载审核表，与源快照独立比对全部 60,192 个比赛 ID、赛季及逐场事件数。100 场对照目录继续保留。

提取入口是 [extract_regular_season_data.py](../../scripts/warehouse/extract_regular_season_data.py)，计算入口是 [run_emr_regular_season_warehouse.py](../../scripts/warehouse/run_emr_regular_season_warehouse.py)，复用 [batch_v3 回合规则](../../scripts/warehouse/possession_reconstruction.py)。作业与输入快照分别保存在同一 bucket 的 `nba-sim/jobs/regular-20261129-mx2nzjyg/` 和 `nba-sim/input/regular-20261129-mx2nzjyg/`。下一阶段为从现行全量回合表构建 simulator 的条件抽样分布。
