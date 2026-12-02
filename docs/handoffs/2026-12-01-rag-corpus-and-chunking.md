# NBA 研究助手的语料与文本切分 | Corpus and chunking for the NBA research chatbot

**交接日期 / Handoff date** 2026-12-01 · Research & Review

我们为交易员的研究问答整理了 **2,100 份本地文档，切成 12,762 个可追溯的文本片段**。这项工作解决两个问题：哪些资料在比赛当时已经发表？检索到一段话后，能否找到对应的文章或报告页？当前交付是可供生成 embeddings 的 JSONL 文件。本批已写入 Atlas 的 nba_project.research_documents 和 research_chunks，并逐条读回核对全部字段。向量生成和 Qdrant 检索待实施；随后补采的早期新闻与历史伤病变动表仍在本地。

We prepared **2,100 local documents and 12,762 traceable text chunks** for the trader-facing research chatbot. Two questions shaped the work. What evidence had been published by the time of a game? When retrieval returns a passage, can a reader find the article or report page behind it? The current deliverable is a JSONL file ready for embedding. This batch was uploaded to the research_documents and research_chunks collections in nba_project and every record was read back and compared field by field. Embedding and Qdrant retrieval are pending. The later historical news and injury-transaction batches remain local.

| 语料 / Source material | 独立文档 / Documents | 片段 / Chunks | 切分单位 / Unit |
|---|---:|---:|---|
| Guardian NBA 新闻 / NBA-tagged news | 1,787 | 11,206 | 有重叠的连续词段 / Overlapping word windows |
| NBA 官方伤病报告 / Official injury reports | 308 | 1,551 | 每个 PDF 页一段 / One chunk per PDF page |
| 官方来源伤病摘要 / Summaries of official injury updates | 5 | 5 | 每条摘要一段 / One chunk per summary |
| **总计 / Total** | **2,100** | **12,762** | |

## 1. 为什么回填历史资料？ | Why collect historical evidence?

项目有三个页面：比赛监控、场景模拟、研究与调整记录。Chatbot 属于第三页。S3 里的常规赛回合供模拟器抽样；新闻和伤病文档供 chatbot 引用。我们先从 2026 年的新闻和报告做起，随后核对发现，本地 play-by-play 截止于 **2023-06-09**，常规赛逐事件数据截止于 **2023-04-09**。因此先回填 2020–2023 年，再向前补到 2015 年。回放时，检索还需要按当时的截止时间过滤证据。

The application has three pages: Game Monitoring, What-if Simulator, and Research & Review. The chatbot belongs on the third page. The simulator samples historical possessions from S3; the chatbot cites news and injury evidence. We started with recent material, then checked the replay dates. Local play-by-play ends on **June 9, 2023**, and regular-season events end on **April 9, 2023**. We therefore collected 2020–2023 documents and extended coverage back to 2015. Replay retrieval will need a publication-time cutoff for each question. [Warehouse handoff / 仓库交接](2026-11-29-full-regular-season-warehouse.md)

## 2. 如何采集和去重？ | How did we collect and deduplicate the documents?

**新闻。** 从已验证写入 Atlas 的 10 篇样本开始，复用 Guardian 采集器按发布时间逐月查询 `sport/nba`，每页最多 50 条，显式请求 `bodyText`。保留原始 API 分页、来源 ID、标题、URL、发布时间、获取时间和正文，逐月对照分页数与唯一 ID 数。只有正文非空的记录才进入切分。这个查询覆盖 Guardian 的 NBA 标签，主题和报道密度随时间变化。

**News.** Starting with ten articles previously verified in Atlas, we queried the Guardian API month by month using the NBA tag, publication date, a page size of 50 and the article body field. We saved raw response pages and normalized records with source ID, title, URL, publication and retrieval times, and body text. Monthly checks reconciled pagination and unique IDs. Only records with text entered the corpus. Coverage reflects the publisher’s tagging and editorial selection. [Collector / 采集脚本](../../scripts/data_ingestion/collect_guardian_to_mongodb.py)

