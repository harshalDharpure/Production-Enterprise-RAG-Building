# Deployment and operations runbook

## Production acceptance

A deployable stack is not automatically production-certified. Run the live-service, GPU, evaluation, security and load gates before customer traffic. Start in a dedicated private staging environment. Do not use real sensitive documents until tenant/group policies, data lifecycle, model egress and access controls have been reviewed.

## Docker Compose

Read README steps 1–5. On startup, inspect `docker compose ... logs qdrant-1 qdrant-2 qdrant-3 models vllm`; peer membership and service model availability must converge. HAProxy provides health-checked Qdrant HTTP routing, but Compose itself is a single-host deployment and not a high-availability platform. Each peer stores independent persistent data. Two replicas and write consistency two favor confirmed writes; availability under failure depends on actual replica placement and read consistency. Do not claim sustained availability until fault tests pass.

The default Qdrant runtime key is read-only; ingestion overrides it with the operator administrative key. Redis is configured with a password, bounded memory, AOF, no eviction and shared fixed-window rate limits. Cache write failures fall through to retrieval while limiter failure returns 503 to avoid uncontrolled traffic. A full Redis can reject new rate keys; monitor capacity and provision accordingly. Model service, Qdrant and Redis ports are only on the private Compose network. GPU model serving is on one GPU by default. Grafana/workbench bind to loopback.

## Kubernetes deployment

Prerequisites: cluster with dynamic persistent volumes, schedulable NVIDIA device plugin/GPU resources, Metrics Server (HPA), a network-policy-capable CNI, access to trusted container registry and Hugging Face model downloads, and sufficient CPU/RAM/disk. Use private namespace and account with minimal operator permissions. Resource values are starting estimates and need load-based sizing.

Build and publish two images to your own registry (replace names with real authorized registry destinations):

```bash
docker build -f Dockerfile.production -t YOUR_REGISTRY/ragscale-api:2.0.0 .
docker build -f Dockerfile.models -t YOUR_REGISTRY/ragscale-models:2.0.0 .
docker push YOUR_REGISTRY/ragscale-api:2.0.0
docker push YOUR_REGISTRY/ragscale-models:2.0.0
```

Set image substitutions for `ragscale-api` and `ragscale-models` in `deploy/k8s/kustomization.yaml` via kustomize `images`. For the standalone ingestion job, replace its image with the same API image. Prefer immutable digests and configure the cluster's private registry access. Review storage classes, resource limits, image revisions, model cache persistence and network policy for your cluster.

Create namespace and private secrets using the same generated local environment (never commit secret output):

```bash
kubectl apply -f deploy/k8s/namespace.yaml
python scripts/setup_env.py  # only if no existing private env
python scripts/k8s_secrets.py | kubectl apply -f -
kubectl apply -k deploy/k8s
kubectl -n ragscale get pods,pvc,svc
kubectl -n ragscale rollout status statefulset/qdrant --timeout=10m
kubectl -n ragscale rollout status deployment/models --timeout=20m
kubectl -n ragscale rollout status deployment/vllm --timeout=25m
```

The API has an intentionally failing readiness probe until a published compatible collection exists. Do not wait for the API rollout before initial ingestion.

Mount the small sample corpus as a ConfigMap (for larger/private data, use controlled PVC/object storage and an operator-only job; do not use ConfigMaps for sensitive corpora):

```bash
kubectl -n ragscale create configmap ragscale-corpus --from-file=corpus.json=evaluation/corpus.json
kubectl create -f deploy/k8s/ingest-job.yaml
kubectl -n ragscale get jobs
# Replace JOB_NAME with the generated job name shown:
kubectl -n ragscale logs -f job/JOB_NAME
kubectl -n ragscale rollout status deployment/api --timeout=10m
kubectl -n ragscale port-forward svc/api 8000:8000
```

Forward Grafana separately: `kubectl -n ragscale port-forward svc/grafana 3000:3000`. Do not expose storage, internal model APIs or Prometheus publicly. For a real customer endpoint, install a TLS/authenticated gateway with request size/time limits, enterprise identity/group claims, WAF, service-level access control, secret-manager integration, and audit logging. Provision network egress for model repositories only as required and pin reviewed model revisions. Ensure RPC and storage encryption. The bundled NetworkPolicy limits ingress to the data plane; it is not full zero-trust/east-west TLS.

Enable storage snapshots/backup retention for source corpora, peer data, and runtime configuration. Prometheus/Grafana Kubernetes examples use ephemeral metric/config storage; configure persistent/managed monitoring for long-term retention and Alertmanager/PagerDuty integration. Kubernetes Redis, vLLM and observability are single replicas by default; replace or replicate them for the selected SLO.

## Quality and load gates

1. Validate cluster membership/shard distribution and confirm intended replicas and actual physical nodes.
2. Run `evaluation/retrieval_ablation.py` and `evaluation/runner.py` in the trusted API pod (or operator host with appropriate network). Copy result JSON out. Evaluate both group and tenant denied cases. No ACL leak and no transport errors are mandatory, not optional.
3. Run repeated and cache-disabled workloads at representative concurrency and document counts. Capture Prometheus stage p95/p99, queue behavior, errors, cache false-hit rate, hit distribution and memory/disk.
4. Run `scripts/benchmark_vllm.py` against the actual serving endpoint through an authenticated trusted path; on the GPU host record VRAM. Repeat at different output lengths and concurrency. Target latency/throughput based on the product's SLO, not the old offline data.
5. Test one Qdrant peer outage in dedicated staging, then recovery and active replica state. Start by verifying uncached requests either return valid citations or explicit 503; never present partial data as a complete answer. Test Redis outage (rate limiter fails closed), model timeout (verified route abstains), expired secrets, alias cutover under traffic, and reranker outage (503).
6. Reindex from controlled immutable source corpus and restore a tested snapshot in a **new** isolated cluster before claiming disaster recovery. Record RPO/RTO.
7. Independently review security, tenant isolation, authorization group semantics, prompt injection, citation entailment, backup, dependency CVEs, model licenses and secret rotation. Set acceptance thresholds and sign off.
8. Canary a reviewed generation and model profile before broad rollout. Keep a retained valid generation only if it complies with current ACL/deletion rules.

## Rollback and incident handling

Ingest outputs collection ID, corpus hash and published flag. To roll back, the authorized ingest command `--activate COL --publish` checks compatible model profile, collection health and replicas; it switches one alias atomically and checks read-back. Never roll back content removed by legal/deletion/authorization policy. Request generation pinning means in-flight requests started before cutover can finish against their original source snapshot; account for this during urgent access revocation. Cache scopes change with generation and model profile. Retire old collections and caches using a separately authorized retention process after in-flight requests have drained and restore tests pass. No destructive purge is automated by this lab.

For errors, inspect request-id logs (no raw query/quote text), stage histograms and model/Qdrant health. Do not bypass authorization or grounding checks. If a component cannot perform its function, preserve explicit partial/abstained/503 semantics rather than suggesting unverified content.
