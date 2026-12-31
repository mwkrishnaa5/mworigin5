# MWOrigin Documentation Inventory

**Audit date:** 2026-12-31
**Scope:** Repository files that document product scope, architecture, requirements, implementation, plans, milestones, operations, security, integrations, deployment, or verification. The initial inventory preserved originals; follow-on implementation updates dated 2026-12-31 added status notes to the README, tracker, handover, database audit and release plan.

## Discovery results

- **47 documentation documents:** 45 Markdown files and two documentation-style HTML files.
- **52 files matched the broad documentation/text extension scan:** the 47 documents above, plus the frontend HTML shell, two dependency manifests, and two crawler/advertising text directives.
- **No** PDF, DOC, DOCX, RST, AsciiDoc, RTF, or ODT files were found.
- No `render.yaml` exists. Render readiness is discussed in `WEBSITE_ADSENSE_RENDER.md`; that file explicitly describes a proposed layout, not a configured deployment.
- Generated `.git`, Python virtual-environment, pytest-cache, Node dependency, and build-output files were excluded.

The 45 Markdown documents comprise 7 root files, 1 deployment README, and 37 files in `docs/`. Links below are repository-relative.

## Root and deployment documents

| Document | Subject and audit role | Phase/plan content and status notes |
|---|---|---|
| [`AGENTS.md`](../AGENTS.md) | Repository/product conventions, security and data boundaries, implemented workflows, local runtime notes. | No numbered phase plan. Treat as current implementation constraints, not a complete roadmap. |
| [`MWORIGIN_COMPLETE_DEFECT_INVENTORY.md`](../MWORIGIN_COMPLETE_DEFECT_INVENTORY.md) | Prioritized P0–P3 defect and gap inventory. | Milestone/priority list, not a phase sequence. Its SEC-01 row was updated in this audit's existing worktree to reflect local evidence-provenance changes. |
| [`MWORIGIN_COMPLETION_TRACKER.md`](../MWORIGIN_COMPLETION_TRACKER.md) | Task IDs, priorities, statuses, next actions, latest reported verification. | Phase and workstream milestones. Its SEC-01 status is newer than the unchanged main handover's SEC-01 section. |
| [`MWORIGIN_NEXT_AGENT_HANDOVER.md`](../MWORIGIN_NEXT_AGENT_HANDOVER.md) | Latest detailed architecture, verified work, module statuses, prioritized pending work, environment and restart instructions. | Sections C–G preserve the 2026-12-26 baseline; a 2026-12-31 update at the top now corrects repository, migration and SEC-01 status. |
| [`PROJECT_HANDOVER.md`](../PROJECT_HANDOVER.md) | Historical product, setup, deployment, implemented features and next-step handover. | Explicitly superseded by the next-agent handover. Its migration head and status statements are stale. |
| [`README.md`](../README.md) | Product boundary, features, architecture, setup, API/data overview and limitations. | No formal phase list. Its 2026-12-31 update now points current status readers to the tracker and current handover; `PROJECT_HANDOVER.md` is marked historical. |
| [`Readme.md`](../Readme.md) | One-line compatibility/redirect note. | No independent phase or requirement content. |
| [`deploy/README.md`](../deploy/README.md) | VPS/Compose deployment steps and proxy/network configuration. | Deployment checklist, not a development phase plan; use with the current release gates and deployment template. |

## `docs/` documents

### Architecture and product contracts

