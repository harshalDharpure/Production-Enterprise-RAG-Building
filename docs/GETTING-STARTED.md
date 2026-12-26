# RAGScale Enterprise — deployment and engineering guide

**Production-oriented, deployable retrieval-augmented generation infrastructure.**

A project designed to demonstrate the engineering work behind a scalable enterprise knowledge assistant: secure version-aware ingestion, model-assisted semantic chunking, hybrid retrieval, trained semantic embeddings, cross-encoder reranking, distributed vector search, three-level caching, evidence verification, efficient local LLM inference, quality evaluation, and operational telemetry.

The original offline baseline is retained for reproducible benchmarking; the **production deployment is a separate execution path** and uses actual service protocols rather than simulated shards or hash embeddings.

> **Validation status:** The source, offline and production contract tests, packaging, dataset and deployment YAML checks are locally verified. Actual multi-node services, model weights, GPU execution, Kubernetes rollout, fine-tuning and capacity/SLO acceptance require the supplied live CI and deployment tests. This repository is an implementation and deployment candidate, not a certification that arbitrary production traffic is already supported.

## Architecture

```mermaid
flowchart LR
  U[Web/API clients] --> API[Stateless FastAPI replicas]
  API --> ACL[Token, tenant, group ACL, rate limit]
  ACL --> REDIS[(Redis L1 L2 L3)]
  ACL --> PLAN[Plan + risk route]
  PLAN --> EMB[Sentence Transformer embeddings]
  EMB --> Q[Qdrant service / health-checked routing]
  Q --> Q1[Peer 1 / PVC]
  Q --> Q2[Peer 2 / PVC]
  Q --> Q3[Peer 3 / PVC]
  Q --> MERGE[Dense + sparse RRF]
  MERGE --> CROSS[Cross-encoder reranker]
  CROSS --> ROUTE[Simple evidence / verified LLM route]
  ROUTE --> VLLM[vLLM local model]
  VLLM --> VERIFY[Exact quote + relevance verification]
  ROUTE --> VERIFY
  VERIFY --> ANSWER[Cited answer / partial / abstain]
  INGEST[Operator ingest job] --> STAGE[Versioned staging collection]
  STAGE --> Q
  STAGE --> ALIAS[Atomic alias activation]
  ALIAS --> API
  API --> PROM[Prometheus]
  VLLM --> PROM
  PROM --> GRAF[Grafana]
```

### Production engineering capabilities

| Priority | Implementation |
|---|---|
| P0 – real model embeddings | BGE-small-en-v1.5 via a dedicated Sentence Transformers model service; normalized dense embeddings, exact model/profile checks, batched ingestion |
| P0 – efficient LLM serving | OpenAI-compatible vLLM deployment for Qwen2.5-1.5B-Instruct, continuous batching managed by vLLM, JSON evidence selection, usage/token counters; streaming TTFT, TPOT, QPS and optional GPU memory sampler |
| P1 – distributed ANN | Qdrant 3-peer cluster, 3 logical shards, replication factor 2, configurable write consistency, HNSW, on-disk FP32 originals/payloads and INT8 scalar search with rescore, named sparse vectors with IDF and RRF |
| P1 – reranking/evaluation | MS MARCO cross-encoder relevance reranker; dense vs hybrid vs reranked ablation; 139 synthetic labeled evaluation cases including held-out services, version, table/code, tenant/group ACL and abstention |
| P2 – shared infrastructure | Redis L1 exact, L2 guarded similarity and L3 cached query embeddings; ACL/generation/model-scoped keys, TTL, request-rate limiter, Docker Compose, Kubernetes, Prometheus alerts, Grafana dashboard |
| P2 – domain adaptation | LoRA SFT of Qwen2.5-0.5B-Instruct for evidence-selection JSON using assistant-only loss and unanswerable examples; merge adapter for vLLM; optional retriever fine-tuning with hard negatives; before/after quality comparison |

## Repository map