| 采集批次（按实施顺序） / Batch in collection order | 月窗口 / Monthly windows | 返回记录 / Records | 有正文 / With text |
|---|---:|---:|---:|
| 2023-11-17 至 / to 2026-11-17 | 37 | 389 | 388 |
| 2020-01-01 至 / to 2023-12-31 | 48 | 577 | 574 |
| 2015-01-01 至 / to 2019-12-31 | 60 | 838 | 834 |

最早的 10 篇已包含在 388 篇中；两个批次在 2023 年末重复 9 篇。我们用 Guardian 文章 ID 去重，重复时选获取时间较晚的非空正文。最终新闻数为 **388 + 574 + 834 − 9 = 1,787**。2020 年直接复用已有批次。

The original ten are included in the 388. Nine articles appear in both batches that cover late 2023. We keyed articles by Guardian ID and retained the more recently retrieved nonempty copy, giving **1,787 unique articles**. The 2020 records were reused. For historical review, a publication timestamp establishes when an article first appeared; a later download may contain subsequent edits.

**伤病报告。** 按发布时点保存官方 PDF，提取每页文字，检查报告内的日期和时间。用来源 URL 和 PDF 内容的 SHA-256 指纹识别版本。同一天多个时点的报告分别保留，便于研究状态更新。原始 PDF 与其提取文本合计为一份报告。

**Injury reports.** We retained each downloaded official PDF, extracted text by page and checked the date and time printed in the report. A source URL and SHA-256 hash identify a PDF version. Intraday editions remain separate so a researcher can trace changes. The PDF and its extracted text count as one document.

| 期间 / Period | 实际覆盖 / Observed coverage |
|---|---|
| 2026 年 11 月 / November 2026 | 连续 30 天，每天 6 个时点，共 180 份、1,076 页 / 180 reports and 1,076 pages across six snapshots per day for 30 days. |
| 2020–2023 | 抽取 195 个时点，成功 128 份，覆盖 126 个日期；67 个链接返回 HTTP 403 / 128 reports on 126 dates from 195 sampled slots; 67 requests returned HTTP 403. |
| 2015–2019 | 2018–2019 年抽查的 98 个 PDF 链接均返回 403。另存 5 条可核对的官方来源摘要，每年一条 / All 98 sampled PDF links for 2018–2019 returned 403. Five separately labeled factual summaries cover selected official updates, one per year. |

## 3. 我们怎样切分？ | How does chunking work?

### 新闻 / News

1. **计数。** 按空白分隔正文，连续的非空白字符算一个词。每段最多 220 词；原文中的标点和大小写保留。 **Count.** Count whitespace-delimited words and take up to 220 per window. Preserve the original passage, including punctuation and case. These counts are in words; embedding models measure tokens separately.
2. **选段尾。** 如果还有后文，从候选窗口的末词向前检查最多 50 个词。找到以句号、问号或感叹号结束的词就在那里截断，检查时允许标点后跟闭引号或右括号。找不到就按 220 词截断。文章末段取剩余全文。 **Choose the end.** For a nonfinal window, scan its last 50 words backward for sentence-ending punctuation, allowing trailing quotes or closing brackets. Use the first match encountered. Otherwise keep the 220-word boundary. A final window includes the remaining text.
3. **保留上下文。** 新段从上一段最后 30 词开始，再继续向后取词。相邻段共享这 30 词，跨段的信息仍有上下文，每篇文章独立切分。 **Overlap.** Start the next window with the previous window’s last 30 words. This preserves context across boundaries. Each article starts a fresh sequence.