| Document | Subject and relevant sections | Phase content / current audit interpretation |
|---|---|---|
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | Product boundary, runtime, per-seller enquiries, quotation lifecycle, seller websites, trust, apps, webhooks, money and security. | Mostly current architectural contract; no numbered roadmap. Marketplace is enquiry-first; payments/fulfilment remain seller-owned. |
| [`PLATFORM_ARCHITECTURE.md`](PLATFORM_ARCHITECTURE.md) | Verified current architecture and target production topology, canonical records, security, operations. | Target requirements, not implementation phases. Several target operational controls remain pending. |
| [`MINUTEWAY_REFERENCE_ARCHITECTURE.md`](MINUTEWAY_REFERENCE_ARCHITECTURE.md) | Domain boundaries and reuse rules for identity, product, CRM, commerce, trust and marketing. | No numbered implementation phases. Its 2026-12-31 update now aligns the marketplace boundary with enquiry-only discovery and seller/supplier-owned checkout. |
| [`MINUTEWAY_CENTRAL_ORDER_ARCHITECTURE.md`](MINUTEWAY_CENTRAL_ORDER_ARCHITECTURE.md) | Canonical order sources, attribution, payment/tracking boundaries and remaining controls. | Requirements and gaps, not phased. Proposed channel source values are not all implemented or approved order producers. |
| [`MINUTEWAY_CHANNEL_ADAPTER_ARCHITECTURE.md`](MINUTEWAY_CHANNEL_ADAPTER_ARCHITECTURE.md) | Implemented channel foundations, capability states and future provider adapter contract. | No phases. OAuth, signed webhooks, idempotency, rate limits and provider status are requirements for future adapters. |
| [`MINUTEWAY_AI_AGENT_ARCHITECTURE.md`](MINUTEWAY_AI_AGENT_ARCHITECTURE.md) | Existing seller assistant and boundaries for future agents. | No phases. Current assistant is read-only and source-bounded; other agents are future work. |
| [`MINUTEWAY_CRM_CUSTOMER_360_ARCHITECTURE.md`](MINUTEWAY_CRM_CUSTOMER_360_ARCHITECTURE.md) | Canonical customer sources, seller-scoped identity matching, lead pipeline, follow-ups and API routes. | Requirements/status, not a phased plan. Follow-up delivery, team routing and several channel integrations remain unavailable. |
| [`MINUTEWAY_BUSINESS_BRAND_COLLABORATION_ARCHITECTURE.md`](MINUTEWAY_BUSINESS_BRAND_COLLABORATION_ARCHITECTURE.md) | End-to-end Seller/Brand/Creator architecture, data/API/UI, security, test criteria and phased execution. | Formal phases 1–7 plus production, Meta and measurement work items 8–10 in §15; see the master map. Implementation/status content is dated and overlaps the unified gap analysis and progress report. |
| [`BRAND_STUDIO.md`](BRAND_STUDIO.md) | Brand routes and available/unavailable product areas. | No phases. Useful for separating functional campaign foundation from placeholder ads, media, billing and integration pages. |

### Audits, security, data and database

| Document | Subject and relevant sections | Phase content / current audit interpretation |
|---|---|---|
| [`MINUTEWAY_CURRENT_STATE_AUDIT.md`](MINUTEWAY_CURRENT_STATE_AUDIT.md) | Prior code/security/schema baseline, ads, reuse map, external checkout and audit findings. | Historical remediation sequence; §202 lists documentation caveats. Its “next task” SSRF recommendation is already locally implemented according to newer tracker/handover evidence. |
| [`SECURITY_PRIVACY_AUDIT.md`](SECURITY_PRIVACY_AUDIT.md) | Security/privacy findings, controls, privacy rules and remediation update. | Includes a Phase 1 update, not a full phase plan. Baseline findings and later update must be read together; some required deployment/privacy work remains. |
| [`PRODUCTION_READINESS_AUDIT.md`](PRODUCTION_READINESS_AUDIT.md) | Release posture, blockers, evidence, AdSense boundary and recommended sequence. | Dated audit with a later follow-up; several baseline findings are resolved locally. Not proof of deployment readiness. |
| [`DATABASE_INTEGRITY_AUDIT.md`](DATABASE_INTEGRITY_AUDIT.md) | Migration graph, drift inventory and safe validation matrix. | Top-level 2026-12-31 update reports `bizverify002` as the current clean SQLite head; the 2026-12-26 update and historical body are preserved as dated history. |
| [`MINUTEWAY_SECURITY_AND_PERMISSIONS.md`](MINUTEWAY_SECURITY_AND_PERMISSIONS.md) | Existing permissions/security controls and remaining production work. | Short control summary, not a phase plan; less detailed than `SECURITY_PRIVACY_AUDIT.md`. |
| [`BUSINESS_VERIFICATION.md`](BUSINESS_VERIFICATION.md) | Seller verification, consent, GST provider boundary, OTP, private documents, APIs and launch checklist. | Product/technical requirements rather than a numbered roadmap. Provider, malware scanning, key management, retention and production checks have external dependencies. |
| [`MINUTEWAY_DUPLICATE_ARCHITECTURE_AUDIT.md`](MINUTEWAY_DUPLICATE_ARCHITECTURE_AUDIT.md) | Canonical-vs-overlapping data models and consolidation guardrails. | No phases. Contains an older schema-drift snapshot, superseded by `DATABASE_INTEGRITY_AUDIT.md`'s current addendum. |
| [`MINUTEWAY_IMPLEMENTATION_VERIFICATION_REPORT.md`](MINUTEWAY_IMPLEMENTATION_VERIFICATION_REPORT.md) | Prior feature-by-feature UI/API/DB/test evidence. | Historical verification report. Its audit date, migration head, test counts and feature statuses must not be presented as current. |