```
ragscale/
  prod/                 Production API, service, authentication, Qdrant/Redis/model clients
  prod/model_service.py  Real Sentence Transformers + CrossEncoder private service
  prod/ingest.py         Staged immutable ingestion + replica/count verification + atomic alias
  prod/documents.py      Bounded Markdown, TXT, PDF and DOCX parsing
  static/production.html Interactive enterprise console
  api.py, engine.py      Original offline baseline and optimized lab
evaluation/
  corpus.json            154 fictional versioned/ACL-scoped documents
  train.json             340 domain-adaptation examples
  validation.json        45 examples; separate service documents
  test.json              139 labeled test cases
  runner.py              End-to-end answer/retrieval/ACL evaluation + quality gate
  retrieval_ablation.py  Dense vs hybrid vs hybrid + reranked retrieval
training/
  train_llm.py           Masked assistant-only LoRA SFT
  train_retriever.py     Embedding adaptation with hard negatives
  merge_adapter.py       Export merged weights for vLLM
scripts/
  setup_env.py           Generate independent random API/service secrets
  k8s_secrets.py         Convert private environment to Kubernetes secrets
  benchmark_vllm.py      Real streaming inference benchmark and optional nvidia-smi
  validate_repo.py       Manifest and dataset validation
deploy/
  k8s/                   Deployments, stateful sets, PVCs, Services, HPA, PDB, NetworkPolicy, Job
  monitoring/            Prometheus scrape/alert rules and Grafana dashboard
compose.production.yaml  Three-node private service stack
compose.ci.yaml          Real Qdrant/Redis integration test stack
compose.finetuned.yaml    Optional locally trained model deployment override
compose.yaml             Original offline lab
.github/workflows/      Regression, service integration, image and GPU quality gates
```

## 1. Deploy the real stack

**Requirements:** Linux with Docker Engine and Docker Compose v2.30+ (the `gpus` field), NVIDIA driver and Container Toolkit compatible with the pinned vLLM CUDA image, a GPU sized for the selected model and KV cache, model download connectivity, and disk/memory for 3 vector peers and models. On Windows use WSL2 with supported NVIDIA Docker GPU access, or use a Linux GPU server. This stack binds public-facing development ports only to loopback. Do not expose it directly on the internet.

From the repo root:

```bash
python scripts/setup_env.py
docker compose --env-file .env.production -f compose.production.yaml up -d --build
docker compose --env-file .env.production -f compose.production.yaml ps
```

The first startup downloads model weights; GPU or model-service errors must be resolved before ingestion. The generated `.env.production` and `secrets/` are ignored by Git. They contain random secrets for the engineering user, reader, and separate tenant. Never commit them.

### Publish an indexed corpus

```bash
docker compose --env-file .env.production -f compose.production.yaml --profile ops run --rm ingest \
  --corpus /corpus/corpus.json --publish
```

This builds a new physical collection from the latest document versions, batches real embeddings, waits for the expected exact point count, a healthy collection and required active replicas, then switches the alias atomically under an operator lock. API replicas never rebuild the index. Older physical generations are retained for explicit rollback. Failed staging collections are not published.

Open **http://localhost:8000** (workbench), **http://localhost:8000/docs** (OpenAPI), and **http://localhost:3000** (Grafana; generated Grafana admin password is in the environment file). API model/index/Redis readiness is `GET /ready`; plain process liveness is `GET /health`.

In the workbench enter the token from the `acme-engineer` entry of `RAG_KEYS`. Try the PTO policy, rollback/recovery objective, hotel expense, VPN reset, unknown question, and engineering-only change window. Try the same restricted question as `acme-reader` and the PTO question as `northwind-user`. The server derives tenant and groups from the token. A document group of `["*"]` means tenant-wide; a group such as `["engineering"]` requires that membership. Never accept a caller-supplied tenant or groups.

For REST from a Linux shell:

```bash
set -a; source .env.production; set +a
TOKEN="$(python -c 'import os,json; print(json.loads(os.environ["RAG_KEYS"])["acme-engineer"]["token"])')"
curl -fsS http://localhost:8000/ready
curl -fsS http://localhost:8000/query -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query":"How many PTO days can I carry over?","k":5,"use_cache":false}'
```

Repeat with `"use_cache":true` twice to observe L1; ask a closely paraphrased simple VPN question to see guarded L2 when similarity and lexical checks agree. The trace reports two distinct vector searches (dense and sparse) for normal queries, **not the physical peer count**. Genuine L2 hit rate depends on observed workload and thresholds; high-risk queries bypass L2.

## 2. Real ingestion and version management

Use a JSON corpus of records or a manifest of relative file paths. Original document versions remain in the source corpus; only the greatest positive integer version per tenant/document key is indexed. Example manifest:

```json
[
  {
    "tenant": "acme",
    "key": "employee-handbook",
    "version": 1,
    "title": "Employee handbook",
    "groups": ["*"],
    "path": "docs/handbook.pdf"
  },
  {
    "tenant": "acme",
    "key": "release-runbook",
    "version": 2,
    "title": "Release runbook",
    "groups": ["engineering"],
    "path": "docs/release.md"
  }
]
```

The file parser supports TXT, Markdown, text PDFs (page headings), and DOCX (paragraphs and Markdown tables); scanned PDFs need upstream OCR. Paths are constrained to the manifest directory. Source/expanded file/text limits, embedding token budgets, and oversized atomic chunks are enforced. For long or unusual structures, split documents upstream rather than silently truncating source text. PDF table layout is not guaranteed. This is an offline operator workflow, not a public upload endpoint.

