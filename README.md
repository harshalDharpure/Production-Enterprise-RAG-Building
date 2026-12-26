<<<<<<< HEAD
# RAGScale Enterprise

**Reliable enterprise knowledge operations, from prototype to deployment.**

A production-oriented RAG system that tackles latency, cost, unsupported answers, broken context, and vector-index saturation as **engineering problems**, not prompt tricks.

`Python 3.11+` · `FastAPI` · `Qdrant` · `Redis` · `vLLM` · `Kubernetes` · `Prometheus`

**[Run the local console](#quick-start)** · **[Production deployment](docs/GETTING-STARTED.md)** · **[Architecture](docs/PRODUCTION-ARCHITECTURE.md)** · **[PDF design traceability](docs/PDF-TRACEABILITY.md)** · **[Validation](docs/VALIDATION.md)**

## Why this exists

Many RAG demos succeed on a small corpus but fail when repeated requests, evolving documents, cross-tenant authorization and storage pressure enter the picture. RAGScale gives operators an inspectable, versioned retrieval pipeline and a way to measure the tradeoffs before deployment.

- **Fast repeat queries:** exact and guarded semantic caches plus reusable embeddings.
- **Evidence first:** risk-based routing, subquestion planning, retrieval, reranking, citation checks, partial answers and abstention.
- **Current knowledge:** validated PDF, DOCX, Markdown and TXT ingestion; greatest version per document; immutable generation activation.
- **Intelligent preprocessing:** model-embedding topic boundaries, structural blocks and bounded prose overlap.
- **Scale-out storage:** replicated Qdrant HNSW, dense/sparse retrieval, native INT8 index, on-disk originals, portable checksummed cold vector archives.
- **Operational visibility:** real per-query traces, usage counters, Prometheus latency/error metrics, Grafana and a compact enterprise console.

> **Release scope.** This repository contains runnable local evaluation code and a separate production deployment candidate. Offline/contract tests are executed; actual distributed services, real-model/GPU measurements, cluster recovery and deployment acceptance must run on your infrastructure. Do not represent the local figures as a 50-million-vector benchmark or production SLA.

## Quick start

Try the **local lab** first; no external LLM, GPU or cloud API is required.

```bash
python -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\Activate.ps1
python -m pip install '.[dev]'
uvicorn ragscale.api:app --host 127.0.0.1 --port 8000
```

Open <http://localhost:8000>. The local profile clearly identifies itself and uses a synthetic knowledge base. Connect with `acme-demo-token`. Try the current PTO policy twice; observe the cited v2 policy and exact-cache hit. Switch to baseline mode, bypass caches, inspect candidate scores, or ask an unsupported question. Use `northwind-demo-token` for the different tenant. The demo is not a public production authentication mechanism.

Production uses the **same console** with a real workspace token and actual Qdrant, Redis, BGE embeddings, CrossEncoder reranking and vLLM requests. It displays dependency readiness, generation IDs, measured stage latencies and usage from your deployment rather than invented data.

## Architecture

```mermaid
flowchart TD
  C[Enterprise console / REST API] --> A[Auth tenant + group scope]
  A --> R{Redis L1 exact / L2 semantic}
  R -->|hit| O[Verified response]
  R -->|miss| P[Risk route and query plan]
  P --> E[Redis L3 and BGE embeddings]
  E --> Q[Qdrant dense + sparse three peers]
  Q --> X[Reciprocal rank fusion + cross-encoder]
  X --> S{Simple / verified}
  S -->|simple| L[Extract evidence]
  S -->|complex| V[vLLM structured quote selection]
  L --> G[Source membership + relevance]
  V --> G
  G --> O
  I[Versioned source corpus] --> B[Model-assisted semantic chunking]
  B --> T[Staged generation]
  T --> Q
  T --> H[Atomic alias activation]
  Q --> Z[Operator cold vector archive]
  Z -->|verified restore| T
  A --> M[Prometheus / Grafana]
  V --> M
```

## Reproducible numbers (local lab)

The original checked-in benchmark compares exact-search baseline and optimized pipeline on **1,009 fictional documents**, 204 repeated requests per mode, concurrency four. See the [raw measurements](benchmarks/local.json) and [methodology](docs/LOCAL-LAB.md).

| Metric | Baseline | Optimized |
|---|---:|---:|
| Repeated-query p95 | 15.589 ms | 5.554 ms |
| Raw vector bytes / chunk | 1,536 | 384 |
| Response-cache hit rate | 0% | 93.1% |
| First-use p95 | 4.256 ms | 6.117 ms |

Coordination increased first-use latency in this particular run. Neither the PDF's illustrative figures nor these offline numbers are claims about the distributed deployment. The real-stack evaluation and GPU benchmark scripts generate new measurements after deployment.

## A deployment candidate, not just the demo

| Component | Deployment path |
|---|---|
| Real embedding and relevance models | Private Sentence Transformers model service |
| Vector search | Three Qdrant peers, 3 shards, RF 2, HNSW, INT8, on-disk storage |
| Model serving | OpenAI-compatible vLLM, actual streaming TTFT/TPOT benchmark |
| Shared cache | Redis L1/L2/L3, authorization/generation-scoped entries, rate limiting |
| Data lifecycle | Staged index validation, atomic publication, cold archive / checksum restore |
| Infrastructure | Compose, Kubernetes, PVCs, readiness probes, HPA, disruption budgets |
| Quality | Retrieval ablation, 139 labeled fictional test cases, document-disjoint training |
| Adaptation | Optional LoRA SFT and contrastive embedding adaptation |
| Monitoring | Per-query trace, Prometheus, Grafana, failure alerts |

Deploy on an appropriate Linux GPU server:

```bash
python scripts/setup_env.py
docker compose --env-file .env.production -f compose.production.yaml up -d --build
docker compose --env-file .env.production -f compose.production.yaml --profile ops run --rm ingest --corpus /corpus/corpus.json --publish
```

Read [the complete deployment guide](docs/GETTING-STARTED.md) before running. Keep services private and generated keys out of Git. Run the live-service/GPU acceptance suite before real traffic.

## Explore the project

| Purpose | Location |
|---|---|
| Product interface | `ragscale/static/production.html`, `console.css`, `console.js` |
| Production pipeline | `ragscale/prod/service.py`, `clients.py`, `cache.py` |
| Ingestion and cold tier | `ragscale/prod/ingest.py`, `semantic_chunking.py`, `archive.py` |
| Evaluation | `evaluation/runner.py`, `retrieval_ablation.py` |
| Training | `training/train_llm.py`, `train_retriever.py` |
| Release and operations | `deploy/`, `.github/workflows/`, `docs/` |

```bash
python -m pip install '.[production,documents,dev]'
python -m unittest discover -s tests -v
python scripts/validate_repo.py
```

[Security policy](SECURITY.md) · [Operator runbook](docs/DEPLOYMENT.md) · [Cold archive runbook](docs/COLD-STORAGE.md) · [Commercial readiness](docs/COMMERCIAL-READINESS.md) · [Contributing](CONTRIBUTING.md)

## Roadmap

- [x] Version-aware source evidence and authorization-aware retrieval
- [x] Real distributed service deployment definitions and model integrations
- [x] Semantic preprocessing, archive/recovery workflow and local console
- [x] Reproducible regression and quality gates
- [ ] Run full service integration, GPU measurements and failure recovery on target infrastructure
- [ ] Independent security review, OIDC and TLS gateway integration
- [ ] Multi-region HA, customer corpus evaluation and operational SLA acceptance

## Credit and license

Inspired by Bhavishya Pandit's *Why RAG Architectures Fail at Scale*. The architecture and implementation are original; the PDF and its design artwork are not redistributed. [All-page traceability](docs/PDF-TRACEABILITY.md) identifies which engineering principles were implemented, what remains to measure, and which pages were editorial.

MIT licensed code. Model and third-party dependencies have their own licenses; review those before commercial deployment.
=======
# Production-Enterprise-RAG-Building
Production Enterprise RAG Building
>>>>>>> c23cca961d4ad727e4896fbfd6511e880ffaf4a0
