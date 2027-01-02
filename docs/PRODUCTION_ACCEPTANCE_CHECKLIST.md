# MWOrigin production acceptance checklist

This checklist separates repository-level verification from external account and production-infrastructure evidence. Do not mark a section passed based only on mocked tests.

## Automated CI

- [ ] Exact PR head SHA has a green backend test job.
- [ ] Alembic upgrade, `alembic check`, downgrade to the supported baseline, and re-upgrade pass on SQLite.
- [ ] The same migration sequence passes on PostgreSQL 16.
- [ ] Frontend tests, TypeScript type-check and production build pass.
- [ ] Browser E2E runs against an isolated staging deployment and records screenshots/traces for checkout, order tracking, seller CRM and courier status.
- [ ] Security checks pass for dependency vulnerabilities, secret scanning, tenant isolation and webhook replay.

## Provider acceptance

### Razorpay
- [ ] Use a sandbox merchant account and test keys.
- [ ] Complete customer checkout and verify the browser callback does not mark the order paid.
- [ ] Verify signed `payment.captured` reconciles exactly once; replay, bad signature, amount mismatch, currency mismatch and wrong provider-order ID are rejected.
- [ ] Request a full refund; order remains `refund_pending` until a signed `refund.processed` callback is received.
- [ ] Verify duplicate refund callbacks are idempotent and a late capture cannot reverse a refund.

### WhatsApp Cloud API
- [ ] Complete Meta business and phone-number verification, configure app subscriptions and verify the webhook challenge.
- [ ] Verify phone registration and list approved templates through the seller verification endpoint.
- [ ] Test opt-in and template sending, inbound messages, seller assignment, replies inside the service window, template-only messaging outside it, and sent/delivered/read/failed callbacks.
- [ ] Confirm tokens are encrypted at rest and never returned or logged.

### Shiprocket and Delhivery
- [ ] Configure seller-specific Shiprocket credentials and pickup location; verify invalid credentials fail without exposing secrets.
- [ ] Test booking, AWB/waybill, label retrieval, full reverse pickup creation, tracking and carrier callbacks with real provider test shipments. The branch exposes seller endpoints for full-order reverse pickup and label retrieval; partial returns still need an explicit RMA/quantity workflow.
- [ ] Validate Delhivery callback signing against the exact webhook signature format enabled for the account before enabling automatic updates.
- [ ] Verify prepaid orders cannot be shipped before capture and COD amount matches the order.

## GST and invoice review

- [ ] Validate seller GSTIN, state, place-of-supply and recipient details.
- [ ] Verify HSN/SAC classification and the applicable GST rate for each SKU with an authorised GST professional/source. GST Portal HSN/SAC lookup is an interactive portal workflow (search and captcha/download), not an anonymous public rate API; do not scrape it or infer tax rates from product descriptions.
- [ ] Verify taxable value, CGST/SGST/IGST, freight treatment, rounding, invoice series, statutory declarations and credit-note reporting.
- [ ] Confirm whether e-invoice IRN/QR and e-way bill obligations apply to the seller and transaction.
- [ ] Test credit notes, partial/full credits, cumulative credit limits and the corresponding GST reporting workflow.

## Security and recovery

- [ ] Verify seller-tenant isolation for orders, CRM conversations, provider connections, webhook events, credit notes and documents.
- [ ] Verify all provider callbacks reject invalid signatures, enforce event idempotency and avoid logging raw secrets or personal data.
- [ ] Rotate provider credentials and `BUSINESS_DATA_ENCRYPTION_KEY` using the documented key-rotation procedure; prove old encrypted credentials are either migrated or deliberately invalidated.
- [ ] Run `bash scripts/backup_restore_drill.sh` with a source PostgreSQL database and a separate empty restore target.
- [ ] Confirm restore integrity, row counts, Alembic version, object storage recovery, encryption-key recovery and measured RPO/RTO.
- [ ] Attach signed evidence and timestamps to the release record before production approval.

## Backup/restore drill

The script creates a custom-format PostgreSQL dump, encrypts it with GPG AES-256, refuses to restore into a non-empty target, restores to a separate database and performs a basic SQL health check. It does not provision the target database, back up object storage, or escrow the encryption key. Store the GPG passphrase and application encryption keys separately in the organisation's secret manager. Never use a production database as the restore target.


## Live account setup — never commit secrets

Configure credentials in the deployment platform's secret store, not in Git or chat transcripts. The current Render API service must first be pointed at the intended `mwkrishnaa5/mworigin5` backend branch/repository in a reviewed deployment change; the connected service was observed pointing at the older `mwkrishnaa3/mworigin4` repository. Do not run provider acceptance against that old API build.

Required live setup:
- Razorpay: `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`; configure the public webhook URL and subscribe to capture/refund processed/refund failed/refund cancelled events.
- WhatsApp Cloud API: seller must enter their own Phone Number ID and access token in the seller integration screen; configure `META_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_GRAPH_VERSION`, app webhook subscriptions and approved template names/languages. Complete Meta Business Verification and phone registration in Meta Business Suite; software cannot approve the business or templates.
- Shiprocket: seller-specific account credentials and exact registered pickup location; verify the account can book, track and create return pickups.
- Delhivery: `DELHIVERY_API_TOKEN`, account-approved API base URL, registered pickup/return warehouse and reverse-pickup entitlement; use the provider staging URL/token before production.
- Encryption: `BUSINESS_DATA_ENCRYPTION_KEY` must be a valid Fernet key and backed up separately from the database.
- GST: configure a contracted GSP/IRP integration using `GST_PROVIDER_URL` and `GST_PROVIDER_API_KEY` only after receiving that provider's API specification, credentials and sandbox. The generic GST provider settings are not enough to infer a compatible API contract.

## What the current CI does not prove

A green CI run proves repository tests and migration execution on its configured SQLite/PostgreSQL test databases. It does not prove that the connected Render API is running this branch, that live provider credentials are valid, that Meta has approved a template, that a courier has accepted a shipment, or that a backup can be restored with production keys. Capture provider request IDs, webhook event IDs, staging browser traces and restore-drill evidence separately.
