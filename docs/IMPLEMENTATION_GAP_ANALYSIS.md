# MWOrigin Documentation and Implementation Gap Analysis

**Audit date:** 2026-12-31
**Audit type:** Documentation/implementation audit only. No application code, schema, environment settings, deployment, or original requirements were changed by this audit.

## Audit baseline and counting method

- Repository branch/HEAD observed at start: `main`, `30cf545` (`feat: complete central commerce checkout and seller workflows`).
- The worktree already contained implementation, test and tracker edits from the prior task. Those pre-existing changes were preserved and considered as current local evidence; this audit did not alter them.
- **Follow-on implementation update (2026-12-31):** this worktree now adds the `merge002` and `bizverify002` migrations, CI schema/rollback checks, and status-document updates. The current SQLite head is `bizverify002`; this does not supersede the audit's historical baseline or imply PostgreSQL/production verification.
- The inventory found **47 documentation documents** (45 Markdown and 2 documentation-style HTML artifacts) and 5 additional matching non-document files (the application HTML shell, two dependency manifests, and `ads.txt`/`robots.txt`). **52 files** matched the broad documentation/text extension scan. No PDF, DOC/DOCX or other word-processor documents were found.
- **25 documents** contain phase, roadmap, milestone, pending-work or implementation-status information; **15** of these define structured phase/step sequences.
- **100 source-local phase/step entries** were counted across those 15 structured sequences. This is a non-deduplicated source count: numbering resets in every document and repeated plans are not 100 unique program phases.
- Status classifications are local repository evidence, not production certification. The current security/evidence modifications were regression-tested in the preceding work: full backend suite, frontend suite, frontend TypeScript/build and diff checks passed. No production, provider, PostgreSQL or deployment validation was performed in this documentation audit.

The full source index is [`DOCUMENTATION_INVENTORY.md`](DOCUMENTATION_INVENTORY.md); the crosswalk and phase-level statuses are in [`MASTER_IMPLEMENTATION_PHASES.md`](MASTER_IMPLEMENTATION_PHASES.md).

## Cross-document conflict and inconsistency findings

The following **13 material conflict clusters** were identified. Some are dated historical snapshots rather than contradictory intent; they remain unsafe to read as one current plan without explicit precedence.