### Product plans, gaps and implementation status

| Document | Subject and relevant sections | Phase content / current audit interpretation |
|---|---|---|
| [`MINUTEWAY_IMPLEMENTATION_ROADMAP.md`](MINUTEWAY_IMPLEMENTATION_ROADMAP.md) | Initial reference architecture, unified seller workspace and CRM foundation. | Phases 0–2 plus unnumbered later scope. Historical: CRM foundations now exist, but the later-phase wishlist is not a current approved roadmap. |
| [`MINUTEWAY_NEXT_PHASE_ROADMAP.md`](MINUTEWAY_NEXT_PHASE_ROADMAP.md) | Proposed sequence covering schema, business identity, buyer/seller workspaces, relationship 360, commerce, adapters, trust, AI and release. | Phases 0–10. A broad, dated proposal; dependencies and feature scope overlap later plans and should be mapped rather than treated as additional independent global phases. |
| [`MINUTEWAY_IMPLEMENTATION_PROGRESS.md`](MINUTEWAY_IMPLEMENTATION_PROGRESS.md) | Brand/Creator progress, tests, continuation notes, website/AdSense and remaining roadmap. | Phase 2–3 status plus phases 1–7. Many claims are historical snapshots; migration/test numbers do not match the newest handover. |
| [`UNIFIED_COMMERCE_BRAND_CREATOR_GAP_ANALYSIS.md`](UNIFIED_COMMERCE_BRAND_CREATOR_GAP_ANALYSIS.md) | Detailed Brand/Creator requirements, current coverage, acceptance gaps and prerequisites. | Phases 1–7 and stage-by-stage status. Valuable requirement source; prior worktree paths, migration IDs and test counts are stale. |
| [`INSTASTORYGO_MINUTEWAY_INTEGRATION_PLAN.md`](INSTASTORYGO_MINUTEWAY_INTEGRATION_PLAN.md) | Integration boundary, security, provider patterns, Brand/Creator workflow and tests. | Phases/items 1–9; phases 8–9 are production/Meta gates rather than equivalent product phases. Provider references are not live integration evidence. |
| [`MINUTEWAY_NEXT_IMPLEMENTATION_PLAN.md`](MINUTEWAY_NEXT_IMPLEMENTATION_PLAN.md) | Security-first sequence covering environment decisions, SSRF, private proofs, evidence/schema and expansion. | Phases 0–4. The plan's first SSRF work is done locally per newer tracker, but deployment egress/configuration remains pending. |
| [`PRODUCTION_RELEASE_PLAN.md`](PRODUCTION_RELEASE_PLAN.md) | Gated release sequence and test/production acceptance matrix. | Phases 0–5. Best release-gate source, but its Phase 3 “evidence pending” status predates the current local SEC-01 change. |
| [`MINUTEWAY_IMPLEMENTATION_GAP_ANALYSIS.md`](MINUTEWAY_IMPLEMENTATION_GAP_ANALYSIS.md) | Existing capabilities and priority gaps across identity, CRM, integrations, commerce, trust and AI. | Priority 0–5, not numbered phases. Dated baseline includes public-data/schema items later resolved and should be reconciled against the current tracker. |
| [`FEATURE_GAP_MATRIX.md`](FEATURE_GAP_MATRIX.md) | Feature status matrix across commerce, Brand/Creator, ads, analytics, security and operations. | Recommended 1–5 sequence and a newer status banner, but individual rows preserve earlier unresolved statements. Treat as historical matrix plus update, not internally consistent current status. |

