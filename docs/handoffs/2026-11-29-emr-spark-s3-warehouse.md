# EMR 复跑单场 ETL 与 S3 历史仓库 · 2026-11-29

下一步在 EMR 上用 Spark 复现已跑通的 MySQL 单场试点，再按批次扩展。历史仓库长期放在 S3，EMR 按需开启。本次记录方案；Spark 作业、S3 输出和跨集群读回均待实施。队友继续并行建设 Trader OLTP，后续接入业务 ETL。[分工交接](2026-11-28-parallel-historical-warehouse-and-oltp.md)

## 数据流与生命周期

1. Spark 通过 JDBC 从 RDS 历史源库读取所选比赛、球队及 play-by-play，把本批事件写入集群 HDFS。先检查按比赛提取的查询计划，避免逐场反复扫描源表。
2. Spark 从 HDFS 按比赛、节次与事件顺序重建回合。把通过校验的 `fact_possession` 和比赛、球队、日期维度以 Parquet 直接写到 S3。记录源比赛和起止事件、规则版本、拒绝原因及每批计数；检查维度键唯一性与回合关联完整性。
3. S3 保存仓库表文件；版本库保留表定义和重建脚本。有 Glue 权限时登记指向 S3 的表位置。以后新 EMR 集群可用 Spark SQL 直接查询 S3、构建状态分布；Athena 可在 EMR 关闭后做临时 SQL 查询。页面可复用已生成的分布。
4. EMR 终止时集群 HDFS 随之清空。终止前从 S3 读回本批结果、核对行数与样例，将批次状态和核对结果保存到集群外。半成品写入独立试点或批次路径；只发布已核对版本，失败后按批恢复。

## 下次从哪里开始

**当前读取入口见[最新 100 场批次](2026-11-29-possession-boundary-cases.md)。** 下方首次 100 场验证的 S3 输出已清理。

**100 场已在 EMR 完成。** 10 个赛季各 8 场常规时长和 2 场加时，共 46,011 条 RDS 事件；缺少逐事件数据的比赛按同赛季、同时长类别补选。本机从 RDS 提取原始输入经私有 S3 中转，EMR 将输入落 HDFS 并并行重建和核对。最终 Step `s-05429113LSOAXQ195HIR` 用时 56 秒；批次 `s3://draftkings-datalake/nba-sim/warehouse/validation100/9e95c12dee84436b81b8a0aaf4b81893/`。S3 独立读回 100 个唯一比赛审核结果、41 场通过、7,939 个回合，原试点 188 行边界与计数仍与 RDS 一致。20 场加时中 8 场通过；62 场含技术罚球，其中 24 场通过。通过场次中 52 次技术罚球单独记账，共 41 分。每场审核保留第一个隔离原因：球权冲突 37、特殊罚球 10、争球归属未知 3、未确定回合 3、节边界异常 3、重复事件 2、比分修正或缺失 1。下一次优先核对 37 场球权冲突的源事件。该批为分层验证样本，全量未运行。

**云端已通过单场验收。** EMR 首次通过 JDBC 将 RDS 数据写入 HDFS，随后 driver 在 SparkFiles 临时目录找不到回合 SQL。修复版优先读取 driver 旁的 SQL，在读取源数据前检查路径。集群 `j-0783625HYPYHLZ00ZOU` 的恢复 Step `s-01002061IA76O4JASUIH` 复用同场 HDFS 快照，状态 COMPLETED。S3 批次 `s3://draftkings-datalake/nba-sim/warehouse/pilot/24315a1c357c4556aa6353ab8f375bd1/` 已读回验收记录：466 个输入事件，30 支球队、1 场比赛、1 个日期、188 个回合，回合全部字段与 RDS 指纹一致。下一步是多场验证。

### 已准备的 EMR 单场作业（2026-11-29）

入口为 [PySpark 作业](../../scripts/warehouse/run_emr_pilot_warehouse.py)和[回合 SQL](../../scripts/warehouse/pilot_possession_query.sql)。本地 Spark 3.5.8 从这场 SQLite 原始比赛记录生成 30 支球队、1 场比赛、1 个日期、188 个回合；将回合按节次与起始事件排序，全部列的 SHA-256 与 RDS 整场表相同。Windows 缺少 Hadoop 的 winutils，本地验证使用内存输入；HDFS 中转、从 EMR 直连 RDS、S3 Parquet 写入和读回仍需集群实测。

学校账户在 us-east-1 可访问已有 bucket `draftkings-datalake`。作业发布目录为 `s3://draftkings-datalake/nba-sim/jobs/8c53208c7fa97c87/`。已用学生身份上传 Python、SQL、MySQL Connector/J 8.4.0 和含三个 AWS us-east-1 公开 RDS CA 的 PKCS12 文件，并核对每个对象的 SHA-256。RDS 实例 `draftkings-raw` 可用，VPC 为 `vpc-07573272d8a791344`，MySQL 端口为 3306。集群实例角色需能读作业前缀、读写试点结果前缀，并能通过网络及数据库认证。当前学生身份缺少枚举 Secrets Manager 的权限；如已有可用 secret，只需指定名称。

