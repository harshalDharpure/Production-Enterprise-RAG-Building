# Validation and acceptance matrix

| Gate | Status in authoring environment |
|---|---|
| Original offline lab and bench | Passed previously; raw v1 benchmark retained |
| Production API, ACL/cache/routing/verification, HTTP request contract tests | Passed with deterministic test doubles |
| File parsing and split/masked-label tests | Passed |
| Deployment YAML parse + corpus/dataset/Grafana checks | Passed |
| Browser JS syntax | Passed; no real visual browser validation |
| Actual Redis + three Qdrant peers | Live-service GitHub CI test provided; not executed locally |
| Docker image build and Compose config runtime validation | CI/build commands provided; Docker absent locally |
| Kubernetes API validation, deployment, rollout, volume/fault recovery | Manifests parse; live cluster not available |
| Real Sentence Transformers and cross-encoder weights | Model service implementation; models not downloaded/run here |
| vLLM GPU streaming/TTFT/TPOT/GPU memory | Benchmark and manual GPU CI job provided; no GPU here |
| Real retrieval/answer metrics, SFT/retriever training and adapter serving | Scripts and labeled data provided; **not run** |
| Production security, load/SLO, backup and recovery acceptance | Runbook provided; independent review and staging acceptance required |

The unit-test log in `benchmarks/v2-contract-tests.txt` contains actual local output. The single opt-in live service test is skipped unless real Redis/Qdrant test services are supplied. The lightweight offline baseline is not a substitute for real distributed integration and GPU validation. Do not fill missing GPU or SLO results with estimated numbers.

## v3 release
Additional local contract tests cover model-assisted semantic boundaries with a deterministic model double, atomic blocks, cold archive roundtrip/ACL/checksum/no-overwrite, staging-only restore, API session and static console, production timing/token trace, exact-case guard, and lab cache bypass. See `benchmarks/v3-contract-tests.txt`. Node syntax and HTTP assets verified. Browser executable was unavailable locally, so visual rendering and interaction E2E on Chromium are unverified. Cold archive and S3 operations against real infrastructure remain acceptance gates.
A separate GitHub Actions browser-smoke job will launch actual Chromium, run the local profile, exercise identity switching and L1, check desktop/mobile overflow, and upload real application screenshots after success. It has not run here.