### CRM, advertising, integrations and launch

| Document | Subject and relevant sections | Phase content / current audit interpretation |
|---|---|---|
| [`MINUTEWAY_CUSTOMER_CRM_AUDIT.md`](MINUTEWAY_CUSTOMER_CRM_AUDIT.md) | Pre-implementation Admin CRM gap and reuse map. | Six-step phased delivery in §Planned phased delivery; its implementation result links to the later report. |
| [`MINUTEWAY_CUSTOMER_CRM_IMPLEMENTATION.md`](MINUTEWAY_CUSTOMER_CRM_IMPLEMENTATION.md) | Delivered Admin CRM, migrations, routes, tests, privacy and remaining work. | Phase 1 and Phase 1B continuation. Useful as delivered scope, but migration/test snapshots are old. |
| [`MINUTEWAY_CUSTOMER_CRM_MIGRATION_VERIFICATION.md`](MINUTEWAY_CUSTOMER_CRM_MIGRATION_VERIFICATION.md) | CRM migration graph, historical drift and verification evidence. | Phase 1B verification. Current head and schema conclusions are superseded by its Dec 26 update in `DATABASE_INTEGRITY_AUDIT.md`. |
| [`MINUTEWAY_USER_INTELLIGENCE_AUDIT.md`](MINUTEWAY_USER_INTELLIGENCE_AUDIT.md) | Existing activity sources, privacy constraints and a six-phase analytics roadmap. | Phase 1 means Admin CRM here; phases 2–6 are consent, attribution, analytics, recommendations and ownership. This numbering differs from the implementation document. |
| [`MINUTEWAY_USER_INTELLIGENCE_IMPLEMENTATION.md`](MINUTEWAY_USER_INTELLIGENCE_IMPLEMENTATION.md) | Delivered Customer CRM boundary and future consent/analytics requirements. | Seven “phased next steps”; step 1 is consent, not the audit's Phase 1 CRM. These are a separate post-CRM sequence. |
| [`MINUTEWAY_ADVERTISING_AUDIT_AND_PLAN.md`](MINUTEWAY_ADVERTISING_AUDIT_AND_PLAN.md) | Historical native-ads architecture, placements, APIs, billing and tests. | Phases 0–8. Explicitly superseded by the current sponsored-ads audit; do not use its “no engine” baseline as current. |
| [`MINUTEWAY_SPONSORED_ADS_CURRENT_AUDIT.md`](MINUTEWAY_SPONSORED_ADS_CURRENT_AUDIT.md) | Re-audited native sponsored ads, current capabilities and phased plan. | Phases 0–8 with dependencies/tests. Best native ads source; billing, fraud, attribution quality and expanded inventory remain partial. |
| [`WEBSITE_ADSENSE_RENDER.md`](WEBSITE_ADSENSE_RENDER.md) | Public site/SEO, AdSense policy prerequisites and proposed Render configuration. | Launch checklist, not phases. States there is no Render Blueprint/service file. Publisher/CMP/production status needs reconciliation with the progress report's disabled-by-default gate. |
| [`MINUTEWAY_COMPETITOR_COMPARISON_REPORT.md`](MINUTEWAY_COMPETITOR_COMPARISON_REPORT.md) | Public competitor/provider pattern comparison and integration gaps. | No phase plan. Reference research, not product requirements or live integration evidence. |
| [`MINUTEWAY_COMPETITOR_TECHNICAL_REFERENCE.md`](MINUTEWAY_COMPETITOR_TECHNICAL_REFERENCE.md) | Short technical patterns for Meta, Shopify, CRM, messaging and shipping. | No phase plan. Secondary reference; revalidate provider docs before implementation. |
| [`DEVELOPER_TEST_STORES.md`](DEVELOPER_TEST_STORES.md) | Credential lifecycle, isolation, rate limiting and developer controls for test stores. | Requirements/operating guide, not a phase plan. The feature exists in current backend/frontend/tests despite the handover tracker describing review of an unmerged branch. |

