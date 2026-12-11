# ATLAS hot/cold storage migration (archive phase)
Private object storage: atlas-cold-history-v1. Historical market tables only: atlas_deep_4h_snapshots and atlas_tse_snapshots.
No public archive, no row deletion, no new paid plan. Export uses existing service credential inside CI; only integrity metadata is uploaded as an artifact.
Phase 1 exports all rows in immutable digest-keyed gzip JSONL chunks, checks each PostgreSQL typed roundtrip, reads all chunks back and reconciles exact row count and ordered SHA-256 with source inventory before publishing manifest. It aborts if source changes.
Phase 2 requires a durable independent backup, review of legacy readers and foreign keys, tested restoration into a disposable isolated environment, and a guarded migration keeping at least the latest seven days of observations per table. Do not delete based solely on a pilot or same-project object store. Compact only after verified migration; VACUUM FULL locks the table and may need temporary disk.
Do not archive credentials, users, notifications, or the active paper ledger. No changes to the independent 336-hour lab or A2A.
