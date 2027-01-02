# Connected Shop Commerce — implementation audit

Branch: `feat/connected-shop-payment-links`

This change extends the existing seller website, enquiry, order, UPI and tracking modules. It does not create duplicate seller, product, order or customer identities.

## End-to-end flow now covered by code

1. Seller publishes the existing MWOrigin storefront and configures the seller's UPI ID.
2. Seller downloads a printable SVG Shop QR from Seller → Website. The QR opens the published storefront.
3. Customer browses the storefront and can use the existing WhatsApp contact and browser-persistent shop cart.
4. For an existing MWOrigin enquiry, the seller can create a single-use checkout handoff (24-hour expiry) and open a pre-filled WhatsApp message to send the link.
5. Customer opens the storefront checkout, reviews the current catalogue prices and delivery details, and creates an order.
6. Seller can generate a UPI payment link from the order. The link opens the existing public order page, which presents a UPI intent that can be opened by PhonePe or another installed UPI app.
7. Customer submits the UPI transaction reference on the order page. Seller checks their own UPI/bank account and confirms the payment in Seller Orders.
8. The public invoice endpoint is available only after the seller marks payment received (including COD after delivery and seller reconciliation). The seller can open a pre-filled WhatsApp message containing the order tracking page, where the invoice and live order status are available.
9. Seller continues to update packing, courier, tracking number and tracking URL through the existing order workflow.

## Files changed

- `backend/app/api/v1/seller_website.py`: authenticated printable SVG shop QR endpoint.
- `backend/app/api/v1/seller_enquiries.py`: seller-initiated, expiring enquiry checkout handoff.
- `backend/app/api/v1/seller_commerce.py`: seller-generated UPI payment-link action on an existing order.
- `backend/app/api/v1/commerce_public.py`: customer invoice access gated until payment/COD delivery confirmation.
- `frontend/src/pages/seller/Website.tsx`: shop QR preview and download.
- `frontend/src/pages/seller/EnquiryDetail.tsx`: create and send enquiry checkout link through WhatsApp.
- `frontend/src/pages/seller/Orders.tsx`: generate/share UPI link and share invoice/tracking after payment confirmation.
- `frontend/src/pages/customer/SiteOrderTracking.tsx`: PhonePe/UPI payment action, UPI transaction reference and paid-invoice visibility.
- Tests added/updated in `backend/tests/test_seller_website.py`, `backend/tests/test_enquiries.py` and `backend/tests/test_commerce.py`.

## QR scan instrumentation added in the follow-up

- Seller-scoped product QR endpoint: `GET /api/v1/seller/website/products/{product_id}/qr.svg`.
- Seller-scoped rack QR endpoint: `GET /api/v1/seller/website/racks/{rack_code}/qr.svg`.
- Storefront QR visits are recorded as `rack_scan` or `product_scan` events, with a seller-owned product check for product scans.
- Seller rack scan report: `GET /api/v1/seller/website/analytics/racks?days=30`; it reports scans and unique visitors for the seller's own published website.
- Seller Website exposes rack QR download, scan counts, and QR-attributed order value by rack and product.
- Checkout records the latest matching rack/product scan for the same visitor when the scan occurred within the preceding 30 days. This is an attribution heuristic, not proof of causality; shared devices, visitor-ID resets and multiple scans can affect attribution.
- Seller endpoint: `GET /api/v1/seller/website/analytics/qr-sales?days=30`. It reports attributed order counts and order value grouped by rack/product. Cancelled and returned orders are excluded. Order value is not proof of payment or recognised revenue.
- Product QR links identify the product and record scans; product deep-link display and product scan-to-sale analytics are now included in the seller QR analytics response.

## Important boundaries — do not overstate readiness