## Non-document files found by the broad format scan

| Files | Classification |
|---|---|
| `frontend/public/function-inventory.html`, `frontend/public/preview.html` | Two documentation-style/static product inventory artifacts. The function inventory describes counts from uploaded source archives, and the preview is a mock; neither is authoritative current-code evidence. |
| `frontend/index.html` | Application HTML shell, not project documentation. |
| `backend/requirements.txt`, `backend/requirements-dev.txt` | Dependency manifests, not documentation. |
| `frontend/public/ads.txt`, `frontend/public/robots.txt` | Publisher/crawler directives, not implementation documentation. |

## Phase-bearing document index

Fifteen documents contain a structured numbered phase/step sequence. Together they contain **100 source phase/step entries**, counted within each source document and therefore including duplicated phase numbering across plans:

1. `MINUTEWAY_IMPLEMENTATION_ROADMAP.md` — phases 0–2.
2. `MINUTEWAY_NEXT_PHASE_ROADMAP.md` — phases 0–10.
3. `MINUTEWAY_BUSINESS_BRAND_COLLABORATION_ARCHITECTURE.md` — phases/items 1–10.
4. `UNIFIED_COMMERCE_BRAND_CREATOR_GAP_ANALYSIS.md` — phases 1–7.
5. `INSTASTORYGO_MINUTEWAY_INTEGRATION_PLAN.md` — phases/items 1–9.
6. `MINUTEWAY_NEXT_IMPLEMENTATION_PLAN.md` — phases 0–4.
7. `PRODUCTION_RELEASE_PLAN.md` — phases 0–5.
8. `MINUTEWAY_SPONSORED_ADS_CURRENT_AUDIT.md` — phases 0–8.
9. `MINUTEWAY_ADVERTISING_AUDIT_AND_PLAN.md` — phases 0–8.
10. `MINUTEWAY_USER_INTELLIGENCE_AUDIT.md` — phases 1–6.
11. `MINUTEWAY_USER_INTELLIGENCE_IMPLEMENTATION.md` — seven phased next steps.
12. `MINUTEWAY_CUSTOMER_CRM_AUDIT.md` — six phased delivery steps.
13. `MINUTEWAY_CUSTOMER_CRM_IMPLEMENTATION.md` — Phase 1 and Phase 1B.
14. `MINUTEWAY_CUSTOMER_CRM_MIGRATION_VERIFICATION.md` — Phase 1B verification.
15. `MINUTEWAY_IMPLEMENTATION_PROGRESS.md` — Phase 2, Phase 3 and phases 1–7 status table.

Additional reports include phase references, priority sequences or pending-work milestones without defining a separate numbered phase sequence. See [`MASTER_IMPLEMENTATION_PHASES.md`](MASTER_IMPLEMENTATION_PHASES.md) for the cross-document map and [`IMPLEMENTATION_GAP_ANALYSIS.md`](IMPLEMENTATION_GAP_ANALYSIS.md) for conflicts and missing acceptance detail.
