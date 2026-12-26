# RAGScale Enterprise

**An enterprise knowledge retrieval engineering lab: benchmark the baseline, engineer the fixes, and verify the evidence.**

RAGScale demonstrates how an internal search assistant can scale beyond its proof of concept. It ingests versioned engineering runbooks, HR policies and support documentation, retrieves evidence with a tenant-scoped index, and refuses to answer when evidence is missing. The same workload can run on a naive baseline or an optimized pipeline.

This is a **production-oriented portfolio implementation**, not a distributed production cluster. It is runnable on a laptop without a GPU, external services or paid APIs, with optional OpenAI-compatible embedding and generation endpoints.

## Quick start

Python 3.11–3.12:

```bash
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install . httpx
uvicorn ragscale.api:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000/** for the workbench and **http://127.0.0.1:8000/docs** for the interactive API. The browser UI supports switching pipelines, entering a question, inspecting citations, and viewing latency, cache hits, shard fan-out and request counters.

Alternatively, if Docker is installed:

```bash
docker compose up --build
```

Compose exposes the service on localhost and includes 500 extra synthetic documents. The demo credentials are public, intended only for a localhost demo. Don't deploy them.

### Try these scenarios

| Question | What to observe |
|---|---|
| How many PTO days can I carry over? | Current Acme policy supports **0 days**, not the retired record. |
| How do I reset the corporate VPN? | A cited answer; repeat it to observe L1. |
| Please reset the corporate VPN | Same normalized features; L2 can reuse the simple answer. |
| How do I roll back the API and what is the recovery time objective? | Plan with two subqueries, cited evidence for both. |
| What is the hotel limit per night? | Table row remains intact in optimized retrieval. |
| How many moons does Jupiter have? | Abstention; no retrieved evidence supports an answer. |

Switch the token to `northwind-demo-token` and ask the PTO question: the isolated tenant policy says 5 days. The tenant is derived from the bearer token on the server, not from a user-supplied tenant parameter.

### REST API

```bash
curl -X POST http://127.0.0.1:8000/query \
  -H "Authorization: Bearer acme-demo-token" \
  -H "Content-Type: application/json" \
  -d '{"query":"How many PTO days can I carry over?","mode":"optimized","k":5}'
```

Each response includes status (`answered`, `partial`, `abstained`), exact evidence quotations, source document/version, route, latency and a per-query execution trace. `GET /metrics` returns counters scoped to the authenticated tenant. `GET /health` is a basic unauthenticated readiness endpoint.

## System architecture

```mermaid
flowchart TD
    UI[Web workbench / REST client] --> AUTH[Bearer token → tenant scope]
    AUTH --> ROUTE[Risk and complexity router]
    ROUTE --> L1{L1 exact response cache}
    L1 -->|hit| OUT[Evidence + citations + trace]
    L1 -->|miss| E[L3 cached query embedding]
    E --> L2{L2 guarded similarity cache}
    L2 -->|simple hit| OUT
    L2 -->|miss or verified route| PLAN[Plan one or more subqueries]
    PLAN --> IDX[Parallel tenant-local shard fan-out]
    IDX --> S1[INT8 shard 0]
    IDX --> S2[INT8 shard 1]
    IDX --> S3[INT8 shard 2]
    IDX --> S4[INT8 shard 3]
    S1 --> MERGE[Global top-k merge]
    S2 --> MERGE
    S3 --> MERGE
    S4 --> MERGE
    MERGE --> PAYLOAD[Hot LRU / SQLite payloads]
    PAYLOAD --> GEN[Local extractor or optional LLM]
    GEN --> VERIFY[Exact quote + source + relevance check]
    VERIFY -->|supported| STORE[Store verified response in scoped cache]
    STORE --> OUT
    VERIFY -->|unsupported| ABSTAIN[Abstain or partial response]
    ABSTAIN --> OUT
    DOCS[Versioned Markdown / JSON] --> CHUNK[Latest-version filter + structure-aware chunking]
    CHUNK --> IDX
