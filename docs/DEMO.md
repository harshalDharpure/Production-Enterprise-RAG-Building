# Recruiter demo and interview walkthrough

## 90-second project pitch

I built a local-first enterprise RAG engineering lab to investigate why a retrieval proof of concept can fail when it is scaled. Rather than demo another PDF chatbot, I implemented a controlled baseline and an optimized pipeline with tenant-scoped caching, signed INT8 vector storage, parallel shard search, structure-preserving indexing, version-aware retrieval, multi-query planning, and verifiable source quotations. The workbench shows each stage and lets you compare the pipeline modes. The benchmark separates first-use search and a repeated workload, making the performance tradeoffs visible and reproducible.

## Five-minute live demonstration

1. Run the server and open the workbench. Ask the PTO question on the optimized pipeline. Explain why latest-version metadata eliminates known retired documents instead of trusting the model to choose the latest one.
2. Run the same query again. Show L1 and zero shard searches. Ask the VPN question then a paraphrase; show the guarded L2 path.
3. Ask the compound rollback/recovery question. Show two subqueries, exact quotations, and citations.
4. Ask a question outside the corpus. The assistant abstains rather than making up an answer.
5. Switch to the Northwind demo token to show separate policy evidence and tenant-scoped caches.
6. Open benchmark JSON. Explain the raw INT8 memory ratio, repeated p95, cache rates, first-use coordination overhead, and the fact that both systems get the small accuracy set correct.

## Resume bullet suggestions

Adapt these to accurately describe the work you personally understand, reproduce and extend:

- Built a FastAPI enterprise knowledge retrieval lab with tenant-scoped logical sharding, version-aware ingestion, adaptive Markdown chunking, exact/similarity/embedding caches and verified evidence citations.
- Implemented INT8 scalar vector storage that reduced raw vector bytes from 1,536 to 384 per chunk; benchmarked baseline and optimized pipelines on 1,009 synthetic documents and reported warm vs first-use p95, throughput and retrieval quality.
- Added automated regression tests for stale policy exclusion, cross-tenant isolation, cache behavior, table/code preservation, response grounding and abstention; integrated an optional OpenAI-compatible model endpoint.

## LinkedIn draft

I built RAGScale Enterprise to explore five problems that go beyond building a simple RAG chatbot: tail latency, repeated model requests, stale or unsupported answers, broken document structure, and vector-index growth.

The project includes a baseline and optimized pipeline, local INT8 vector sharding, three-level caching, version-aware document ingestion, plan–retrieve–verify logic and an interactive FastAPI workbench.

I ran a reproducible synthetic benchmark and reported both the wins and the tradeoffs: 4× smaller raw vector storage per chunk, faster repeated-query performance in the measured workload, but additional first-use coordination overhead. The code and test suite make the results inspectable.

Next: replicated ANN infrastructure, stronger embeddings and model serving benchmarks.

## Interview questions to prepare

**Why not just deploy a vector database?** A managed ANN service handles index storage and search; the architecture still needs cache invalidation, retrieval quality, authorization, version semantics and evaluation. Local shards let me expose those internals before replacing them with a service.

**Why is cold p95 not necessarily better with sharding?** Parallelism has coordination and decoding overhead, and a small exact search can be cheaper on one node. With larger partitions and real ANN indexes, measure the crossover point instead of assuming improvement.

**Why can semantic caches be dangerous?** Similarity is not equivalence, particularly for numbers, negation, security and policy. Guard similarity with scope, version, feature overlap, number/negation signatures, TTL, and bypass on high-risk queries. Measure false-hit rate on adversarial paraphrases.

**Is exact quotation verification enough?** No. A matching quote proves provenance, not that it answers the question or is true. The implementation includes basic lexical relevance, but a stronger answer needs entailment, source authority, temporal validity and evaluation.

**How would you deploy with vLLM?** Keep model serving behind an OpenAI-compatible interface, configure the served model and endpoint, route simple requests away from the LLM, then measure TTFT, output token throughput, concurrency, GPU memory/KV cache, queueing and timeouts separately from retrieval. No GPU benchmark is claimed here.

**What would you do next?** Implement a persistent ANN service and shared cache, add evaluation datasets with labels for each query and unanswerable cases, then load-test both retrieval and real model serving with failure injection.

## Publishing checklist

- Unzip the repository, run local tests and reproduce the benchmark.
- Configure your own GitHub repository, choose a license and update your profile with the link.
- Capture an actual workbench screenshot and add it to the README after running locally.
- Add one enhancement you personally implement (e.g., a real embedding model, ANN service, reranker or vLLM benchmarking adapter).
- Be ready to explain each measured number, its caveats, and what you would change in production.