Mount the corpus directory read-only into the ingest container (or use the Kubernetes job). Use `--corpus PATH` without `--publish` to stage only. Save the printed collection name and corpus SHA-256 in your release audit. Activate or roll back to a compatible, previously validated generation:

```bash
docker compose --env-file .env.production -f compose.production.yaml --profile ops run --rm ingest \
  --activate rs_PROFILE_GENERATION --publish
```

Use actual collection names printed by ingestion. Rollback can restore old ACLs or retired policy content; restrict it to the authorized operator and review before activation. Do not roll back after a data deletion or ACL revocation unless your security policy explicitly permits it. Source corpora should live in controlled, versioned storage and encrypted backups; Qdrant data is persisted on each node's PVC/named volume but volumes are not backups.

## 3. Evaluate retrieval and answer quality

The synthetic corpus was designed to demonstrate the architecture. Service IDs 000–079 are train, 080–089 validation, 090–119 held-out test. Core enterprise policy fixtures are evaluation-only. Reported quality is **not representative of a real enterprise** until you add independently labeled real examples.

Run the evaluator from the existing API container so the service DNS and generated credentials are available. The request rate limit in generated development secrets is 300/minute; tune for your secured load test, then restore policy limits.

```bash
docker compose --env-file .env.production -f compose.production.yaml exec -T api \
  python evaluation/runner.py --url http://127.0.0.1:8000 --concurrency 2 \
  --output /tmp/quality.json
docker compose --env-file .env.production -f compose.production.yaml cp api:/tmp/quality.json evaluation/quality.json
```

The quality gate exits nonzero for errors, ACL violations, accuracy below the provisional 80% threshold or recall@5 below 85%. Labels are literal evidence/document/version checks, not model-judge truth. It records recall@5, MRR, answer accuracy, abstention accuracy, p50/p95, QPS, cache hits and category-level performance.

Run retrieval ablation against the same generation without answer/model selection or response caches:

```bash
docker compose --env-file .env.production -f compose.production.yaml exec -T api \
  python evaluation/retrieval_ablation.py --output /tmp/retrieval-ablation.json
docker compose --env-file .env.production -f compose.production.yaml cp api:/tmp/retrieval-ablation.json evaluation/retrieval-ablation.json
```

Compare dense-only, hybrid reciprocal rank fusion, and hybrid cross-encoder top-k using recall, MRR, nDCG and retrieval p95. Run `evaluation/runner.py --cache --repeats 3 --concurrency 4` for repeated workload performance. Avoid overloading a real shared service. Add adversarial paraphrases and independently reviewed annotations before raising the release bar.

## 4. Measure vLLM inference (actual streaming, not estimated)

Enable the optional host-local port mapping only on a controlled benchmark machine:

```bash
docker compose --env-file .env.production -f compose.production.yaml -f compose.gpu-benchmark.yaml up -d vllm
set -a; source .env.production; set +a
python -m pip install '.[production]'
python scripts/benchmark_vllm.py --url http://127.0.0.1:8002/v1 \
  --requests 40 --concurrency 4 --max-tokens 128 --sample-gpu
```

The benchmark reports real client TTFT, e2e p95, token-based TPOT approximation, generation-token throughput, request throughput, error count, vLLM KV-cache metrics if exposed and optional whole-device peak VRAM using `nvidia-smi`. Run it at concurrency 1, 4 and 8 with several output lengths. The sampling host must be the GPU host for memory measurements. If the server does not return streaming token usage, token throughput is null instead of fabricated. GPU results are not checked in because they have not been measured here.

## 5. Fine-tune and deploy domain-adapted models

The repository includes executable training workflows; it does not ship pretrained weights or claim training has been run. Install training extras in a separate virtual environment on a suitable GPU host. Model license, revision, and compute cost are your responsibility.

```bash
python -m pip install '.[training]'
python training/train_retriever.py --output artifacts/embedding
python training/train_llm.py --base-model Qwen/Qwen2.5-0.5B-Instruct \
  --output artifacts/selector-lora
python training/merge_adapter.py --adapter artifacts/selector-lora \
  --output artifacts/selector-merged
```

The retriever learns from query/positive/hard-negative triples. The SFT selector learns exact evidence JSON and abstention from prompt/evidence examples, masks prompt tokens from the loss and validates on separate service documents. It is LoRA SFT, not DPO/RLHF or QLoRA. Compare the base and adapted checkpoints on the held-out evaluator, not on training loss alone.

Before deploying the adapted artifacts, run/snapshot baseline quality. Update the private environment with `EMBED_MODEL=/trained/embedding`, a distinct `EMBED_REVISION` (e.g. the immutable artifact release hash), the BGE prefix used during training, and a distinct `LLM_REVISION`. The production pipeline includes these profiles in the generation/cache identity. Restart with both Compose files and re-ingest:

