# Hot, warm and cold vector data lifecycle

Qdrant's HNSW/INT8 retrieval index and Redis have active working sets. Qdrant stores original vectors and payloads on persistent disk; provision suitable SSD/NVMe and verify I/O. The cold tier archives **immutable published/retired physical collections** for an operator-controlled recovery process; no automatic deletion or live query of cold objects is implied.

## Export
Use an operator environment with an administrative Qdrant key and the same model/index profile. Export only a collection that has no writers. Use output path outside the checked-in source and writable by the operator container:

```bash
python -m ragscale.prod.archive export --collection rs_PROFILE_GENERATION --output /archives/generation.jsonl.gz
```

This streams paginated real dense and sparse vectors plus source/ACL payload, verifies counts, refuses overwrite, and returns a compressed file SHA-256. Store the returned digest in a trusted release manifest. A failed/incomplete export can be left on disk; quarantine and remove it explicitly. This is a portable logical backup, not a raw Qdrant shard snapshot. Use vendor-supported snapshots and a verified DR strategy for large clusters.

In Compose run with `docker compose --env-file .env.production -f compose.production.yaml --profile ops run --rm --entrypoint python -v "$PWD/archives:/archives" ingest -m ragscale.prod.archive export --collection ... --output /archives/...`. Ensure host mount permissions permit the non-root container operator to write.

## Move to lower-cost storage

On the trusted operator host, install the optional `.[cold]` extension, obtain least-privilege object-store credentials, and select a reviewed bucket. Example:

```bash
python scripts/cold_storage.py upload --bucket YOUR_BUCKET --file /archives/generation.jsonl.gz --sha256 EXPECTED_SHA256
```

The script uses a content-addressed key and SSE-S3 upload encryption. For private S3-compatible storage use an HTTPS `S3_ENDPOINT_URL`. The bucket operator must configure retention, versioning/Object Lock if appropriate, encryption/KMS and lifecycle transition policy. Archive objects contain sensitive evidence and group ACL metadata. No remote object is automatically deleted; do not upload to an unauthorized bucket.

## Restore, validate, publish

Download and verify against the trusted digest:

```bash
python scripts/cold_storage.py download --bucket YOUR_BUCKET --file /archives/recovered.jsonl.gz --sha256 EXPECTED_SHA256
python -m ragscale.prod.archive restore --input /archives/recovered.jsonl.gz --sha256 EXPECTED_SHA256
```

Restore validates the profile, each point, dense dimension, sparse indices and group ACL, point IDs, record count, SHA-256 and healthy replicas. It creates a new staging collection and **never switches the active alias**. An authorized operator must independently review restored document versions, revocations, deletions, permissions and recall before using the existing ingestion activation command. Retired data must not be reactivated when it conflicts with deletion/access-control obligations. Use provider restoration for objects transitioned to deep/archive storage before invoking download.

Acceptance: measure export duration, restore duration, data bytes, recall and cold storage bill against a dedicated real cluster; document RPO/RTO. The local tests use a controlled client double, not live object storage.