- **UPI is direct seller-to-customer payment, not a payment gateway.** The generated UPI intent opens PhonePe/another UPI app. The customer enters the UTR/reference; the seller must independently reconcile the transaction and confirm it. A submitted reference is not proof of payment. There is no PhonePe/Razorpay webhook or automatic payment capture in this change.
- WhatsApp actions open a pre-filled `wa.me` message. The seller must press Send. WhatsApp Cloud API automated sending is not implemented.
- Storefront carts now sync to the server, keyed by a random guest cart token and merged into the signed-in customer account cart. Browser local storage remains an offline fallback. Guest carts can be resumed on another device only if the guest token is carried over; signed-in customer carts are account-synchronised.
- Catalogue enquiry handoff links use current published catalogue prices. A separate fixed-quotation checkout link is now available for a valid seller quotation; it binds the quoted line prices, GST/tax and freight to the order snapshot and rejects changed quantities, expired quotes and unavailable products.
- Existing courier name, AWB/tracking number and tracking URL are seller-entered. Automatic courier booking and carrier webhooks still require carrier integrations and credentials.
- Shop, rack and product QR identities and scan-to-order attribution are implemented in this branch. Geofenced 100m experiences are not implemented. Attribution is not payment verification.
- The QR endpoint selects the request origin only when it matches configured CORS origins; otherwise it uses the configured HTTPS frontend origin. Confirm the production CORS list contains the canonical MWOrigin domain before printing stickers.

## Verification status

Earlier GitHub Actions CI run **#34** on head `525ac41f98721db19b15680bc67fdc3c33a6fe7d` passed:

- Backend: **144 passed**, one Starlette/httpx deprecation warning.
- SQLite migration upgrade, `alembic check`, downgrade to `bizverify002`, and re-upgrade: passed.
- PostgreSQL 16 migration upgrade, `alembic check`, downgrade to `bizverify002`, and re-upgrade: passed.
- Frontend tests, TypeScript type-check and production build: passed.

CI validates code and migration compatibility, not live provider credentials, production Render environment variables, real PhonePe settlement, WhatsApp Cloud API or carrier webhooks. Do not claim those external integrations are live until configured and tested in staging.

## Required follow-up for full production automation

1. Complete quotation checkout concurrency/expiry acceptance tests and confirm GST invoice/legal invoice requirements for seller-issued quotations.
2. Complete cart concurrency/race testing and stale-cart cleanup; server persistence and guest-to-account migration are implemented.
3. Integrate an authorized payment provider / merchant setup with signed webhook verification, replay protection, idempotency and settlement reconciliation before claiming automatic payment verification.
4. Integrate WhatsApp Cloud API with opt-in/template rules, delivery status and failure handling if automatic messages are required.
5. Integrate courier APIs/webhooks and test tracking event authenticity, shipment creation, cancellation and return flows.
6. Add geofenced 100m experiences only with explicit location permission and privacy/retention controls.
7. Complete CRM customer/order timeline and browser acceptance coverage.
8. Run full CI and browser acceptance tests against a staging deployment before production rollout.


## Latest QR attribution follow-up — 2027-01-02

- Added same-visitor QR scan attribution to order records in `backend/app/services/commerce.py`.
- Added seller QR order analytics grouped by rack and product in `backend/app/api/v1/seller_website.py`.
- Added regression tests for rack and product scan → order attribution and analytics in `backend/tests/test_commerce.py`.
- Added rack/product attributed order-value tables to Seller → Website in `frontend/src/pages/seller/Website.tsx`.
- The commits after the earlier CI #34 result have not yet returned a verifiable GitHub Actions run. Treat these changes as CI-pending until the latest head SHA has green checks.


## Seller CRM follow-up — 2027-01-02

- Added `GET /api/v1/seller/crm/customers/{customer_id}/timeline`, returning a chronological, seller-tenant-scoped feed of matching enquiries, quotations, orders and follow-ups.
- Added a Timeline action and activity panel in Seller → CRM → Customers & Leads.
- Added a regression test covering enquiry/quotation history and cross-seller denial.
- This timeline does not yet merge ambiguous duplicate identities across different phone/email values or ingest WhatsApp Cloud API conversations. Those remain separate work.
- Latest CRM and QR analytics changes require a green CI run before acceptance.


## Persistent cart follow-up — 2027-01-02

