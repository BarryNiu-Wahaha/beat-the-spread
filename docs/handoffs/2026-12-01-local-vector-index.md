# 本地语义检索：建库与查询 | Local vector index and retrieval

2026-12-01 · Research & Review

## Final handoff — 2026-12-01 22:09 America/New_York

The Research & Review RAG path is complete on this workstation. The Streamlit page performs one user-facing action: it embeds the question, retrieves five distinct evidence documents from local Qdrant, sends those passages to OpenAI, and displays the answer above collapsed source panels. The fixed answer model is `gpt-6-luna`. Its system instructions require evidence-only answers, numbered citations, dates and speaker attribution, and explicit disclosure when the supplied evidence is insufficient.

Verified components:

- Atlas contains 2,100 versioned source documents and 12,762 traceable chunks; the prior readback matched every exported record.
- Local Qdrant contains all 12,762 BGE-M3 INT8 vectors. A live Curry/Kerr query returned five distinct news documents.
- The real OpenAI Responses API accepted `gpt-6-luna` and returned a nonempty answer with citation `[1]`. This supersedes the earlier `api.responses.write` failure.
- Streamlit responds at `http://127.0.0.1:8501` while the local process is running. The progress bar and manual search-first flow were removed.

Run from the repository root:

```powershell
python -m pip install -r requirements.txt
python -m streamlit run scripts/RAG/research_dashboard.py
```

Required private configuration: `OPENAI_API_KEY` for answer generation and `MONGODB_URI` for the optional complete-document expansion. Neither value is stored in Git. The dashboard also requires the ignored local corpus under `data/collected/rag_chunks/`, the local Qdrant directory under `.local/qdrant-research/`, the cached BGE-M3 model files, and `data/raw/nba.sqlite` for the player selector. A fresh GitHub clone therefore contains the application code and reproducible instructions, but not the private/local data stores.

Remaining work is optional evaluation and coverage expansion: compare the 41,836 parent-child windows against the current parent chunks, add timestamped coach comments and successive injury-report editions, and evaluate retrieval with a labeled question set. These items do not block the current Research & Review demonstration.

The progress notes below are retained as implementation history. Any statement below saying the index was incomplete or live generation was unverified has been superseded by this final handoff.

## 全量完成与页面连接 | Full index and UI verified — 2026-12-01 20:24

12,762 / 12,762 个点已持久化，建库进程已退出；自动查询生成五条结果。Research Dashboard 现默认 Semantic search。Streamlit AppTest 实际运行 Qdrant 查询，Curry/Kerr 脚踝问题首条命中 2016-04-17 对应报道，五份去重文档返回；点击 Atlas 全文按钮也成功返回正文。

All 12,762 points are persisted and the builder exited. The queued query produced five results. Streamlit now defaults to Semantic search. A real AppTest query ranked the April 17, 2016 Curry/Kerr report first, returned five distinct sources, and successfully expanded a complete source from Atlas.

页面搜索覆盖所有年份，测试也返回较晚年份报道，日期需结合问题解读。完整 OpenAI 回答仍待单独验证。下方进度百分比是历史检查点。

The UI searches all years and the test also returned later articles; readers must interpret dates against their question. Live OpenAI answer generation remains separately unverified. Progress percentages below are historical checkpoints.

## 最新进度 | Latest checkpoint — 2026-12-01 19:22 America/New_York

本节更新下方早期进度。已只读核实 **8,220 / 12,762 个向量（64.4%）**，剩余 4,542 个。CPU 建库 PID 30304 仍运行，每批 12 段，按正文字符数从短到长处理。查询验收文件尚未生成。

This section supersedes earlier progress notes below. **8,220 of 12,762 vectors (64.4%)** were confirmed on disk, with 4,542 remaining. CPU builder PID 30304 was active. Full-corpus query verification remains pending.

**Streamlit / OpenAI** 已实现可选球员、关键词或语义检索、五份去重证据、日期、引用和 Atlas 全文展开。页面按用户确认取消截止时间选择；命令行仍保留 --as-of 用于历史验收。球员过滤目前为姓名文本匹配。点击 Generate answer with OpenAI 后发送问题和证据，使用 OPENAI_API_KEY，模型可配置，默认 gpt-4.1-mini。已通过页面和 SDK 离线测试；真实 API 回答、UI 语义检索及 Atlas 按钮端到端验证仍待执行。

The UI supports optional player selection, keyword or semantic retrieval, source citations and Atlas document expansion. It has no date-cutoff control; the CLI retains --as-of. Player filtering matches textual names. OpenAI answer generation is implemented with numbered citations, an environment-provided key and a configurable model. UI rendering and SDK compatibility passed offline checks; live API generation and UI semantic/Atlas integration remain to be verified.

