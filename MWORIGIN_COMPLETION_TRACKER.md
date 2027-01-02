# MWOrigin Completion Tracker

**Updated:** 2027-01-02
**Branch:** `main`
**Use with:** [Next Agent Handover](MWORIGIN_NEXT_AGENT_HANDOVER.md), [Defect Inventory](MWORIGIN_COMPLETE_DEFECT_INVENTORY.md), and [Production Release Plan](docs/PRODUCTION_RELEASE_PLAN.md).

Statuses describe repository evidence, not live production deployment.

| ID | Priority | Workstream | Status | Exact next action / completion evidence |
|---|---|---|---|---|
| BASE-01 | Done | Protect and preserve working tree | Complete | Branch `main`; no unpushed commits before preservation; all existing changes retained and included in final reviewed commit. |
| PH1-01 | Done with external checks pending | Public data and verification files | Implemented/tested locally | Keep public response/proof protections; separately validate legacy S3, malformed image handling, browser paths and deployed storage access. |
| PH2-01 | Done locally; deployment pending | Webhook SSRF and trusted proxy/rate limit | Implemented/tested locally | Configure real proxy CIDRs, shared Redis and outbound egress only after deployment topology is approved. |
| PH3-01 | Done for SQLite; PostgreSQL pending | ORM/Alembic drift | Fresh SQLite single head `bizverify002`; schema check and rollback/re-upgrade pass | Run disposable PostgreSQL and supported prior-schema tests; preserve data and report exact output. |
| PR2-01 | Done locally; PR remains open | PR #2 selective reconciliation | Useful Brand/Creator discovery, app hardening, queue/readiness, external replay and PostgreSQL CI changes were compared and reconciled; branch migration defects were not blindly merged. | Keep PR #2 open until review disposition is published; do not close solely for local reconciliation. |
| SEC-01 | Done locally; production evidence review pending | Trust/payment evidence provenance | Implemented locally | Seller-confirmed payments now create `payment.seller_confirmed` with `seller_reported` evidence and pending status; supplier payments create `payment.supplier_reported` evidence; public trust records expose evidence source/labels. |
| PRIV-01 | High | Privacy/proof lifecycle | Partial | Validate image contents, legacy private storage, PII access/export audit, retention/deletion and consent with legal/product decisions. |
| AUTH-01 | High | Registration fixes | Merged in PR #1 (`3dedfd3`) | Registration changes are on `main`; refreshed backend migration/tests and frontend checks passed before merge. |
| APP-01 | High | Developer test stores | Unmerged remote branch | Review `origin/issue-4-app-ecosystem-phase-0-1` commits `daf0095`, `4ed9dbb` for isolation, migration, rate limits and CI. |
| OPS-01 | High | Durable queue and production worker | Implemented/tested locally; operations pending | Redis queue uses a processing list, restart recovery, bounded retries and dead-letter handling; unknown tasks are dead-lettered. Validate at-least-once behavior/idempotency, real Redis/worker outages, lag/alerting and restore procedures. |
| OPS-02 | High | Readiness/config validation | Implemented locally; deployment pending | Production settings validation fails closed; `/ready` checks the database and configured Redis while `/health` remains liveness. Verify actual deployment config and dependency-failure behavior. |
| OPS-03 | High | Backups and restore | Pending | Define RPO/RTO and add isolated PostgreSQL/media backup/restore rehearsal; no production mutation. |
| SEC-02 | High | Deployment network boundary | Pending | Confirm actual Caddy/Nginx hops; configure trusted proxy CIDRs and egress policy; add Compose validation. |
| ADMIN-01 | Medium-high | Admin PII access controls | Partial | Complete route-by-route read/export audit and retention inventory; test admin role, masking and tenant isolation. |
| FLOW-01 | Medium | Browser acceptance | Not verified | Run customer/seller/Brand/Creator/Admin key journeys in an available browser runner; no browser suite was available this session. |
| ADS-01 | Medium | Sponsored Ads completeness | Partial | Finish policy-approved budget/fraud/moderation/billing gaps; no organic rank influence; do not report click/referral as sale. |
| BRAND-01 | Medium | Brand/Creator lifecycle | Partial | Scope and test remaining memberships, campaign/collaboration lifecycle, creator compensation boundaries and reports. |
| META-01 | Blocked | Instagram/Meta | External access required | Obtain authorized app/account/scopes/KMS/callback; verify a real test connection and revocation before claiming integration. |
| PRIV-02 | Blocked | Unified analytics/AdSense | Legal/product/external approval required | Do not add visitor tracking or enable AdSense until purpose, consent, retention/deletion, publisher and policy requirements are approved. |
| UX-01 | Medium | Bundle/accessibility | Partial | Investigate the latest 836.51 kB minified JS chunk using measured code splitting; test responsive, keyboard and accessibility paths. |