| # | Conflict | Documents / evidence | Resolution needed |
|---|---|---|---|
| 1 | The root README directed readers to `PROJECT_HANDOVER.md` for current status, while the newer handover called that document historical/superseded. | [`README.md`](../README.md); [`PROJECT_HANDOVER.md`](../PROJECT_HANDOVER.md); [`MWORIGIN_NEXT_AGENT_HANDOVER.md` §§A,G](../MWORIGIN_NEXT_AGENT_HANDOVER.md) | **Resolved 2026-12-31:** README now links to the current tracker/handover and identifies `PROJECT_HANDOVER.md` as historical. |
| 2 | Migration-head statements range from `brandcreator005`, `channel001`, `ads002`, `crm002` and `crm003` to the previously unmerged `bizverify001`/`checkout001` branches. | [`PROJECT_HANDOVER.md`](../PROJECT_HANDOVER.md); [`MINUTEWAY_CURRENT_STATE_AUDIT.md`](MINUTEWAY_CURRENT_STATE_AUDIT.md); [`MINUTEWAY_CUSTOMER_CRM_MIGRATION_VERIFICATION.md`](MINUTEWAY_CUSTOMER_CRM_MIGRATION_VERIFICATION.md); [`DATABASE_INTEGRITY_AUDIT.md`](DATABASE_INTEGRITY_AUDIT.md) | **Resolved locally:** `merge002` joins both branch heads and `bizverify002` is the current SQLite head. Old values remain dated historical evidence; PostgreSQL remains unverified. |
| 3 | `DATABASE_INTEGRITY_AUDIT.md`'s historical body reports the pre-CRM schema state and conflicts with later status updates. | [`DATABASE_INTEGRITY_AUDIT.md` updates and historical body](DATABASE_INTEGRITY_AUDIT.md) | **Resolved in current status:** a 2026-12-31 addendum records `bizverify002`, clean SQLite schema comparison, and the PostgreSQL caveat; the old body remains historical. |
| 4 | The feature-gap matrix's update banner says public-data/proof and webhook hardening are implemented, while its capability rows still list those controls and schema drift as unresolved. | [`FEATURE_GAP_MATRIX.md` status note and security/migration rows](FEATURE_GAP_MATRIX.md) | Add row-level dated updates or identify the body as the prior baseline; do not treat the table and banner as simultaneous status. |
| 5 | SSRF is simultaneously described as the next implementation task and as locally fixed. | [`MINUTEWAY_CURRENT_STATE_AUDIT.md` Executive summary/recommendation](MINUTEWAY_CURRENT_STATE_AUDIT.md); [`MINUTEWAY_NEXT_IMPLEMENTATION_PLAN.md` Phase 1](MINUTEWAY_NEXT_IMPLEMENTATION_PLAN.md); [`MWORIGIN_COMPLETION_TRACKER.md` PH2-01](../MWORIGIN_COMPLETION_TRACKER.md) | Mark old plan/audit as historical; track remaining deployment egress/proxy acceptance separately from application fixes. |
| 6 | SEC-01 trust/payment provenance was marked done locally in the tracker but unresolved in older handover/release text. | [`MWORIGIN_COMPLETION_TRACKER.md` SEC-01](../MWORIGIN_COMPLETION_TRACKER.md); [`MWORIGIN_NEXT_AGENT_HANDOVER.md` §D.1](../MWORIGIN_NEXT_AGENT_HANDOVER.md); [`PRODUCTION_RELEASE_PLAN.md` Phase 3](PRODUCTION_RELEASE_PLAN.md) | **Resolved in current status:** handover and release plan now record the local seller/supplier evidence labels and retain broader fulfilment/provider verification as pending. |
| 7 | Brand/Creator phase completion varies by snapshot: earlier integration text calls Creator Social unimplemented, later reports call it locally accepted, while Phase 1/3 are partial with different remaining items. | [`INSTASTORYGO_MINUTEWAY_INTEGRATION_PLAN.md` §Phases](INSTASTORYGO_MINUTEWAY_INTEGRATION_PLAN.md); [`MINUTEWAY_IMPLEMENTATION_PROGRESS.md` §§Phase 2–3](MINUTEWAY_IMPLEMENTATION_PROGRESS.md); [`UNIFIED_COMMERCE_BRAND_CREATOR_GAP_ANALYSIS.md` live checklist](UNIFIED_COMMERCE_BRAND_CREATOR_GAP_ANALYSIS.md) | Preserve as dated history; use the newest progress evidence and keep provider/production acceptance explicitly separate from local implementation. |
| 8 | User Intelligence uses incompatible phase semantics: audit Phase 1 is Customer CRM; implementation step 1 is consent after CRM. | [`MINUTEWAY_USER_INTELLIGENCE_AUDIT.md` phased decision](MINUTEWAY_USER_INTELLIGENCE_AUDIT.md); [`MINUTEWAY_USER_INTELLIGENCE_IMPLEMENTATION.md` phased next steps](MINUTEWAY_USER_INTELLIGENCE_IMPLEMENTATION.md) | Rename to distinct track IDs (e.g. CRM delivery vs post-CRM privacy/analytics steps) before assigning status or dependencies. |
| 9 | Native advertising has a historical “no first-party ads engine” baseline and a later current audit describing a partial engine. | [`MINUTEWAY_ADVERTISING_AUDIT_AND_PLAN.md`](MINUTEWAY_ADVERTISING_AUDIT_AND_PLAN.md); [`MINUTEWAY_SPONSORED_ADS_CURRENT_AUDIT.md`](MINUTEWAY_SPONSORED_ADS_CURRENT_AUDIT.md) | The older report is explicitly superseded; retain its original requirements but point all current capability claims to the current audit. |
| 10 | Marketplace boundaries conflicted: core architecture/conventions say discovery and enquiry only, but reference architecture called the marketplace checkout. | [`ARCHITECTURE.md` Product boundary](ARCHITECTURE.md); [`AGENTS.md` marketplace rules](../AGENTS.md); [`MINUTEWAY_REFERENCE_ARCHITECTURE.md` domain table](MINUTEWAY_REFERENCE_ARCHITECTURE.md) | **Resolved 2026-12-31:** reference architecture now says marketplace discovery creates enquiries, not platform orders; seller websites/supplier handoffs own checkout. |
| 11 | Developer Test Stores are described in a feature lifecycle guide and exist in current API/model/UI/tests, while tracker/handover describe review of an unmerged remote branch as pending. | [`DEVELOPER_TEST_STORES.md`](DEVELOPER_TEST_STORES.md); current `backend/app/api/v1/developer.py`, `backend/app/models/entities.py`, `frontend/src/pages/developer/Apps.tsx`, `backend/tests/test_marketplace_trust_apps.py`; [`MWORIGIN_COMPLETION_TRACKER.md` APP-01](../MWORIGIN_COMPLETION_TRACKER.md) | Distinguish the feature already on this checkout from additional branch-only work; compare branch diff before keeping APP-01 pending. |
| 12 | AdSense status is described both as a disabled editorial-path/consent hook and as an Auto Ads loader/publisher record in static site docs, making “configured” easy to misread as “approved/serving.” | [`MINUTEWAY_IMPLEMENTATION_PROGRESS.md` AdSense section](MINUTEWAY_IMPLEMENTATION_PROGRESS.md); [`WEBSITE_ADSENSE_RENDER.md` §AdSense](WEBSITE_ADSENSE_RENDER.md); [`PRODUCTION_READINESS_AUDIT.md` AdSense section](PRODUCTION_READINESS_AUDIT.md) | Separate source code/`ads.txt` presence, runtime enablement, publisher approval, CMP consent and observed production serving into different statuses. |
| 13 | Current test/migration/bundle numbers and dates vary across handovers, CRM reports and audit snapshots; reports do not always label their figures as historical near every table. | [`MWORIGIN_COMPLETION_TRACKER.md`](../MWORIGIN_COMPLETION_TRACKER.md); [`MWORIGIN_NEXT_AGENT_HANDOVER.md`](../MWORIGIN_NEXT_AGENT_HANDOVER.md); CRM/progress/audit reports listed above | Record command, source SHA, date and environment at every verification; avoid copying old counts into current status. |

