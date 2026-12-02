# Workbench 历史数据 ETL 交接 · 2026-11-28

**用户已在 Workbench 对 RDS 成功运行单场 ETL**，报告结果为 **96:42、466 条事件、24 个试点回合**。两项计数与本地记录一致；本地记录的主客终场比分为 96:82。交接时未取得带列名的 RDS 结果行，比分差异仍待核对。

## 脚本当前覆盖范围

[试点 SQL](../../scripts/warehouse/build_mysql_pilot_warehouse.sql) 从历史源库读取，写入 `nba_sim_dw`。下方查询使用本地工作区设置的源库名 `original_warehouse`，运行前按实际连接核对源库名。脚本加载球队维度，并对 `@load_game` 指定的一场常规赛加载比赛、事件和可识别的部分回合。默认比赛为 1996-11-01 湖人对太阳，ID 为 `0029600012`。同场重跑会在事务内替换该场目标回合和事件。

## 可供对照的本地结果

此前在独立本地 MySQL 实例载入这场比赛的 SQLite 源数据后，连续执行脚本两次，两次均得到 466 条事件、24 个试点回合，主客终场比分为 96–82。第一节事件 4 到 6 对应湖人防守篮板后进攻，得 0 分、耗时 16 秒、三分出手 1 次。24 仅统计防守篮板起始且结束方式明确的部分回合。这个样本存在选择偏差，不能用来估计整场进攻分布。

## 下次从哪里继续

2026-11-29 已确定下一阶段在 EMR 对照复跑，长期仓库存入 S3；实施入口见[新交接](2026-11-29-emr-spark-s3-warehouse.md)。以下只读查询供单场对照使用。

1. 先在 Workbench 执行以下只读查询，保存带列名的结果。第一条并排显示源库与目标库的主、客队终场比分；第二条取同场最后一条非空事件比分，原文顺序为客队在前、主队在后。将三处数值与用户报告及本地记录核对，记录差异出现在哪一处，无需重新加载。

   ```sql
   SELECT g.game_id, s.pts_home AS source_home, s.pts_away AS source_away,
          g.home_final AS dw_home, g.away_final AS dw_away
   FROM nba_sim_dw.dim_game AS g
   JOIN original_warehouse.game AS s ON s.game_id = g.game_id
   WHERE g.game_id = '0029600012' AND s.season_type = 'Regular Season';

   SELECT period_no, event_no, score_text AS away_home
   FROM nba_sim_dw.fact_event
   WHERE game_id = '0029600012' AND score_text IS NOT NULL
   ORDER BY period_no DESC, event_no DESC LIMIT 1;
   ```
2. 用户需要的最终交付是批量加载目标范围内的历史比赛。先检查实际索引和查询计划，避免为每场比赛重复扫描全量事件。为批量作业提供按场核对、失败记录和恢复入口。
3. 扩展并验证开场首攻、进攻篮板续攻、罚球、同时间事件、节末与加时。按场、按节核对得分、时钟、球权和回合覆盖情况，再将事实表用于 Spark 条件分布查询。

本交接更新的是历史 Warehouse 的实施进度。[并行分工交接](2026-11-28-parallel-historical-warehouse-and-oltp.md)仍适用：队友负责 Trader OLTP，后续接入业务 ETL。
