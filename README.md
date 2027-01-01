# RAGScale Enterprise

A runnable retrieval-augmented generation lab and a deployable reference stack. Compare a baseline with an optimized pipeline, inspect the evidence behind each answer, and measure what caching and quantization change.

[![RAGScale quality gates](https://github.com/harshalDharpure/Production-Enterprise-RAG-Building/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/harshalDharpure/Production-Enterprise-RAG-Building/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![MIT license](https://img.shields.io/badge/license-MIT-15803D)](LICENSE)

[Quickstart](#quickstart) · [Architecture](#architecture) · [Benchmarks](#benchmarks) · [Deployment](#deployment) · [Contributing](CONTRIBUTING.md)

![Recording of the local RAGScale console. It shows a cited PTO policy answer, a repeat request served from the exact cache, and an unsupported question that the system declines to answer.](docs/assets/local-console.gif)

## Quickstart

Use Python 3.11 or newer. The local lab runs with a fictional corpus and works without a GPU, cloud account, model download, or API key.

```bash
git clone https://github.com/harshalDharpure/Production-Enterprise-RAG-Building.git
cd Production-Enterprise-RAG-Building
python -m venv .venv
```

Activate the environment with `source .venv/bin/activate` on macOS or Linux, or `.venv\Scripts\Activate.ps1` in PowerShell. Then start the API.

```bash
python -m pip install .
python -m uvicorn ragscale.api:app --host 127.0.0.1 --port 8000
```

Open [the local console](http://127.0.0.1:8000) and connect with the lab token `acme-demo-token`. The interactive API is at [localhost:8000/docs](http://127.0.0.1:8000/docs). Keep demo credentials and the lab on loopback.

| Try this | Observe |
| --- | --- |
| Run **Current policy** | Acme permits **0 carryover days**, with a citation from the current policy. |
| Run the same question again | The **Response cache** indicator shows **L1**. Toggle **Bypass caches** to run the pipeline again. |
| Select **Unknown question** | The system abstains when it cannot retrieve supporting evidence. |
| Reconnect with `northwind-demo-token` and run **Current policy** | Northwind returns its own policy of **5 carryover days**. |

Compare **Baseline** and **Optimized** using the pipeline selector. [More scenarios and REST examples](docs/LOCAL-LAB.md#try-these-scenarios)

## Architecture

The baseline and optimized pipelines share a console for inspecting citations, ranked candidates, cache results, and execution traces. The local profile uses a CPU index and deterministic fixtures. The deployment profile adds Redis, Qdrant, model services, and shared telemetry.

```mermaid
flowchart LR
    C["Console or API client"] --> A["Authenticate and pin index generation"]
    A --> K{"Scoped cache hit?"}
    K -->|Yes| O["Answer with citations"]
    K -->|No| R["Plan query and run ACL-filtered hybrid retrieval"]
    R --> X["Fuse candidates and rerank"]
    X --> S["Extract or select quotes with vLLM"]
    S --> V{"Evidence checks"}
    V -->|Supported| O
    V -->|Insufficient| P["Partial answer or abstention"]
```

Ingestion preserves the structure of tables, lists, and code while using topic boundaries to split prose. The ingestion job builds a new index generation, validates it, and switches the active alias after publication. Redis response keys include the authorization scope and index generation. [Production architecture](docs/PRODUCTION-ARCHITECTURE.md) · [Local architecture](docs/ARCHITECTURE.md) · [Archive and restore](docs/COLD-STORAGE.md)

## Benchmarks

The checked-in CPU run used **1,009 fictional documents**, 204 repeated requests per pipeline, and concurrency four.

| Metric | Baseline | Optimized |
| --- | ---: | ---: |
| Repeated-query p95 | 15.589 ms | 5.554 ms |
| First-use p95 | 4.256 ms | 6.117 ms |
| Raw vector bytes per chunk | 1,536 B | 384 B |
| Repeated-workload response cache hits | 0% | 93.1% |

The optimized pipeline reduced repeated-query latency and used fewer raw vector bytes per chunk. First-use p95 increased in the same run. These measurements describe the local CPU lab. [Raw results](benchmarks/local.json) · [Methodology](docs/LOCAL-LAB.md#measured-benchmark)

```bash
python -m ragscale.benchmark --docs 1000 --output local-benchmark.json
```

## Deployment

| Component | Deployment profile |
| --- | --- |
| Retrieval | Qdrant dense and sparse search, access filters, rank fusion, cross-encoder reranking |
| Model services | Sentence Transformers embeddings and an OpenAI-compatible vLLM endpoint |
| Caching | Redis exact and guarded semantic response reuse, plus query embedding reuse |
| Ingestion and recovery | Versioned PDF, DOCX, Markdown, and TXT ingestion, staged publication, checksummed cold archives |
| Operations | Compose and Kubernetes manifests, Prometheus, Grafana, and a live evaluation harness |

Start with the deployment guide for generated secrets, private service networking, corpus publication, and readiness. GitHub CI covers the local lab and Redis/Qdrant integration. GPU inference, full cluster recovery, and load and security acceptance require testing on the target infrastructure. [Getting started](docs/GETTING-STARTED.md) · [Deployment runbook](docs/DEPLOYMENT.md) · [Validation matrix](docs/VALIDATION.md)

## Contributing

Reproducible retrieval failures, benchmark results, and documentation fixes are welcome. Include the profile, corpus size, expected behavior, and a synthetic reproduction. Use private reporting for possible vulnerabilities. [Contribution guide](CONTRIBUTING.md) · [Discussions](https://github.com/harshalDharpure/Production-Enterprise-RAG-Building/discussions) · [Security policy](SECURITY.md)

If you use the lab, [star it](https://github.com/harshalDharpure/Production-Enterprise-RAG-Building), [fork it](https://github.com/harshalDharpure/Production-Enterprise-RAG-Building/fork), or [follow Harshal Dharpure](https://github.com/harshalDharpure) for more projects.

RAGScale Enterprise is [MIT licensed](LICENSE). The design was inspired by Bhavishya Pandit’s *Why RAG Architectures Fail at Scale*. [Design traceability and attribution](docs/PDF-TRACEABILITY.md)