- Added `site_carts` persistence with website/seller ownership, hashed guest/account cart identity, expiry and JSON line snapshots.
- Added public GET/PUT/DELETE cart endpoints. Product IDs are validated against the published seller's active catalogue; invalid products and quantities are rejected.
- Guest cart identity is hashed before storage. When a customer signs in, their guest cart can be adopted into their account cart; the account cart is then shared across devices.
- Updated the storefront cart hook to hydrate from the API, debounce server writes, and retain local storage as an offline fallback.
- Added regression coverage for guest persistence and guest-to-account adoption.
- Cart concurrency, multi-tab race behavior and expiry cleanup still require test/operational validation.


## Fixed quotation checkout follow-up — 2027-01-02

- Added a quotation-bound checkout handoff endpoint under the seller enquiry API.
- Checkout now loads quotation line snapshots rather than current catalogue prices, and rejects stale/expired quotations, changed quantities, unavailable products and inconsistent line totals.
- Orders persist the quotation ID and tax snapshot; subtotal, tax/GST and freight are included in the order total and invoice.
- Seller Enquiry Detail now offers a separate Fixed quotation checkout action, while retaining the existing catalogue checkout action.
- Customer checkout displays the locked quotation subtotal, tax and freight.
- Added a regression test covering negotiated line price, tax, freight and resulting order snapshot.
- Latest migration and code changes are not yet CI-verified. Production tax-invoice compliance and seller GST configuration still require review.


## Provider integration implementation — 2027-01-02

The current branch now contains provider-facing code in addition to the original manual UPI workflow:

- Razorpay: seller-owned payment-order creation, signed raw-body webhook verification, durable provider-event ledger with unique provider event IDs, captured-amount/currency/order matching, duplicate callback handling, and full-refund request flow. Payment is marked paid only after a valid captured callback. Refund API calls require a captured Razorpay payment.
- WhatsApp Cloud API: per-seller phone-number ID and access token configuration; access tokens are encrypted using `BUSINESS_DATA_ENCRYPTION_KEY` and never returned by the connection API. Sellers can send an approved template to the order customer. Signed Meta callbacks persist sent/delivered/read/failed status events; order-linked events are surfaced in the CRM customer timeline.
- Shiprocket: server-side authentication, shipment creation, AWB assignment, tracking refresh and return pickup request endpoints. Provider shipment/return references are stored on the order. Shiprocket account pickup-location, package dimensions/weight, COD mapping and live provider response behavior must be checked against the seller's actual account configuration before production use.
- GST invoice: seller GSTIN and place of supply are shown; entered tax is displayed as CGST/SGST for same-state supply and IGST for inter-state supply. The tax amount is still sourced from the seller quotation/order snapshot; the system does not infer HSN/SAC or tax rates and must not be treated as a substitute for a GST professional's invoice compliance review.
- Stock: checkout now uses a conditional database stock decrement so concurrent orders cannot both consume the same remaining quantity.

### Provider environment variables

- Razorpay: `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`.
- WhatsApp: seller-specific encrypted credentials are entered through the seller connection API; configure `BUSINESS_DATA_ENCRYPTION_KEY`, `META_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN` and `WHATSAPP_GRAPH_VERSION`. The selected template must be approved by Meta and recipients must have opted in.
- Shiprocket: `SHIPROCKET_EMAIL`, `SHIPROCKET_PASSWORD`, optional `SHIPROCKET_BASE_URL`.

### Still required before production acceptance

- Add automated provider sandbox tests against actual Razorpay/Meta/Shiprocket accounts and verify all provider API response variants.
- Configure Meta callback URL and subscription fields in the business app; inbound WhatsApp messages are durably recorded but are not yet a complete two-way agent inbox with assignment/reply workflow.
- Implement Shiprocket callback signature verification and automatic carrier event ingestion; current tracking refresh is seller-triggered. Delhivery is not implemented in this branch.
- Add partial refunds, refund webhook reconciliation and a refund ledger; current Razorpay endpoint supports a full refund only.
- Validate GST rate/HSN/SAC, invoice series, seller registration applicability, place-of-supply and credit-note treatment with a qualified GST reviewer.
- Run complete backend tests, SQLite and PostgreSQL migration upgrade/downgrade, frontend build, browser E2E, security review and backup/restore drills. No green result is claimed until CI reports it for the latest branch head.
- Live operation requires real provider credentials, approved templates, correct pickup configuration, provider-side webhook registration and a staging settlement/shipment test.