| CS-01 | High | Connected Shop Commerce | Partial; latest commerce + CRM changes CI pending; production rollout pending | Existing shop/product/rack QR, enquiry handoff, UPI link and manual reconciliation remain. Latest branch adds recent visitor QR-to-order attribution, rack/product attributed order-value API and seller Website UI; regression tests were added but latest commits have no returned CI run. Server cart persistence and guest-to-account sync are now coded with regression coverage (CI pending). Quotation-bound checkout now snapshots line prices, GST/tax and freight into orders and invoices, with regression coverage (latest CI pending). Still pending: automated payment gateway webhooks, WhatsApp Cloud API, courier APIs/webhooks, cart concurrency/expiry validation, tax invoice compliance review, and full security/browser/production acceptance. Seller CRM now has a unified seller-scoped timeline API and UI for enquiries, quotations, orders and follow-ups; latest test and frontend changes are CI-pending. Order value is not payment evidence. See `docs/CONNECTED_SHOP_COMMERCE_IMPLEMENTATION.md`. |

## Latest local verification

**Post-merge local verification (after PR #1; queue reliability fix validated):**

- Full backend suite passed, including queue unknown-task and restart-recovery regressions.
- Full backend suite passed after selective PR #2 reconciliation.
- Disposable PostgreSQL 16 upgrade, `alembic check`, downgrade to `bizverify002`, and re-upgrade to `reelio008` passed with no ORM drift.
- Added public verified Brand discovery/pages, Brand profile editing, canonical Brand/Seller/Product/Campaign creator-post links, app lifecycle hardening, signed webhook metadata, external supplier replay ordering, and PostgreSQL CI migration coverage.
- Frontend: 16 tests passed; TypeScript and production build passed. Vite reports an 836.51 kB minified JavaScript chunk over its 500 kB advisory.
- Fresh SQLite migration to the single head `bizverify002`, `alembic check`, downgrade to `667daf571701`, and re-upgrade passed.
- The previous CI migration failure was caused by independent `bizverify001` and `checkout001` heads. `merge002` now joins them; `bizverify002` fixes timestamp nullability drift.
- PR #1 is merged as `3dedfd3`. PR #2 remains open and conflicting, has no reported checks, and has not been merged; its broad changes are not adopted wholesale.
- The production Compose template already includes Redis, the API, a worker, dependency health checks, and a `/ready` health check. This is template evidence only, not a production deployment or recovery rehearsal.
- PostgreSQL, browser E2E, production deployment, live providers, backups/restores and egress topology remain unverified.

- **2026-12-26 snapshot:** Backend full test suite passed; 95 test cases were exercised; one Starlette/httpx `TestClient` deprecation warning.
- Frontend: 10 tests passed; TypeScript and Vite production build passed.
- Fresh SQLite migration to `crm003`, `alembic check`, downgrade/re-upgrade and canonical enquiry preservation passed.
- Vite advisory: 780.70 kB minified main JavaScript chunk.
- PostgreSQL, browser E2E, production deployment, live providers, backups/restores and egress topology are not verified.

Update this table when a task actually changes status, with test names/results and any still-blocked acceptance conditions. Do not mark a task done from code presence alone.