**继续工作 / Continue**

1. 先检查建库进程与磁盘计数。若进程结束且不足 12,762，运行 build 续跑。完整后关闭写进程，再执行查询。 / Check the writer and count before resuming. Run queries after completion.
2. 已安排等待进程退出后生成 .local/qdrant-research/curry-query-readback.jsonl，接手时确认实际结果。 / Verify the queued query readback file rather than assuming it succeeded.
3. 测试 Streamlit 语义搜索，再执行一个真实 OpenAI 问题，核对证据引用。 / Verify UI search and one live OpenAI answer.
4. parent–child 方案 B 的 41,836 个本地子段待向量化与同题比较。教练赛前发言、同场连续伤病报告与实体标签列为后续工作。 / Encode and compare B later; pregame coach comments, successive injury reports and entity tagging remain future work.

MongoDB 已验收 2,100 份文档与 12,762 段。早期新增新闻与伤病变动表仍在本地。此前已核实的远端提交为 de2ac77，随后 Streamlit/OpenAI 页面与这次交接更新是本地改动。

Atlas has the verified 2,100-document / 12,762-chunk corpus. Later historical additions remain local. The last verified published commit is de2ac77; subsequent dashboard work and this update are local changes.

## 当前范围 | Scope

方案 A 使用与 Atlas 已验收批次对应的 2,100 份文档、12,762 个父段。方案 B 的子段和后来补采的早期新闻、伤病名单变动记录留到后续实验。输入及切分规则见[语料交接](2026-12-01-rag-corpus-and-chunking.md)。

Baseline A uses the 12,762 parent passages from the 2,100-document Atlas batch. Child windows and the later historical backfills are reserved for subsequent experiments. The linked corpus handoff documents the inputs and chunking rules.

## 向量库结构 | Collection schema

本机用 Qdrant Client 的持久化 local mode。库目录为 `.local/qdrant-research/`。一个 collection 对应一种切分、模型版本和输入快照。脚本用模型 revision 和输入文件 SHA-256 前缀生成名称。一个 point 代表一个 chunk。

Local Qdrant persists under `.local/qdrant-research/`. A collection identifies the chunking scheme, model revision and input snapshot. Each point represents one passage.

| 字段 / Field | 内容 / Contents |
|---|---|
| Point ID | 与 Atlas `nba_project.research_chunks._id` 相同的 UUID / Same UUID as the Atlas chunk |
| Vector | 1,024 维归一化 dense embedding，Cosine 距离 / 1,024 normalized dense dimensions, cosine distance |
| Payload | text, doc_id, revision, chunk_index, document_type, title, source, url, page, published_at_utc |
| published_epoch | UTC 时间戳，用于数值范围过滤 / Numeric UTC timestamp for the as-of filter |

本机用 BAAI/bge-m3 的 Xenova INT8 ONNX 转换版，固定 revision `4de13258303883538bd53b696b452bf8099f0858`，取 `sentence_embedding` 输出。批量建库和提问使用同一模型、tokenizer 与归一化。当前实际使用 ONNX Runtime 的 CPUExecutionProvider。数据文件保留在本地，MongoDB 保存可追溯的文档与版本。

The encoder uses the pinned Xenova INT8 ONNX conversion of BAAI/bge-m3 and its sentence embedding output. Queries use the same tokenizer, weights and normalization as the corpus. Dependencies include tokenizers, NumPy, huggingface_hub and qdrant-client, and onnxruntime for CPU inference.

## 运行 | Run

在仓库根目录使用项目 Python 环境。首次运行下载公开权重；重跑 build 会跳过已写入的 ID。本地库采用单进程访问，建库结束后再打开查询进程。

Run from the repository root in the project Python environment. Model weights are cached locally. Restarting the build resumes by point ID. Close the writer before opening another process against the same local Qdrant path.

```powershell
python scripts/RAG/research_vector_index.py build --batch-size 12
python scripts/RAG/research_vector_index.py query "What did Kerr say about Curry's ankle before Game 2 against Houston?" --as-of 2016-04-17T17:00:00Z --type news --top 5
```

## Query 如何工作 | Query path

1. 输入自然语言问题和带时区的回放时点，可选择文档类型。 / Supply a question, a timezone-aware cutoff and optionally a source type.
2. 将问题编码一次。Qdrant 只在发布时间不晚于截止时间且符合类型的候选中检索，按余弦相似度排序。 / Encode the question once and rank eligible passages by cosine similarity.
3. 命令返回 chunk ID、分数、正文、原文链接、发布时间及 PDF 页码。Qdrant payload 足以展示检索结果。要读 Atlas 完整版本，用 chunk ID 查 research_chunks，再用 document_version_id 查 research_documents。 / The CLI returns evidence passages and citations. To read the complete Atlas source version, follow the chunk ID to its document_version_id.
4. 这是检索接口。后续 chatbot 仍需组织回答、区分消息来源和推测。发布时间过滤不能证明后期修订的全文在比赛当时已经可见。 / Answer generation, attribution and revision-aware historical eligibility remain separate tasks.

