# 24/7 deployment

This bundle runs MinuteWay on a VPS with Docker Compose, Caddy and automatic HTTPS.

1. Install Docker on the server.
2. Put this repository at `/opt/minuteway`.
3. Copy `deploy/.env.example` to `deploy/.env`, set the domain and strong secrets, and keep the file outside version control with permissions restricted to the deployment user. Use a password-safe database password (letters and numbers) because Compose constructs `DATABASE_URL` from it.
4. Ensure `172.31.240.0/24` does not conflict with an existing Docker/network subnet on the VPS. If it does, update the Compose subnet, each static service IP, and `TRUSTED_PROXY_CIDRS` together.
5. Point the domain's DNS A record at the server IP.
6. Open ports 80 and 443 in the firewall.
7. Start the stack:

```bash
cd /opt/minuteway/deploy
docker compose -f docker-compose.prod.yml up -d --build
```

The production stack runs PostgreSQL, persistent Redis, ClamAV, the API, a Redis-backed worker, the frontend, and Caddy. The API container runs Alembic migrations during startup; `/ready` checks PostgreSQL and Redis before Compose considers the API healthy. **Before deploying a migration to an existing production database, take backups of PostgreSQL and `data/uploads`, preserve the matching `BUSINESS_DATA_ENCRYPTION_KEY`, and verify restore in an isolated environment. Do not start the stack or run migrations until those restore checks pass.** The verification migration downgrade drops its added evidence/history tables and is not a rollback plan after use. Set the business-verification encryption key, SMTP/SMS provider settings, and keep the ClamAV service healthy before accepting verification uploads. An authorized GST provider is optional; without one, GST lookup remains explicitly unavailable and verification uses manual review. See [Business verification](../docs/BUSINESS_VERIFICATION.md) for the provider contract and launch checks. Do not run demo seeding on a production database.

For boot and crash recovery, install the systemd unit:

```bash
sudo cp systemd/minuteway.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now minuteway
```

Seed demo data only if this is a demo server:

```bash
docker compose -f docker-compose.prod.yml exec -T backend python -m scripts.seed_demo
```

## Disposable backup and restore rehearsal

The repository includes scripts for PostgreSQL and media archive creation:

```bash
sudo ./scripts/backup_postgres.sh /var/backups/minuteway
```

The script prints the database dump and media archive paths. Restore only in an approved
disposable environment:

```bash
sudo ./scripts/restore_postgres.sh /var/backups/minuteway/mworigin-<timestamp>.dump
```

This script is an operational helper, not production authorization or a restore drill.
Verify application smoke tests and media inventory after restore before changing DNS or
traffic. The scripts do not contact a provider, alter DNS, or deploy a live database.