```

Baseline: fixed 32-word windows, all document versions, FP32 single local shard, no request embedding/response caches, single-query plan, same exact quote verification so quality is measured fairly.

Optimized: dynamic chunk boundaries, structural preservation, latest document versions, 4 local shards, INT8 vectors, bounded caches, risk-based planning and optional model routing.

| Bottleneck | Engineering implementation |
|---|---|
| Tail latency | Exact and guarded similarity caches, parallel local search, global top-k merge |
| Repeated model requests | L1 response reuse, L2 guarded similarity reuse, L3 embedding memoization; simple requests use an extractive path |
| Unsupported claims and stale sources | Latest-version selection, multi-query planning, exact source quote checks, abstention |
| Fragmented context | Markdown fences, tables and lists stay atomic; topic boundaries and overlapping long prose |
| Vector memory and payload storage | Signed INT8 quantization, tenant-local logical sharding, in-memory payload LRU backed by SQLite |

Read [architecture and design decisions](ARCHITECTURE.md) for mathematical formulas, failure semantics, security boundaries and the distributed upgrade path.

## Measured benchmark

The checked-in [raw benchmark JSON](../benchmarks/local.json) was generated on a CPU with 1,009 synthetic documents, 14 labeled first-use queries, 204 repeated requests per pipeline, and concurrency 4. It uses the same corpus and workload for both pipelines. No external model was called.

| Metric | Baseline | Optimized |
|---|---:|---:|
| Raw vector bytes per chunk | 1,536 B | 384 B |
| Total raw vector matrix | 1,552,896 B | 390,144 B |
| First-use retrieval hit@5 | 100% | 100% |
| First-use answer accuracy | 100% | 100% |
| First-use p95 | 4.256 ms | 6.117 ms |
| Repeated workload p95 | 15.589 ms | 5.554 ms |
| Repeated workload throughput | 428.99 queries/s | 4144.06 queries/s |
| Repeated workload response cache hits | 0.0% | 93.1% |
| Retired Acme PTO chunks indexed | 1 | 0 |
| Full demo code fence preserved | No | Yes |
| Full expense table preserved | No | Yes |

The raw vector memory per chunk is **4× smaller**, and the repeated workload p95 is **2.81× lower in this run**. First-use p95 is higher in the optimized pipeline: local fan-out, conversion and coordination have overhead. Retrieval and answer accuracy tie on the tiny labeled evaluation; this run does not establish a general accuracy gain. The cache-friendly synthetic workload deliberately contains repetitions, so the observed hit rate and throughput are not production forecasts. Raw vector bytes exclude payloads, lexical sets, caches, Python objects and process overhead.

Reproduce the results:

```bash
# set OPENBLAS_NUM_THREADS=1 to reduce BLAS thread variability
OPENBLAS_NUM_THREADS=1 python -m ragscale.benchmark --docs 1000 --repeats 12 --concurrency 4 --output benchmarks/reproduced.json
python -m unittest discover -s tests -v
```

On Windows PowerShell set `$env:OPENBLAS_NUM_THREADS="1"` before running the benchmark. Increase `--docs` to 10000 and compare both first-use and repeated-workload results. Exact search is O(Nd); growing memory is expected. Avoid running an enormous corpus without resource limits.

The benchmark records literal answer evidence and document/version matches for each labeled case. Sample results establish a reproducible proof of concept, not a production SLA or claim of savings. Since the offline mode does not call an LLM, it measures no model-token cost or GPU performance.

## Ingest your own documents

The bundled corpus is fictional. To use your own Markdown/TXT knowledge base, create a manifest beside the source files:

```json
[
  {
    "tenant": "acme",
    "key": "deploy",
    "version": 1,
    "title": "API deployment runbook",
    "path": "runbooks/deploy.md"
  }
]
```

```bash
python -m ragscale.ingest --manifest knowledge/manifest.json --output knowledge/corpus.json
export RAGSCALE_CORPUS="$PWD/knowledge/corpus.json"
uvicorn ragscale.api:app --host 127.0.0.1 --port 8000
```

The importer validates metadata and refuses paths outside the manifest directory. Increment a document version to supersede it in the optimized pipeline. Restart the app to rebuild immutable indexes and invalidate in-memory caches. For synthetic noise in the web demo, set `RAGSCALE_EXTRA_DOCS=1000` before startup.

## Optional real embedding and LLM integration

Default mode is deterministic signed feature hashing with lexical overlap. It is not a trained semantic model. For stronger semantic retrieval, configure an OpenAI-compatible embedding service:

```bash
export RAGSCALE_EMBED_URL=http://127.0.0.1:8001/v1
export RAGSCALE_EMBED_MODEL=your-served-embedding-model
export RAGSCALE_EMBED_DIM=384  # must match the selected model's actual dimensionality
# export RAGSCALE_EMBED_TOKEN=...
```

To use a local OpenAI-compatible chat endpoint (for example, a separately deployed vLLM model):

```bash
export RAGSCALE_LLM_URL=http://127.0.0.1:8002/v1
export RAGSCALE_LLM_MODEL=your-served-chat-model
# export RAGSCALE_LLM_TOKEN=...
uvicorn ragscale.api:app --host 127.0.0.1 --port 8000
```

The verified optimized route and baseline route request structured evidence from the model. The optimized simple route uses the local extractor. Every returned quotation is checked against retrieved source text and a lexical relevance gate; on endpoint errors the pipeline falls back to the local extractor. The client integration is covered by mocked tests; no live model server is required or was measured in the bundled run. Use trusted endpoints only: retrieved documents are included in the model request.

See [.env.example](../.env.example) for configuration. The application reads environment variables; it does not automatically load that file.

## Repo guide

```text
ragscale/
  api.py             FastAPI API, bearer-token scope and lifecycle
  chunking.py        Markdown-aware chunking and version selection
  embedding.py       Offline encoder and optional embedding endpoint
  index.py           Local sharding, INT8 search, SQLite payload tier
  engine.py          Cache, route, plan, retrieve, verify, abstain
  ingest.py          Versioned manifest importer
  benchmark.py       Comparative evaluation and load generation
  static/index.html  Interactive retrieval workbench
  data/              Fictional enterprise corpus
tests/               Offline API, retrieval and adversarial evidence tests
benchmarks/          Raw benchmark and captured unit test results
docs/                Architecture decisions and recruiter demo guide
.github/workflows/   Python CI workflow
```

## Boundaries and production roadmap

This implementation has local threaded shard fan-out, not multi-node HA, replicas, HNSW or a distributed service. INT8 reduces the raw vector matrix footprint but every query still scans selected tenant shards. SQLite stores document payloads; there is no object-store cold tier or measured SSD performance. Authentication is a tenant token demo, not enterprise identity, document-level ACLs or SSO.

For a production rollout: replace local indexes with a replicated ANN vector service; add streaming ingestion and per-document access filters; introduce a shared cache with corpus-generation invalidation; add tracing/monitoring and request budgets; use stronger semantic embeddings and calibrated retrieval/reranking; evaluate whether exact quotations actually entail answers; tune under realistic load and add model-inference telemetry.

See [demo and interview guide](DEMO.md).

## Inspiration

The five engineering bottlenecks were inspired by Bhavishya Pandit's *Why RAG Architectures Fail at Scale*. All implementation code, fictional corpus, evaluation cases, UI and measurements in this project are original to this repository. Illustrative statistics from the PDF are not reused as benchmark results.
