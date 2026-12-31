# MinuteWay Central Order Architecture

All forward-order sources currently converge on `Order` and `OrderItem`.

## Current implementation

The existing `source` values include:

- `website`
- `handoff`
- `external`

The existing order lifecycle contains pending, confirmed, packed, shipped, delivered, cancelled and returned states.

The same order record also stores:

- seller and website
- optional enquiry and customer
- customer and shipping snapshots
- payment state and method
- tracking and courier fields
- package photos
- order events
- trust evidence

## Required normalization

The channel-attribution schema should support:

- `marketplace`
- `website`
- `whatsapp`
- `instagram`
- `facebook`
- `direct`
- `external`
- `handoff`

## Implemented repository foundations

- Central `Order` and `OrderItem` records remain the source of truth.
- Website, handoff and external checkout orders share one order table.
- Order records now include attribution JSON and an optional idempotency key.
- Existing place-order duplicate handling returns the existing order for a repeated idempotency key.
- Seller order APIs accept source filtering and website attribution.
- A published MinuteWay website supports guest checkout by default; sellers may require buyer login.
- Seller product links open the canonical checkout with a server-validated product, current price and MOQ.
- COD, configured UPI IDs and seller-written manual instructions are order methods, not payment gateways.
- Buyers can submit a UPI/manual transaction reference; only the seller's reconciliation action marks it paid.
- Invoices are generated on demand as private, no-store printable HTML and show the recorded payment method/status.
- Sellers enter courier, AWB/tracking number and URL manually. No courier API is configured or implied.
- Customers can confirm delivery and open seller-visible complaints with image evidence.
- Complaint evidence is stored outside public upload serving and is streamed through the order's capability link.
- Tracking, invoice and evidence responses carry private/no-store and no-referrer protections.

Marketplace checkout is not yet implemented as an order. It currently creates per-seller enquiries.

## Integration limits and remaining controls

- Website and enquiry-handoff placement use the shared `place_order` service; supplier-reported external events have their separate adapter.
- Product and price snapshots, stock locking, channel attribution and the order event stream are implemented for website orders.
- Idempotency lookup is application-level; a database uniqueness guarantee for non-empty keys remains a concurrency-hardening opportunity.
- UPI intents hand payment directly to a buyer's installed UPI app; MinuteWay does not process, receive or verify funds.
- Courier booking, AWB generation and carrier status synchronization require a real provider adapter and credentials; the current flow is manual.
- Delivery confirmation is a customer assertion against the secure order link, not a carrier-confirmed webhook.
- Complaint evidence supports images only; formal return/refund adjudication and automated support tooling are not part of this flow.
