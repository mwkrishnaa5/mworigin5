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
- [ ] Test booking, AWB/waybill, label retrieval where supported, tracking, returns and carrier callbacks with real provider test shipments.
- [ ] Validate Delhivery callback signing against the exact webhook signature format enabled for the account before enabling automatic updates.
- [ ] Verify prepaid orders cannot be shipped before capture and COD amount matches the order.

## GST and invoice review

- [ ] Validate seller GSTIN, state, place-of-supply and recipient details.
- [ ] Verify HSN/SAC classification and the applicable GST rate for each SKU with an authorised GST professional/source.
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