```bash
docker compose --env-file .env.production -f compose.production.yaml -f compose.finetuned.yaml up -d --build
docker compose --env-file .env.production -f compose.production.yaml -f compose.finetuned.yaml --profile ops run --rm ingest --corpus /corpus/corpus.json --publish
```

Re-run the evaluator. Copy reports and compare:

```bash
python evaluation/compare_reports.py evaluation/base-quality.json evaluation/adapted-quality.json
```

Do not promote a checkpoint merely because it is fine-tuned. Require ACL and abstention invariants, held-out quality, cost/latency limits, model regression assessment and operator approval.

## 6. Kubernetes

Kubernetes definitions include a three-replica Qdrant StatefulSet with persistent volume claims and peer bootstrap, a Redis StatefulSet, separate CPU model service, GPU vLLM service, API replica deployment, CPU HPA, disruption budgets, network-policy ingress restrictions on the data plane, readiness/liveness probes, operator ingestion Job and monitoring deployments. They are not auto-deployed.

See [deployment runbook](DEPLOYMENT.md) for prerequisites, private image registration, secrets, DNS, rollout, evaluation jobs and recovery. This stack has a single Redis, a single vLLM replica and single monitoring instances by default. Configure managed/replicated Redis and independent GPU serving replicas for your availability SLO. No public Ingress is installed. Add a trusted TLS/OIDC gateway and organization-specific policies before external traffic.

## 7. Local and CI verification

```bash
python -m pip install '.[production,documents,dev]'
python -m unittest discover -s tests -v
python scripts/validate_repo.py
```

The default tests use deterministic doubles at external service boundaries. The GitHub Actions live-service job launches actual Redis and a three-peer Qdrant cluster using `compose.ci.yaml`, validates replicas, hybrid ACL filtering and shared cache operations, then removes only its test resources. The separate manual self-hosted GPU job expects an already deployed indexed stack; it runs quality/inference benchmarks and uploads their reports. GitHub Actions must run after you push.

For the original laptop baseline without Docker/GPU:

```bash
python -m pip install '.[dev]'
uvicorn ragscale.api:app --host 127.0.0.1 --port 8000
```

The old measured offline results and baseline/optimized exact-search implementation are preserved in [local lab](LOCAL-LAB.md) and [benchmarks/local.json](../benchmarks/local.json). These figures are **not** production Qdrant/vLLM performance. Refer to [validation status](VALIDATION.md) for completed vs outstanding gates.

## Engineering notes

- Qdrant uses native HNSW/quantization, on-disk vectors/payload, sparse feature hashing with IDF, and ACL filters in each query. INT8 is a retrieval index optimization, not a 4x total service-memory guarantee. Both originals and accelerators occupy resources.
- Exact verification checks citation membership, quote exactness and cross-encoder relevance. It cannot prove entailment, authority, correctness or real-world truth. The UI never presents unchecked free-form model summaries.
- Redis response keys include ACL, immutable generation, pipeline/model profile, top-k and route. Guarded L2 uses numeric/negation and feature overlap checks. A semantically similar query is not necessarily equivalent; assess false-cache hits on real data and disable L2 if required.
- A distributed vector engine, private service boundaries, backpressure and monitoring were selected for this implementation; no cloud provider or hosted services are required by default, but GPU/model download and deployment costs are external.
- Provisional thresholds and model revisions (initially `main`) are starting values. Pin reviewed immutable Hugging Face revisions, package/container digests, scan dependencies, review model licenses, and set thresholds on held-out annotations prior to regulated/production use.
- See [security policy](../SECURITY.md), [production architecture](PRODUCTION-ARCHITECTURE.md) and [recruiter demo](DEMO-V2.md).

## Documentation references

The conceptual five bottlenecks were inspired by Bhavishya Pandit's *Why RAG Architectures Fail at Scale*. The implementation, fictional dataset and measured offline results are original. Relevant official implementation references: [Qdrant distributed deployment](https://qdrant.tech/documentation/scaling/distributed_deployment/), [Qdrant query API v1.13](https://api.qdrant.tech/v-1-13-x/api-reference/search/query-points), [Qdrant alias updates](https://api.qdrant.tech/api-reference/aliases/update-aliases), [Sentence Transformers cross-encoder usage](https://www.sbert.net/docs/cross_encoder/usage/usage.html), [vLLM metrics](https://docs.vllm.ai/en/latest/design/metrics/). Version-specific deployment checks are part of the live gate.


For v3 cold vector export, remote archive storage and staged restore, see [COLD-STORAGE.md](COLD-STORAGE.md). The v3 semantic chunk profile differs from v2: create and publish a new collection before serving it.