## Current implementation status by major workstream

| Workstream | Current repository status | Evidence and limits |
|---|---|---|
| Marketplace discovery and seller-scoped enquiries | Implemented locally and tested. | Core `Seller`/`Product`/`Enquiry` flows are canonical. Marketplace remains enquiry-only. |
| Seller websites and orders | Implemented foundations; payment/shipping only partly integrated. | Website checkout, inventory, tracking, invoices, complaints/evidence, photos and exports exist. No platform payment capture, seller payouts or live carrier connection. |
| Seller CRM and Admin Customer 360 | CRM foundations implemented locally; privacy lifecycle partial. | Canonical records, lead metadata, activities, assignments, masking and export exist. Retention/deletion, broad admin-read auditing and provider-delivered reminders remain. |
| Public data and proof access | Application controls reported implemented/tested locally. | Actual legacy S3 policies, malformed-image handling and deployed behavior remain unverified. |
| Webhook URL and rate-limit protections | Application-level hardening implemented/tested locally. | Actual trusted proxies, Redis topology, outbound egress rules and deployed transport remain unverified. |
| Schema/migrations | `reelio008` is the single head; fresh SQLite and PostgreSQL 16 upgrade, `alembic check`, downgrade to `bizverify002`, and re-upgrade pass. | Representative real historical data upgrade and live restore remain unverified. |
| Order trust/payment provenance | Local fix implemented and regression-tested in current worktree. | Manual seller and supplier claims are labelled separately and are not called independent provider verification. Broader fulfilment/trust summary semantics and provider evidence remain. |
| Brand and Creator | Partial foundations; Creator Social locally accepted according to historical progress report. | Memberships, campaigns, creator social and collaboration revisions exist. Full lifecycle, E2E/current browser rerun, verified Meta metrics and production provider connection are not complete. |
| Native sponsored advertising | Partial. | Campaigns, creatives, placements, budget/event/conversion foundations exist. Billing, fraud, qualified lead, robust attribution and verified ROAS remain incomplete. |
| Offers/promotions | Promotions exist; canonical redemption/discount system is missing. | Approved promotion links are not equivalent to valid offers with eligibility, claim limits, expiry and redemption. |
| Analytics and recommendations | No complete unified system. | Site visits, ad events, CRM and commerce records remain separate; consent-aware event warehouse and evidence-based recommendation engine are not implemented. |
| Developer test stores | Feature appears implemented in current code and tests. | Tracker's pending branch status needs reconciliation against exact branch-only delta. |
| Business verification | Detailed feature requirements and application flow are documented; operational/provider guarantees remain gated. | GST lookup and email/SMS/malware/storage/provider claims require configured external services and launch evidence. |
| Production operations | Partial; code/template foundations implemented locally. | The production Compose template wires Redis/API/worker with health checks; the runner recovers processing jobs, retries bounded failures and dead-letters poison/unknown jobs; production config validation and DB/Redis readiness exist. At-least-once semantics, idempotency, alerts, backups/restore, rollback and deployment evidence remain release gates. |
| Provider integrations | Configuration/foundation only except local code paths. | No verified live Meta/Shopify/Zoho/WATI/Interakt/Zoko/Shiprocket/Unicommerce or payment connection. |
| Public site/AdSense/Render | Public pages and deploy runbook are documented; external setup unverified. | No `render.yaml`; no verified Render/DNS deployment, approved CMP or active AdSense publisher acceptance. |

