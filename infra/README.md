# Infrastructure Operations (`infra/`)

## Database Backups & Retention

- `infra/backups/backup-postgres.sh`: Creates a compressed custom-format `pg_dump` archive with a `.sha256` checksum and optional S3 upload (`BACKUP_S3_BUCKET`).
- `infra/backups/restore-postgres.sh`: Verifies checksums and restores a `.dump` archive (supports `--verify-only` to validate archive integrity via `pg_restore --list`).
- `infra/backups/prune-backups.sh`: Deletes `discoverx_*.dump` backups (and matching `.sha256` files) older than `BACKUP_RETENTION_DAYS` (default `30`).
- `infra/backups/retention-policy.json`: Declarative schedule and retention policy (`7` daily, `4` weekly, `6` monthly).
- `infra/backups/crontab.example`: Reference cron entries for daily backup (`02:00 UTC`) and retention pruning (`02:30 UTC`).
