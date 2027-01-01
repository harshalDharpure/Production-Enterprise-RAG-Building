# GitHub launch kit

Repository: [RAGScale Enterprise on GitHub](https://github.com/harshalDharpure/Production-Enterprise-RAG-Building)

Suggested GitHub description:
> Enterprise RAG engineering lab and deployable stack — ACL-aware hybrid Qdrant, Redis L1/L2/L3, verified evidence, vLLM, semantic chunking, cold archives, Kubernetes and reproducible evaluation.

Topics: `rag`, `retrieval-augmented-generation`, `llm`, `qdrant`, `redis`, `vllm`, `kubernetes`, `fastapi`, `llmops`, `semantic-search`, `observability`.

## Demo sequence (record from the actual application)
1. Launch local lab and connect with the local demo credential.
2. Ask the current PTO policy; expand the verified response and source version. Explain immutable corpus generation.
3. Repeat and show measured L1 cache latency. Toggle bypass and compare.
4. Ask a compound runbook question and inspect query tasks and retrieved candidates.
5. Ask an unknown question; demonstrate abstention. Switch tenants and note differing policy/source.
6. Show the raw offline benchmark/table and explain the cold-latency tradeoff.
7. After deploying privately, record actual Qdrant topology, live Prometheus/Grafana and real vLLM measurements. Never label simulated lab results as production.

Capture real screenshots after launch. Do not fabricate a demo, users, GitHub stars, customer logos, production SLA, paid sales or 50M-vector benchmark. Public GitHub traction is never assured.

## Suggested announcement

I built **RAGScale Enterprise** to explore what happens after a basic RAG demo stops being enough.

Instead of another PDF-chat wrapper, the project tackles five engineering bottlenecks: tail latency, repeated generation cost, outdated evidence, broken document structure and vector storage pressure.

It includes a reproducible baseline/optimized lab, separate production-oriented stack with Qdrant, Redis, BGE/CrossEncoder and vLLM, semantic chunking, versioned ingestion, cold export/restore, Kubernetes deployment manifests, evaluation and training workflows.

The checked-in local benchmark illustrates both gains and trade-offs. Real cluster/GPU verification is the next execution gate, and results are labeled honestly.

If you're working on RAG systems, I'd love feedback on the retrieval and verification architecture, especially the approach to ACL-scoped caching and index generation.

Repository: https://github.com/harshalDharpure/Production-Enterprise-RAG-Building

## Release steps

Review the full repository and local test results. Create a public repository only if you are comfortable sharing original source under the included license. Do not add environment files, model weights, archive artifacts, credentials, proprietary corpus or the supplied PDF. Push Git history, inspect README and Actions, configure topics and a release, add screenshots after a verified run. Reach out to relevant engineering peers with the real design trade-offs and answer questions; never buy stars or spam.