## Missing requirement and acceptance detail

This audit groups the major unresolved documentation gaps into **14 requirement clusters**. This count is a review taxonomy, not a claim that the product has exactly 14 missing features.

| # | Missing or underspecified requirement | Why it matters / relevant sources |
|---|---|---|
| 1 | A canonical phase/workstream ID, owner, decision log, source revision and status vocabulary across plans. | Local phase numbers collide; current status drift is documented in the conflict table. |
| 2 | Product owner and acceptance owner for business identity, seller teams, external Brand eligibility and cross-workspace roles. | [`MINUTEWAY_NEXT_PHASE_ROADMAP.md`](MINUTEWAY_NEXT_PHASE_ROADMAP.md), [`MINUTEWAY_IMPLEMENTATION_GAP_ANALYSIS.md`](MINUTEWAY_IMPLEMENTATION_GAP_ANALYSIS.md). |
| 3 | Complete privacy lifecycle: consent record semantics, purposes, withdrawal, retention schedule, export/deletion, legal hold and operational proof. | [`MINUTEWAY_USER_INTELLIGENCE_AUDIT.md`](MINUTEWAY_USER_INTELLIGENCE_AUDIT.md), [`SECURITY_PRIVACY_AUDIT.md`](SECURITY_PRIVACY_AUDIT.md), [`BUSINESS_VERIFICATION.md`](BUSINESS_VERIFICATION.md). |
| 4 | Full evidence taxonomy for seller/manual, supplier-signed, buyer-confirmed, carrier-confirmed and payment-provider-confirmed records across status changes and summaries. | [`MINUTEWAY_NEXT_IMPLEMENTATION_PLAN.md`](MINUTEWAY_NEXT_IMPLEMENTATION_PLAN.md), [`PRODUCTION_RELEASE_PLAN.md`](PRODUCTION_RELEASE_PLAN.md), current SEC-01 changes. |
| 5 | Supported PostgreSQL version, historical schema snapshots, backup/restore, upgrade/rollback and production data integrity acceptance. | [`DATABASE_INTEGRITY_AUDIT.md`](DATABASE_INTEGRITY_AUDIT.md), [`PRODUCTION_RELEASE_PLAN.md`](PRODUCTION_RELEASE_PLAN.md). |
| 6 | Durable queue contract: acknowledgement, retries/backoff, poison jobs, dead-letter ownership, idempotency, lag alarms and recovery targets. | [`MWORIGIN_NEXT_AGENT_HANDOVER.md` §D.9](../MWORIGIN_NEXT_AGENT_HANDOVER.md), [`PLATFORM_ARCHITECTURE.md`](PLATFORM_ARCHITECTURE.md). |
| 7 | Deployment topology contract covering exact proxy hops/CIDRs, egress, Redis/worker, readiness, secrets, network exposure and approved hosting path. | [`PRODUCTION_RELEASE_PLAN.md`](PRODUCTION_RELEASE_PLAN.md), [`WEBSITE_ADSENSE_RENDER.md`](WEBSITE_ADSENSE_RENDER.md), deploy docs. |
| 8 | Buyer/seller browser acceptance matrix with measurable roles, responsive sizes, keyboard/focus, screen-reader/error states and cross-tenant cases. | [`PRODUCTION_RELEASE_PLAN.md`](PRODUCTION_RELEASE_PLAN.md), [`MWORIGIN_COMPLETION_TRACKER.md` FLOW-01](../MWORIGIN_COMPLETION_TRACKER.md). |
| 9 | Offer/discount lifecycle: audience eligibility, claim limits, redemption, expiry, abuse/refund/cancellation, disclosure and seller ownership. | [`UNIFIED_COMMERCE_BRAND_CREATOR_GAP_ANALYSIS.md`](UNIFIED_COMMERCE_BRAND_CREATOR_GAP_ANALYSIS.md), Brand/Creator phase 4. |
| 10 | Creator identity/content rules: verification provenance, usage rights, consent withdrawal, age/safety, moderation/takedown, supported playback and public profile fields. | [`UNIFIED_COMMERCE_BRAND_CREATOR_GAP_ANALYSIS.md`](UNIFIED_COMMERCE_BRAND_CREATOR_GAP_ANALYSIS.md), [`MINUTEWAY_BUSINESS_BRAND_COLLABORATION_ARCHITECTURE.md`](MINUTEWAY_BUSINESS_BRAND_COLLABORATION_ARCHITECTURE.md). |
| 11 | Attribution contract: event identities, event-time rules, dedupe, attribution window, first/last touch, metric denominators, confidence labels and deletion behavior. | [`MINUTEWAY_USER_INTELLIGENCE_IMPLEMENTATION.md`](MINUTEWAY_USER_INTELLIGENCE_IMPLEMENTATION.md), [`MINUTEWAY_SPONSORED_ADS_CURRENT_AUDIT.md`](MINUTEWAY_SPONSORED_ADS_CURRENT_AUDIT.md). |
| 12 | Native ad commercial contract: price model, invoice/tax/refund responsibility, invalid traffic, qualified lead, suspension/appeal, revenue attribution and ROAS evidence. | [`MINUTEWAY_ADVERTISING_AUDIT_AND_PLAN.md`](MINUTEWAY_ADVERTISING_AUDIT_AND_PLAN.md), [`MINUTEWAY_SPONSORED_ADS_CURRENT_AUDIT.md`](MINUTEWAY_SPONSORED_ADS_CURRENT_AUDIT.md). |
| 13 | Provider-specific operating contract for each adapter: account/app owner, scopes, sandbox, token rotation, webhook replay, SLOs, support and revocation procedure. | [`MINUTEWAY_NEXT_PHASE_ROADMAP.md` Phase 7](MINUTEWAY_NEXT_PHASE_ROADMAP.md), [`MINUTEWAY_COMPETITOR_COMPARISON_REPORT.md`](MINUTEWAY_COMPETITOR_COMPARISON_REPORT.md). |
| 14 | AI/recommendation acceptance: evaluation set, accuracy/quality thresholds, uncertainty display, bias review, explanation, override, audit and rollback. | [`MINUTEWAY_USER_INTELLIGENCE_AUDIT.md`](MINUTEWAY_USER_INTELLIGENCE_AUDIT.md), [`MINUTEWAY_AI_AGENT_ARCHITECTURE.md`](MINUTEWAY_AI_AGENT_ARCHITECTURE.md). |