## Provider and statutory implementation addendum (2027-01-02)

### Razorpay customer checkout and refunds
- Public order tracking can create a Razorpay order using the unguessable public order token and open Razorpay Checkout in the browser.
- The browser callback is informational only. The order becomes paid only after the signed `payment.captured` webhook is reconciled against provider order ID, INR amount and payment ID.
- Full refund requests now remain `refund_pending`; only a signed, idempotent `refund.processed` callback with matching payment, refund ID and amount changes the order to `refunded`.
- Provider credentials, webhook secret, sandbox keys and a reachable callback URL must be supplied to validate actual sandbox capture/refund settlement. A mocked HTTP test is not a sandbox settlement.

### WhatsApp CRM inbox
- Signed inbound Cloud API callbacks are mapped by seller phone-number ID to seller-scoped CRM customers and conversations.
- CRM endpoints support listing conversations, assigning the current seller, marking unread count as read and sending free-form replies. Meta enforces the customer-service window; outside it, approved templates are required.
- A verification endpoint queries Meta phone registration state and the WABA template list and returns approved templates. This is a live provider check and requires seller credentials with the relevant permissions.
- App review, business verification, phone registration, webhook subscriptions, approved templates, opt-in records and live delivery remain external account prerequisites. The repository cannot approve a Meta business or template.

### Courier integrations
- Delhivery booking, waybill tracking and HMAC-authenticated callback ingestion have been added. Configure `DELHIVERY_API_TOKEN`, `DELHIVERY_BASE_URL` and `DELHIVERY_WEBHOOK_SECRET`; set a real pickup location at booking.
- Shiprocket credentials can now be encrypted per seller in the seller Shiprocket connection API, including pickup location. Existing global credentials remain as a backwards-compatible fallback for unconfigured sellers.
- Provider-specific live booking, label retrieval, return workflows, callback payload certification and carrier account verification still require active Shiprocket/Delhivery accounts. Delhivery return pickup and label retrieval are not implemented in this batch.

### GST and credit notes
- Product records already carry seller-maintained HSN and GST-rate fields. New order-line snapshots retain HSN/SAC, GST rate and calculated tax in paise; non-quotation checkouts calculate tax from the product's configured rate.
- Quotation checkouts preserve the quotation's fixed tax total and allocate it across lines for invoice presentation.
- Invoice output now includes HSN/SAC, GST rate and per-line tax values, supplier GSTIN, invoice/order number, date, place of supply, tax split and a reverse-charge declaration.
- Sellers can issue seller-scoped credit notes against paid invoices, with cumulative credit limited to the original invoice total and a printable credit-note document.
- This is not a legal certification of GST compliance. HSN/SAC classification and rates must be verified against the applicable GST schedule; invoice series, recipient registration details, place-of-supply rules, e-invoice IRN/QR requirements, e-way bill applicability, debit/credit note reporting and GSTR filing need a qualified GST review. No automatic government GSTN rate lookup is represented as implemented.

### Production verification boundaries
- New Alembic revisions extend the provider ledger with refund identity, WhatsApp conversation assignment, HSN/SAC order-line snapshots and credit notes. CI is configured to run SQLite and PostgreSQL migration checks, but only a green run for the exact PR head is acceptance evidence.
- Live payment, Meta, courier and backup/restore acceptance must be recorded against staging accounts and infrastructure. Mocked adapter tests do not prove external service connectivity.
- Do not store provider secrets in logs, issue invoices before payment reconciliation, or treat seller-reported shipping status as carrier evidence.
