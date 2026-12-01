# 本地语义检索：建库与查询 | Local vector index and retrieval

2026-12-01 · Research & Review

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
python scripts/research_vector_index.py build --batch-size 12
python scripts/research_vector_index.py query "What did Kerr say about Curry's ankle before Game 2 against Houston?" --as-of 2016-04-17T17:00:00Z --type news --top 5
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
