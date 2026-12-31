# MWOrigin Smart QR Shop — implementation contract

**Status:** Foundation + direct seller-checkout handoff implemented on the feature branch; production readiness and full variant/cart/WhatsApp/payment-provider work remain incomplete.
**Target branch:** `feat/smart-qr-shop-foundation`

## Product outcome

Turn each physical shop rack and each individual product into a discoverable digital shopping entry point. A customer scans a rack QR to browse only the products currently assigned to that rack, or scans a product QR to open the canonical product/variant regardless of where the item has been moved.

## Non-negotiable domain boundaries

- Reuse canonical `Seller`, `Product`, `ProductVariant`, `Order`, and `OrderItem` records. Never create shadow product, seller, inventory, order, or payment records.
- A rack is a seller-owned placement/group, not a product category and not a duplicate catalogue.
- Product-to-rack membership is many-to-many and time/current-state managed. Moving a product changes rack membership only; its product QR identity and canonical price remain unchanged.
- QR identifiers are random, unguessable public identifiers. Do not expose database IDs or seller IDs in QR payloads.
- Customer-facing public endpoints resolve the QR token and return only public, active products and variants. Seller management endpoints must enforce `CurrentSeller` ownership on every read and write.
- QR scans are analytics events, not evidence of purchase, payment, or customer identity. Do not infer payer name/phone from UPI.
- Payment status is never set to paid from a screenshot, redirect, client callback, or seller assertion. Only a verified, signed, idempotent gateway event/reconciliation can establish provider-captured payment. Until a provider is configured, preserve the existing COD/manual-payment boundary and label manual confirmation as seller-reported.
- WhatsApp delivery must use an authorized WhatsApp Business provider, consent and approved templates where required. A `wa.me` handoff is not proof that a message was delivered.
- Never expose private seller phone/contact data until the existing public contact policy allows it.

## MVP scope

### Seller workspace

1. Create, rename, deactivate and list racks.
2. Add/remove existing seller-owned products and optionally a specific variant to a rack.
3. Generate and print a stable rack QR and product QR.
4. View scan, product-open, add-to-cart and completed-order counts by rack/product, with event-source labels and date filters.
5. QR preview must show the public customer destination and provide a printable label.

### Customer journey

1. Scan rack QR → public rack landing page → current active rack products and variants.
2. Scan product QR → canonical product detail with current seller-published price and available variants.
3. Add products to a customer cart and continue to seller-controlled checkout.
4. Preserve order price/quantity snapshots at order creation. Validate price, availability, seller ownership and stock on the server.
5. Show order confirmation and invoice only according to existing order/payment state rules.
6. Offer WhatsApp confirmation only when a real authorized messaging integration is configured; otherwise provide an honest on-screen confirmation and download/print fallback.

### Analytics event taxonomy

Persist minimal, privacy-conscious events:
- `qr.rack_scan`
- `qr.product_scan`
- `qr.product_view`
- `qr.cart_add`
- `qr.checkout_started`
- `qr.order_created`
- `qr.payment_provider_captured` (only after verified provider evidence)

Each event should include seller, QR/rack/product references where applicable, timestamp, anonymous session identifier, source type, and a coarse user-agent/device category only if justified. Do not store raw IP addresses or fingerprint users. Apply retention and consent policy before adding cross-session visitor tracking. Deduplicate repeated events within a short server-defined window.

## Suggested data model

- `ShopRack`: id, seller_id, public_token_hash, name, description, status, created_at, updated_at.
- `ShopRackItem`: id, rack_id, product_id, optional product_variant_id, sort_order, active, created_at; unique membership constraint for the relevant rack/product/variant tuple.
- `ProductQrIdentity`: id, seller_id, product_id, optional product_variant_id, public_token_hash, status, created_at, updated_at; stable identity and unique token hash.
- `ShopQrEvent`: id, seller_id, rack_id?, product_id?, variant_id?, event_type, anonymous_session_hash?, source, created_at; indexes for seller/time and seller/rack/time.

Token material should be generated with a cryptographically secure random source; store only a one-way hash and resolve using a constant-time-safe lookup strategy. Never put a secret or private database identifier in the QR URL. Token rotation/revocation must be supported.

## Pricing and checkout rules

- Product/variant prices come from canonical product records and are revalidated server-side.
- If a time-limited promotional price is added later, create a server-owned offer/session with a fixed expiry. Do not trust browser clocks. Lock the accepted price into the order snapshot when the order is created, then apply a separate payment expiry.
- A QR scan does not reserve stock. Inventory is decremented/locked using the existing canonical order workflow.
- The MVP must not invent a payment provider. Integrate PhonePe/Razorpay/Cashfree only after merchant credentials, sandbox access, webhook signature verification and reconciliation rules are supplied.
- Do not claim WhatsApp messages were sent without provider delivery evidence.

## Security and operational acceptance

- Seller tenant-isolation tests for rack CRUD, rack membership, QR issuance/revocation and analytics.
- Cross-seller product/variant attachment must fail.
- Public QR tokens must be unguessable, revocable and rate-limited.
- Public response allowlists; no private seller fields, stock internals or unpublished products.
- Input bounds, safe URL construction, CSRF on cookie-authenticated mutations, audit events for seller changes.
- Event ingestion rate limits, deduplication and bounded retention.
- Alembic upgrade/downgrade and ORM drift checks on disposable SQLite and PostgreSQL.
- Unit/API tests for invalid tokens, inactive racks/products, moved products, variants, duplicate scans, checkout tampering and cross-tenant access.
- Frontend typecheck, unit tests, production build and browser journeys.
- No production migration, payment activation, WhatsApp activation, DNS or Render change as part of feature coding.

## Delivery sequence

1. Schema + tenant-scoped seller rack/QR management APIs + migrations and tests.
2. Public rack/product QR resolution and customer landing pages.
3. Seller rack manager, QR label print and product QR actions.
4. Event ingestion and seller analytics with privacy-safe aggregation.
5. Connect to existing seller website checkout/order lifecycle; only then add provider-backed UPI and WhatsApp integrations behind explicit configuration and sandbox verification.

## Definition of done

The MVP is not yet complete. Current branch supports rack/product QR resolution and an eligible direct handoff to the existing seller checkout. Remaining acceptance work includes product-variant-aware price and order snapshots, rack multi-item cart, end-to-end browser checkout tests, expanded analytics/deduplication, and any authorized WhatsApp/payment-provider integration. All automated checks and tenant-isolation tests must pass. A document or UI mock alone does not meet this definition.
