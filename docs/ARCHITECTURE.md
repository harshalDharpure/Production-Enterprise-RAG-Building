# Architecture and design decisions

## Context and non-goals

The product scenario is a multi-tenant enterprise assistant for technical runbooks, HR policies and internal support. The lab is designed to show which engineering decisions improve measurable characteristics, not to claim production deployment. All default documents are fictional.

## Request flow and invariants

1. Validate the request, derive tenant from a unique bearer token.
2. Route policy/security/HR/access questions or explicit compound queries to verified planning. Simple questions take a cheaper local path. The route is heuristic.
3. L1 looks up a normalized exact query within (tenant, corpus generation, top-k, route); no cross-tenant response reuse. L2 searches nonexpired simple-route entries using normalized-vector cosine, token-feature Jaccard, number and negation guards. L2 is deliberately conservative, but false matches remain possible. It is not enabled for verified routes. L3 caches query and document embeddings.
4. Search tenant-specific shard matrices, score and merge at the coordinator, retrieve the top-k payloads via the hot LRU or SQLite. In the optimized pipeline only the greatest numeric document version within a tenant/document key is current.
5. For each subquestion, select direct evidence (local extractor or optional LLM). The verifier requires a known retrieved chunk ID, a verbatim quote of at least four words, and minimum query-feature overlap. It never renders an unverified model-generated claim.
6. Return answer, partial or abstain; cache fully answered responses only. All answers are explicit quotations rather than free-form summaries. The exact check verifies provenance, **not entailment or truth**.

## Retrieval mathematics

Default embedding maps unigram and bigram features into d=384 signed hashing buckets. Let h(f) be the deterministic bucket and sign(f) its sign:

    x_j = sum(sign(f) for features f where h(f)=j)
    v = x / ||x||_2    (or zero if no features)

For normalized float32 vectors, cosine similarity equals their dot product. The optimized index applies fixed-scale scalar quantization:

    q_i = round(127 * v_i), stored as signed int8
    v_hat_i = float(q_i) / 127

Then the score for query vector u and chunk c is:

    score = 0.65 * (u · v_hat) + 0.35 * set_coverage(query, chunk)

The baseline replaces v_hat with the original FP32 vector. Decoding is performed in bounded 256-vector batches. INT8 storage requires d bytes per vector instead of 4d bytes (384 vs 1536 bytes here). Additional index structures and the embedding memoizer require separate memory; the 4× ratio is not total RSS. A fixed global scale is simple and may degrade ranking versus calibrated per-vector/per-dimension quantization.

Exact search requires O(Nd), with local shard scoring and sorting. For S logical shards each returns its local top k, and the coordinator sorts at most S*k hits. With comparable local scores, the global top k is contained in the union of each local top k. Deterministic tie-breaking uses chunk IDs. Tenant partitioning is physical in local indexes, not a post-retrieval filter.

## Cost routing and caching

No actual token-price claims are made. For a future real-model experiment, record input and output token counts and model-level request counts. For a fixed per-call price p with uncached requests N and observed avoided calls A, the theoretical savings would be A*p, excluding cache, embedding, retrieval and infrastructure costs. Do not equate every response-cache hit with an avoided LLM call because the simple route never calls a model.

L1/L2 use TTL and bounded LRU storage. Cache writes occur only after verification; corpus generation is a SHA-256 of chunks. Restarting reloads the corpus and discards stale cache entries. Concurrent duplicate misses are possible; production should coalesce requests and use shared-cache invalidation. L3 stores vectors in process, including vectors derived from tenant-sensitive content; evaluate privacy/timing risks and use separate tenant namespaces if strict isolation is needed.

## Chunking

The baseline slices 32 whitespace-delimited tokens (words, not model tokens) without overlap. Optimized chunking segments Markdown sections and keeps fenced code, contiguous tables and list groups atomic. It uses lexical topic overlap to detect boundaries and a soft 100-word target. Long prose receives 15% overlap. Extremely large atomic blocks may exceed the target; production requires model-token-aware hard-budget chunking with explicit exceptions.

Version semantics use greatest positive integer version, not publication timestamps or document validity intervals. It is a simplified current-version rule.

## Failure analysis

| Failure | Local behavior | Production requirement |
|---|---|---|
| Cache stale | Cache scope uses corpus fingerprint; restart rebuilds | Atomic generation rollout and distributed invalidation |
| No relevant evidence | Abstention or partial response | Calibrated thresholds, human help channel |
| False/fabricated model quote | Reject nonmatching quotes/chunk IDs | Entailment checks, citation span coverage and adjudicated datasets |
| Model timeout/invalid response | Local extraction fallback; counter increments | Deadlines, circuit breaking, queues, retry budget |
| Shard error | Request fails rather than claiming full evidence | Replicas, bounded fan-out and explicit degraded result policy |
| Tenant mixing | Bearer token lookup + tenant partition + cache scope | OIDC, document-level ACLs, encryption and audited policy enforcement |
| DB restart | Rebuild SQLite and indexes from corpus | Durable versioned indexes, backups, streaming ingestion |
| Duplicate misses | Possible under concurrency | Single flight, bounded worker pool and backpressure |

This is a single-process demo. Start only one app instance per data directory: startup replaces local payload tables. SQLite payloads and cached vectors are not encrypted. Demo keys are known publicly. No TLS, SSO, per-user ACL, rate limiting, PII scrubbing or distributed tenant isolation is implemented. Do not expose the default service to the internet.

## Next production milestones

1. Measure retrieval with harder, independently labeled datasets: recall@k, MRR, nDCG, answer correctness, stale answer rate, citation support and abstention accuracy. Sweep cache/relevance thresholds and examine failures.
2. Move search to a multi-node replicated ANN engine with partition/replica sizing, health checks, rolling generation updates, and SSD/object storage tiers. Measure recall loss from INT8 at fixed recall and latency goals.
3. Add document-level authorization and tenant-scoped shared cache, exact invalidation, async ingestion queue, audit log and data lifecycle controls.
4. Deploy a real local chat model with bounded concurrency. Measure TTFT, time per output token, GPU memory, throughput, KV cache behavior, and real end-to-end latency under mixed lengths. The model endpoint is intentionally separate from this lab.
5. Track SLOs under sustained traffic, cold and warm workloads, fault injection and load shedding. Add Prometheus/OpenTelemetry exporters rather than inferring SLA from one offline benchmark.

## Reproducibility

Benchmark uses generated neutral service documentation plus a small set of manually labeled policies and runbooks. Both pipelines use the same feature encoder and answer verifier. The repeated trace contains deliberate exact repetitions and a few similar questions. Cold cases are first query per case; the OS and document embedding cache are not necessarily cold. Throughput is in-process, includes thread coordination, and excludes HTTP/network/LLM overhead. See the JSON for per-case evidence.