**真实示例 / Worked example.** 湖人球员 Danny Green 的一篇 2020 年报道共有 406 个空白分隔词，分成以下三段。The 406-word article about Lakers player Danny Green produced the following three chunks. Positions are one-based and inclusive. [Guardian 原文 / Source article](https://www.theguardian.com/sport/2020/oct/11/danny-green-la-lakers-missed-shot-game-5-nba-finals)

| `chunk_index` | 原文词位置 / Word positions | 段长 / Words | 与上一段共享 / Shared with previous |
|---:|---:|---:|---|
| 0 | 1–189 | 189 | — |
| 1 | 160–364 | 205 | 160–189 |
| 2 | 335–406 | 72 | 335–364 |

### 伤病报告与摘要 / Injury reports and summaries

每页 PDF 生成一个 chunk，页内文字按提取顺序合并并规范空白；页码从 1 开始，段序号从 0 开始。这样可以直接引用某一版报告的某一页。页内可能有多个球员、球队或比赛，表格的视觉布局会在提取时丢失；需要确认某行归属时可以回看原 PDF。5 条早期摘要各自生成一段，保留摘要类型和官方来源链接。

Each PDF page becomes one chunk, with whitespace normalized in extraction order. Page numbers start at 1 and chunk indices at 0. A citation can therefore identify an edition and page. A page can contain several players, teams or games, and text extraction flattens the table layout. The original PDF provides the reference for checking a row. Each of the five early summaries becomes one chunk carrying its own summary label and source link.

## 4. 文件里有什么？ | What is in the local files?

JSONL 是文本格式，每行是一个可以单独读取的 JSON 对象。新闻和报告正文文件每行代表一份文档；统一切分文件每行代表一个片段。下列路径相对于项目根目录，原始数据保存在项目机器本地。

JSONL stores one independently readable JSON object per line. Document files contain one article, report or summary per line. The combined chunk file contains one passage per line. The paths below are relative to the project root and refer to local data.

| 文件 / File | 用途 / Purpose |
|---|---|
| `data/collected/guardian_*_body/` | `pages/` 原始分页 JSON，`news.jsonl` 正文与元数据，`coverage.json` 逐月核对 / Raw response pages, normalized articles and monthly reconciliation. |
| `data/collected/rag_2026_11/` · `data/collected/replay_2020_2023/` | `pdf/` 保存原件；两批提取文本分别为 `injury_reports.jsonl` 和 `injuries.jsonl` / Original PDFs and the respective report-text files. |
| `data/collected/injury_2015_2019/selected_source_summaries.jsonl` | 5 条摘要及官方链接 / Five factual summaries with official source links. |
| **`data/collected/rag_chunks/chunks.jsonl`** | **向量化的输入，每行一个片段 / Input for embedding, one chunk per line.** |

每个片段都记录 `text`、`document_type`、`title`、`source`、`url`、`published_at_utc`、`doc_id`、`revision`、`chunk_index`、`page` 和 `id`。新闻与摘要的版本指纹来自正文；报告的版本指纹来自 PDF 字节。片段 ID 是由文档 ID、版本、段序号、页码及文本确定的 UUIDv5，同样的输入会得到同样的 ID。

Each chunk carries its text, material type, citation fields, publication time, document ID, revision, position, page and unique ID. Article and summary revisions use a hash of the text. Report revisions use the PDF hash. A deterministic UUIDv5 identifies the chunk from its document ID, revision, index, page and text.

## 5. 验收与下一步 | Verification and next step

交接时逐行读回了 12,762 个片段，检查正文非空、ID 唯一、同文档段序号连续。对所有相邻新闻段检查了 30 词重叠，对全部报告检查了页码连续。以上结果验证了本地切分；检索准确率、回答引用质量和历史时间过滤仍需在索引建成后用问题集验证。

We read back all 12,762 chunks, checking nonempty text, unique IDs and consecutive indices within each document. We verified the exact 30-word overlap for every adjacent news pair and consecutive page numbering for each report. Retrieval accuracy, citation quality and historical cutoff behavior still need evaluation against a question set once the index exists.

下一阶段计划由 **MongoDB Atlas 管理完整文档与版本，Qdrant 存储片段向量与检索元数据**。将问题和片段使用同一兼容的 embedding 模型编码，通过发布时间过滤候选，最后把答案连回原文或 PDF 页码。目前可交接给下一位开发者的输入是本地 `chunks.jsonl`。

The planned next stage uses **MongoDB Atlas for source documents and revisions, and Qdrant for chunk vectors and retrieval metadata**. Encode queries and passages with a compatible embedding model, apply the publication-time cutoff and link answers back to the article or PDF page. The local chunk file is the input available for that work.
