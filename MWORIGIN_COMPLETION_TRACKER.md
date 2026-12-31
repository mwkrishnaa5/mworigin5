# MWOrigin Completion Tracker

**Updated:** 2026-12-31
**Branch:** `main`
**Use with:** [Next Agent Handover](MWORIGIN_NEXT_AGENT_HANDOVER.md), [Defect Inventory](MWORIGIN_COMPLETE_DEFECT_INVENTORY.md), and [Production Release Plan](docs/PRODUCTION_RELEASE_PLAN.md).

Statuses describe repository evidence, not live production deployment.

| ID | Priority | Workstream | Status | Exact next action / completion evidence |
|---|---|---|---|---|
| BASE-01 | Done | Protect and preserve working tree | Complete | Branch `main`; no unpushed commits before preservation; all existing changes retained and included in final reviewed commit. |
| PH1-01 | Done with external checks pending | Public data and verification files | Implemented/tested locally | Keep public response/proof protections; separately validate legacy S3, malformed image handling, browser paths and deployed storage access. |
| PH2-01 | Done locally; deployment pending | Webhook SSRF and trusted proxy/rate limit | Implemented/tested locally | Configure real proxy CIDRs, shared Redis and outbound egress only after deployment topology is approved. |
| PH3-01 | Done for SQLite; PostgreSQL pending | ORM/Alembic drift | Fresh SQLite single head `bizverify002`; schema check and rollback/re-upgrade pass | Run disposable PostgreSQL and supported prior-schema tests; preserve data and report exact output. |
| SEC-01 | Done locally; production evidence review pending | Trust/payment evidence provenance | Implemented locally | Seller-confirmed payments now create `payment.seller_confirmed` with `seller_reported` evidence and pending status; supplier payments create `payment.supplier_reported` evidence; public trust records expose evidence source/labels. |
| PRIV-01 | High | Privacy/proof lifecycle | Partial | Validate image contents, legacy private storage, PII access/export audit, retention/deletion and consent with legal/product decisions. |
| AUTH-01 | High | Registration fixes | Open PR #1; code review/integration pending | The failing CI cause was the base migration graph's two heads; a local merge/schema fix now exists. Review registration changes and rerun PR checks before merging. |
| APP-01 | High | Developer test stores | Unmerged remote branch | Review `origin/issue-4-app-ecosystem-phase-0-1` commits `daf0095`, `4ed9dbb` for isolation, migration, rate limits and CI. |
| OPS-01 | High | Durable queue and production worker | Pending; PR #2 conflicts with main and has no checks | Review/adapt queue changes selectively; replace destructive `BLPOP` with recoverable handling and add Redis/worker/retry/dead-letter tests. |
| OPS-02 | High | Readiness/config validation | Pending | Add production-only fail-closed startup validation and dependency-aware readiness; preserve liveness endpoint. |
| OPS-03 | High | Backups and restore | Pending | Define RPO/RTO and add isolated PostgreSQL/media backup/restore rehearsal; no production mutation. |
| SEC-02 | High | Deployment network boundary | Pending | Confirm actual Caddy/Nginx hops; configure trusted proxy CIDRs and egress policy; add Compose validation. |
| ADMIN-01 | Medium-high | Admin PII access controls | Partial | Complete route-by-route read/export audit and retention inventory; test admin role, masking and tenant isolation. |
| FLOW-01 | Medium | Browser acceptance | Not verified | Run customer/seller/Brand/Creator/Admin key journeys in an available browser runner; no browser suite was available this session. |
| ADS-01 | Medium | Sponsored Ads completeness | Partial | Finish policy-approved budget/fraud/moderation/billing gaps; no organic rank influence; do not report click/referral as sale. |
| BRAND-01 | Medium | Brand/Creator lifecycle | Partial | Scope and test remaining memberships, campaign/collaboration lifecycle, creator compensation boundaries and reports. |
| META-01 | Blocked | Instagram/Meta | External access required | Obtain authorized app/account/scopes/KMS/callback; verify a real test connection and revocation before claiming integration. |
| PRIV-02 | Blocked | Unified analytics/AdSense | Legal/product/external approval required | Do not add visitor tracking or enable AdSense until purpose, consent, retention/deletion, publisher and policy requirements are approved. |
| UX-01 | Medium | Bundle/accessibility | Partial | Investigate 780.70 kB JS chunk using measured code splitting; test responsive, keyboard and accessibility paths. |

## Latest local verification

**2026-12-31 working-tree update (not yet committed):**

- Backend full test suite passed; the focused migration graph test passed.
- Frontend: 15 tests passed; TypeScript and production build passed. Vite reports an 835.73 kB minified JavaScript chunk over its 500 kB advisory.
- Fresh SQLite migration to the single head `bizverify002`, `alembic check`, downgrade to `667daf571701`, and re-upgrade passed.
- The previous CI migration failure was caused by independent `bizverify001` and `checkout001` heads. `merge002` now joins them; `bizverify002` fixes timestamp nullability drift.
- PR #1 remains open pending full code review and fresh CI. PR #2 remains conflicting, without checks, and is not merged.
- PostgreSQL, browser E2E, production deployment, live providers, backups/restores and egress topology remain unverified.

- **2026-12-26 snapshot:** Backend full test suite passed; 95 test cases were exercised; one Starlette/httpx `TestClient` deprecation warning.
- Frontend: 10 tests passed; TypeScript and Vite production build passed.
- Fresh SQLite migration to `crm003`, `alembic check`, downgrade/re-upgrade and canonical enquiry preservation passed.
- Vite advisory: 780.70 kB minified main JavaScript chunk.
- PostgreSQL, browser E2E, production deployment, live providers, backups/restores and egress topology are not verified.

Update this table when a task actually changes status, with test names/results and any still-blocked acceptance conditions. Do not mark a task done from code presence alone.
