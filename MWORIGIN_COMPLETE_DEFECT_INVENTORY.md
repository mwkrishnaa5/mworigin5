# MWOrigin Complete Defect and Gap Inventory

**Updated:** 2026-12-26
This is the consolidated starting index, not a claim that every row is a production vulnerability. Findings are based on repository code and disposable local checks; no penetration test or production access occurred.

## P0 — Public data and document exposure

| ID | Finding | State / next action | Evidence |
|---|---|---|---|
| P0-01 | Baseline public seller/site serializers exposed fields outside the intended public allowlist. | Code-level allowlists and regression tests are present. Validate the deployed API and confirm public contact policy before release. | `backend/app/api/v1/public.py`, `backend/app/services/website.py`, `backend/app/schemas/models.py`; [security audit](docs/SECURITY_PRIVACY_AUDIT.md). |
| P0-02 | Verification documents were publicly reachable through static uploads. | New proof paths are protected and public `/uploads/proofs/*` is denied. Still validate legacy local/S3 objects, storage policy and malformed-file rejection. | `backend/app/api/v1/uploads.py`, `backend/app/services/verification_documents.py`, `backend/app/main.py`. |

## P1 — Security, trust and data integrity

| ID | Finding | State / next action | Evidence |
|---|---|---|---|
| P1-01 | Webhook SSRF risk from configurable seller/app destinations. | URL policy, send-time resolution, IP pinning, redirects disabled and redaction are locally tested. Add deployment egress restriction and dependency compatibility check. | `backend/app/core/webhook_urls.py`, `backend/app/services/safe_webhooks.py`, `backend/app/services/tasks.py`, network tests. |
| P1-02 | Forwarded-IP spoofing and process-local rate limiting. | Untrusted XFF ignored; Redis shared limiter path fails closed. The production template includes Redis and sample proxy CIDRs; actual deployed Redis/proxy configuration remains unverified. | `backend/app/core/rate_limit.py`, `backend/app/core/config.py`, `deploy/docker-compose.prod.yml`. |
| P1-03 | Manual seller or supplier claims can be misread as independent trust/payment verification. | **Implemented locally; broadened review pending.** Seller and supplier payment records now carry explicit evidence source and are not emitted as `payment.captured` or independent provider verification. | `backend/app/api/v1/seller_commerce.py`, `backend/app/services/external_orders.py`, `backend/app/services/trust_engine.py`, seller/public trust schemas and focused tests. |
| P1-04 | ORM/migration drift blocked safe release comparison. | Current worktree has a single `bizverify002` head; fresh SQLite `alembic check` and rollback/re-upgrade pass. PostgreSQL and supported historical snapshots remain unverified. | [Database audit](docs/DATABASE_INTEGRITY_AUDIT.md), `backend/alembic/versions/bizverify002_verification_timestamps_not_null.py`. |
| P1-05 | Queue delivery is at-least-once; worker crashes can cause retries/duplicates, and operational queue alerts are not proven. | Processing-list recovery, bounded retries, dead-letter handling (including unknown tasks) and regression tests exist locally. Validate idempotency and crash/outage behavior with real Redis; define lag/dead-letter alerting. | `backend/app/workers/runner.py`, `backend/app/services/queue.py`, `backend/tests/test_queue.py`. |
| P1-06 | Liveness alone does not establish dependency readiness. | `/health` remains liveness; `/ready` checks the database and configured Redis. Verify production dependency-failure behavior and deployment health checks. | `backend/app/main.py`, `backend/tests/test_health.py`, `deploy/docker-compose.prod.yml`. |
| P1-07 | Production deployment and recovery policy are not verified. | The production Compose template includes PostgreSQL, Redis, API, worker and health checks; production settings validate required assumptions. PostgreSQL 16 and Reelio migration upgrade/check/downgrade/re-upgrade pass on a disposable database. Backup/restore scripts exist; live restore, alerts, rollback and deployment remain unverified. | `deploy/docker-compose.prod.yml`, `backend/app/core/config.py`, `scripts/backup_postgres.sh`, `scripts/restore_postgres.sh`, [release plan](docs/PRODUCTION_RELEASE_PLAN.md). |
| P1-08 | PostgreSQL schema compatibility is unknown. | No safe disposable PostgreSQL was available; test before production migration. | Alembic chain, current SQLite source head `bizverify002`. |

## P2 — Privacy, access review and product completeness

| ID | Finding | State / next action | Evidence |
|---|---|---|---|
| P2-01 | General consent, privacy requests, export/deletion and retention are incomplete. | Obtain legal/product decisions; implement workflows using canonical User, with audit and retention tests. | [Security/privacy audit](docs/SECURITY_PRIVACY_AUDIT.md). |
| P2-02 | Admin PII read/export audit coverage is not fully inventoried across every route. | Complete route-by-route access audit, permissions and masking tests. | `backend/app/api/v1/admin.py`, CRM tests. |
| P2-03 | Native Ads billing/reconciliation/fraud/qualified-lead/verified-ROAS support is partial. | Continue only with product/commercial decisions; preserve organic ranking and source labels. | [Ads audit](docs/MINUTEWAY_SPONSORED_ADS_CURRENT_AUDIT.md), `backend/app/api/v1/ads.py`. |
| P2-04 | Brand/Creator memberships, collaboration and reporting are incomplete. | Compare against approved scope; keep compensation/payout and external metrics explicitly sourced. | Brand/collaboration/creator APIs and pages; [feature matrix](docs/FEATURE_GAP_MATRIX.md). |
| P2-05 | Full customer/seller/Brand/Creator/Admin browser acceptance is missing. | Browser automation was not available; run approved journeys and tenant/role checks when available. | Frontend pages and existing unit suites. |
| P2-06 | Main frontend JS chunk is 836.51 kB minified. | Measure and code-split; do not merely raise Vite’s warning limit. | Latest `npm run build` output. |
| P2-07 | Provider integrations remain unverified or unimplemented. | Meta requires authorized app/account/scopes/KMS; payment/carrier/CRM/messaging need provider approval and real sandbox runs. | Config and integration foundations only. |

## P3 — Gated expansion

- Unified visitor/acquisition intelligence, broad event collection and AI recommendations: do not implement until legal basis/consent, minimization, retention, deletion, access and aggregation are decided.
- AdSense: keep disabled and limited to eligible public editorial pages until publisher approval, verified CMP, original-content/policy review, slot setup and accidental-click review.
- Additional checkout, escrow, payouts or marketplace payments: out of scope without explicit product/financial approval.

## Separate unmerged work

- Registration PR #1 was merged as `3dedfd3`.
- PR #2 (`integration/minuteway-unified`) remains open, conflicting, and without reported checks. Its useful changes were selectively reconciled where compatible; migration defects and divergent old code were not merged wholesale. Keep the PR open until its final disposition is approved.
- `origin/issue-4-app-ecosystem-phase-0-1`: commits `daf0095` and `4ed9dbb`. Review sandbox isolation, migration, rate limits and CI before integrating.
- `origin/agents/minuteway-brand-creator-platform-complete-functi` and `origin/branding/mworigin-ebay-inspired` have no commits unique to the current `main` baseline.

See [MWORIGIN_COMPLETION_TRACKER.md](MWORIGIN_COMPLETION_TRACKER.md) for the immediate next actions and [MWORIGIN_NEXT_AGENT_HANDOVER.md](MWORIGIN_NEXT_AGENT_HANDOVER.md) for setup and architecture.
