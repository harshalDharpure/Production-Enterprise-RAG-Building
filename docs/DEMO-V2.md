# Recruiter and interview walkthrough

The differentiator is not that this repository contains many tools; it demonstrates how a system behaves, is validated, and is operated.

## Suggested five-minute demo (after real deployment)
1. Open workbench; ask PTO policy, show latest version + exact quote. Ask a compound runbook question. Ask unsupported fact and show abstention.
2. Ask VPN twice, then a paraphrase. Observe the L1/L2/L3 trace. Explain why policy/number/negation queries should bypass semantic response reuse and why cache profiles include corpus and ACL generations.
3. Switch Acme engineer to Acme reader, ask restricted change window; switch to separate tenant and ask same PTO question. Show why ACL belongs inside the vector query, not just in prompt text.
4. Open Qdrant/Redis deployment and Grafana privately. Show real peer topology, point counts, retrieval stage timing, cache metrics and inference TTFT. If a metric has no data, run the applicable measurement rather than inventing a result.
5. Present retrieval ablation and before/after SFT quality on the held-out evaluation, with measured performance and known failure cases. Explain why quote membership doesn't prove factual entailment.

## Resume language before GPU deployment
- Implemented a deployable multi-tenant RAG system with version-aware ingestion, native Qdrant hybrid ANN, cross-encoder reranking, Redis L1/L2/L3 caches, ACL-scoped retrieval, structured quote verification and Kubernetes deployment manifests.
- Built reproducible retrieval ablation, 139-case synthetic answer/ACL evaluation, actual vLLM streaming benchmark workflows, and LoRA/retriever adaptation pipelines on document-disjoint training and validation data.
- Verified offline/contract tests and deployment artifacts; defined live service, GPU and operational acceptance gates.

After running the full stack, replace implementation-only statements with **actual, reproducible measurements you personally verified**. Do not claim the old local latency from the offline lab applies to Qdrant/vLLM. Avoid claiming real customers, GPU results or a deployed cluster until those things are true.

## Deep technical interview questions
- How does reciprocal rank fusion differ from raw cosine + BM25 weighted sums? How would you tune candidate size?
- Why does scalar quantization reduce index accelerator bytes but not total Qdrant RSS?
- Why are alias and cache-generation switches essential, and what happens to in-flight requests after ACL revocation?
- How do you measure TTFT, TPOT, tokens/sec, KV utilization and GPU VRAM independently?
- Why use LoRA SFT for a constrained evidence-selection task? How do you mask completions and avoid test leakage?
- What happens when Redis, one peer, the reranker or vLLM fails? Which outcomes are 503 versus abstention and why?
- How do you measure cache false equivalence, retrieval recall, answer correctness and citation entailment separately?