**启动方法**（在 EMR primary 的交互式 Linux shell 中）。将 `RDS_HOST` 和 `DB_USER` 设为已授权连接的 endpoint 和用户名；在本机可用 `aws rds describe-db-instances --db-instance-identifier draftkings-raw --region us-east-1 --query 'DBInstances[0].Endpoint.Address' --output text --profile <学校profile>` 取得 endpoint。运行时在终端私下输入数据库密码。无人值守的 YARN 作业可用 `--secret-id` 指定实例角色有权读取的现有 JSON secret（含 username、password）。

```bash
mkdir -p ~/nba-pilot-8c53208c7fa97c87
cd ~/nba-pilot-8c53208c7fa97c87
aws s3 cp s3://draftkings-datalake/nba-sim/jobs/8c53208c7fa97c87/ . --recursive
spark-submit --master yarn --deploy-mode client \
  --conf spark.sql.shuffle.partitions=4 \
  --jars mysql-connector-j-8.4.0.jar \
  --files pilot_possession_query.sql,rds-us-east-1.p12 \
  run_emr_pilot_warehouse.py --db-host "${RDS_HOST:?set RDS_HOST}" --db-user "${DB_USER:?set DB_USER}" \
  --truststore ./rds-us-east-1.p12 --work hdfs:///user/hadoop/nba-pilot \
  --output s3://draftkings-datalake/nba-sim/warehouse/pilot
```

每次运行分配独立目录，三个源表先落 HDFS 再读回。输出四张 Parquet 表；全部从输出路径读回核对后才生成 `verified/` 验收记录，内含输出位置、行数与指纹。读取成功批次需使用该目录，失败批次可能已有部分文件。为另一集群或 Athena 登记表时指向该批次下各表路径。集群创建、提交 Step 和全量加载仍待进行。

**最新单场基准（整场版）**：主表 `fact_possession` 改存整场重建，`fact_possession_pilot` 单独保留试点。用本地 0029600012 源记录在临时 MySQL 连跑最终 SQL 两次，输出逐行一致：466 个事件，188 个整场回合，35 个试点回合。湖人、太阳各 94 回合；逐节双方回合数分别为 24/24、25/25、25/25、20/20，各节时长合计 720 秒，主客终场 96–82。两队出手、罚球和失误均与本地 box score 一致。仅验证了这一场；待补其他比赛的特殊判罚。已在 draftkings-raw 的 nba_sim_dw 执行整场 ETL，独立连接读回 466 条事件、35 个试点和 188 个整场回合。湖人、太阳各 94 回合，比分 96–82，罚球出手 40/21；事件 361→366 为 4 分、2 次罚球。下文 24/35 均为旧规则对照；下一次 Spark 复跑整场应对照 188 行主表。

**同日更新：Workbench 罚球扩展。** 当前 SQL 保留旧版防守篮板试点行，另从确认的防守篮板起点识别普通罚球序列，按得分、末罚和后续球权核对结束位置；罚球顺序可按起止事件回查。使用本地 SQLite 的单场源数据在临时 MySQL 连跑两次，均为 466 条事件、35 个试点回合，其中 24 个原试点回合、11 个含罚球回合。事件 361→366 包含两罚、末罚未中、进攻篮板和三分命中，共 4 分。RDS 已读回这 35 个试点回合。特殊罚球、无法确认的边界及其他起始类型仍待覆盖。回放遇到已判罚球时跟随真实结果，到下一确认回合起点再预测；本 SQL 只建设历史样本。

- **开集群前**：先准备单场 PySpark 作业。在学校账户确认区域、可用 EMR release、预算和获准写入的 S3 前缀。用 `aws sts get-caller-identity` 核对身份，用 `aws emr list-clusters --active --region <region>` 查看现有资源。核对 EMR 到 RDS 的网络、数据库只读账号、JDBC 驱动和 S3 权限；凭据通过获准的安全方式提供。
- **单场对照**：使用比赛 `0029600012` 和整场规则，对照 466 条事件、188 个整场回合及 35 个试点回合；逐回合核对边界、得分、耗时，特别检查第一节事件 4→6 为 0 分、16 秒、1 次三分出手。RDS 已核实终场比分为 96–82。实际源 schema 以 Workbench 连接为准。
- **云端验收**：用 spark-submit 或 EMR Step 运行单场，将结果写入独立 S3 试点路径。从 S3 核对回合与维度，保留表定义、计数和耗时；再用新 Spark 会话或 Athena 验证查询不依赖旧 HDFS。
- **扩量**：先补开场、罚球、进攻篮板续攻和节末等规则，按场、按节核对比分和覆盖率，再批量处理目标常规赛。保留 Spark 实际处理百万级真实事件的过滤前后计数、运行时间与批次记录。24 个试点回合仅适合核对当前规则。

本交接更新了 11 月 28 日尚待确定的历史仓库存储选择。11 月 24 日的 [RDS → HDFS 交接](2026-11-24-rds-to-emr-hdfs-migration.md)仍可用于连接与传输检查；本次范围为文档与 Git 推送，云资源预算、权限和实际运行仍待落实。