## Implemented capabilities missing from a unified phase map

These features are described in individual requirements/architecture documents and appear in current code, but are not cleanly assigned an owner, phase ID and cross-project acceptance row in the older roadmaps:

- Business verification and seller onboarding (`BUSINESS_VERIFICATION.md`).
- Developer Test Store lifecycle/rate limits (`DEVELOPER_TEST_STORES.md`).
- Central order tracking, complaint evidence, invoices, photos, inventory movements and handoff (`MINUTEWAY_CENTRAL_ORDER_ARCHITECTURE.md`, `AGENTS.md`).
- Admin Customer CRM and the seller CRM as separate scopes (`MINUTEWAY_CUSTOMER_CRM_IMPLEMENTATION.md`, `MINUTEWAY_CRM_CUSTOMER_360_ARCHITECTURE.md`).
- Current public seller/proof protections and webhook/rate-limit controls (newer security updates).
- Seller/customer role separation, website buyer accounts, visitor measures and app extension behavior (`AGENTS.md`).

This is a **traceability gap**, not evidence that those features are undocumented. Their own feature guides exist; the gap is the absence of one current phase/status/acceptance index.

## Recommended documentation-only resolution

1. Use the new master map as a crosswalk; do not renumber or rewrite original plans.
2. Label superseded snapshots with date, source SHA and replacement link; retain their historical findings.
3. Maintain one canonical status row per workstream in the completion tracker, and link it from every current roadmap.
4. Update only documentation after owners approve policy decisions; do not turn proposals into requirements by implication.
5. Record local tests, browser tests, PostgreSQL, staging, production and provider acceptance as separate evidence classes.

## Audit totals

- Documentation documents discovered: **47**.
- Documents containing phase/roadmap/milestone/pending implementation content: **25**.
- Documents with structured phase/step sequences: **15**.
- Source-local phase/step entries across those sequences: **100**.
- Material conflict clusters: **13**.
- Missing/underspecified requirement clusters: **14**.
- Current implementation: **mixed** — core marketplace/commerce/CRM/security foundations are implemented locally; Brand/Creator and ads remain partial; unified analytics, canonical offer redemption, broad provider integrations and production operations remain incomplete or externally blocked.
