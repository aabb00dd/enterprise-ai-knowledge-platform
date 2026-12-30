# Fieldwork operations

The default workspace limits are 500 documents, 2,048 MiB of stored PDF data and 32 pending ingestion jobs. Set `WORKSPACE_MAX_DOCUMENTS`, `WORKSPACE_MAX_STORAGE_MB` and `WORKSPACE_MAX_PENDING` before starting the API. Upload and reindex quota checks serialize per workspace. Documents awaiting deletion count toward storage until removed. Older PDFs without recorded sizes reserve the configured maximum upload size each until they are reindexed.

The Compose worker schedules recovery every minute. It republishes queued, processing and deleting jobs that have been idle for 20 minutes. Publication checks the active document generation, so duplicate deliveries cannot publish a stale index. Keep one scheduler when scaling workers. Worker shutdown and queue visibility delays can temporarily leave a job in progress.

The Compose migration creates the named dense and sparse vector collection. It copies active dense vectors from the previous collection when those vectors are available. New files are indexed directly into the current collection. Deletion removes matching points from both collections during the migration period.

## Back up and restore

Keep backup files in a private location. The database and object copies include workspace content. On a Compose installation, stop the API and worker before capturing PostgreSQL, Qdrant and S3. Keep the three stores running. With the local environment configured, run from the repository root.

```sh
docker compose stop api worker
PYTHONPATH=backend uv run --no-sync python -m app.backup backup .local/backup-demo --quiesced
docker compose start api worker
PYTHONPATH=backend uv run --no-sync python -m app.backup restore .local/backup-demo --name check1
```

The restore command verifies backup checksums before creating new targets. The example creates the `fieldwork_restore_check1` PostgreSQL database and Qdrant collection and the `fieldwork-restore-check1` bucket. It recovers the Qdrant snapshot and verifies point counts and restored object sizes. Leave live connections on the original targets until the restore has been validated. Verify all configured backups can be restored regularly, and manage off-site retention outside the application. Redis sessions and in-flight queue messages are outside this backup scope. On a separate PostgreSQL cluster, provision the `fieldwork_request` role through the Fieldwork migrations before restoring into an empty database on that cluster.