## 未来工作 | Future work

- 补充带时间戳的赛前教练发言，记录发言人、球队、比赛和可引用原文，优先关注轮换与上场时间。 / Collect timestamped pregame coach comments on rotation and minutes with speaker attribution.
- 补齐同一球队、同一场比赛的连续伤病报告版本，比较状态变化和最早可知时点。 / Collect successive injury-report editions for the same team and game and trace status changes.
- 用同一组标注问题比较 A 和 parent–child 方案的前五命中、延迟、索引体积，以及是否混入截止时间之后的证据。 / Compare retrieval quality, cutoff behavior, latency and index size on the same labeled questions.

## 提交时的验证 | Verification at this checkpoint

CPU 小样本已实际完成建库、关闭后重开、按 ID 续跑和截止时间过滤。四个测试点中只有符合截止时间的两个返回。全量 CPU 作业独立运行；本次提交时最近确认已持久化 1,404 / 12,762 个点。全库检索验收须等 build 完成后执行。

The CPU smoke test built and reopened an isolated four-point collection, resumed without duplicates, and returned exactly the two cutoff-eligible IDs. The full local CPU build was in progress at this checkpoint; 1,404 of 12,762 points had been confirmed on disk. A full-corpus query remains to be verified after completion.

## Research & Review 页面 | Streamlit page

运行 python -m streamlit run scripts/RAG/research_dashboard.py。页面提供可选球员、文档类型、关键词与语义检索、五份去重文档、日期、页码及来源链接，支持从 Atlas 展开完整版本。球员过滤当前为正文姓名匹配。语义搜索需要完整且未被其他进程占用的本地索引。生成式回答已接入，真实 API 调用待验证。Streamlit AppTest 已验证加载及 Curry ankle 关键词查询。

Run python -m streamlit run scripts/RAG/research_dashboard.py. The page offers optional player and source filters, keyword or semantic retrieval, and source citations with Atlas document expansion. Player scope currently uses textual name matching. Semantic search requires the completed local index to be available. The page supports OpenAI answers; live API verification remains pending. AppTest verified rendering and a keyword search.
OpenAI integration added to Research & Review. Set OPENAI_API_KEY in the process or Windows user environment; OPENAI_MODEL is optional, default gpt-4.1-mini and editable in the sidebar. After retrieval, Generate answer with OpenAI sends the question and five cited passages to Responses API (store=False, timeout=60, no automatic retries). Rendering and SDK compatibility verified offline; live API answer remains unverified.
2026-12-01 19:33 update: 9,432/12,762 points (73.9%) confirmed; Python PID 30304 active. Streamlit now shows a read-only SQLite count in a progress fragment refreshing every 10 seconds. AppTest confirmed the progress element renders. The displayed count measures persisted points; it does not establish process liveness or query quality.
UI update: removed the vector progress fragment and its 10-second polling at user request. Streamlit AppTest verified page rendering with zero progress bars.
OpenAI live diagnosis: user environment key is readable and has no wrapping quotes or surrounding whitespace. Responses returned HTTP 401 with missing scope api.responses.write. Key/project permission update required. UI now reports this specific permission failure; successful generation still pending.
UI update: one Ask submission now performs semantic retrieval followed by OpenAI generation automatically. Sources are collapsed below the answer; the retrieval-mode selector and second generate button were removed. AppTest used real local retrieval and a mocked OpenAI response, verified one API call per submission and no extra call on rerender. Provider permission api.responses.write remains pending live re-verification.
User-selected model updated to fixed LLM_MODEL = gpt-6-luna. The sidebar model override was removed. Responses API still receives the evidence-grounded system instructions through instructions. Mocked request verified exact model and instructions; live model access remains unverified.
2026-12-01 21:49 live RAG test: semantic search returned five evidence passages; request used gpt-6-luna. OpenAI again returned HTTP 401, missing api.responses.write scope. No generated answer received. Resolve key/project permissions before repeating.

2026-12-01 22:09 America/New_York live acceptance: the same end-to-end path succeeded after the key permission change. Qdrant returned five distinct news documents, Responses API accepted the fixed `gpt-6-luna` model and the evidence-grounded `instructions`, and the model returned a non-empty answer with citation `[1]`. The answer attributed Kerr's April 17, 2016 statement and stayed within the retrieved evidence. This supersedes the 21:49 permission-blocked status.
