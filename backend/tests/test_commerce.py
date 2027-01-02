from tests.conftest import auth_headers, create_product, register
from tests.test_seller_website import create_website, make_seller


def setup_shop(client, slug="shop-orders", stock=10):
    seller_user, headers, product = make_seller(client, "Order Shop")
    updated = client.patch(
        f"/api/v1/seller/inventory/{product['id']}",
        json={"track_inventory": True, "stock_quantity": stock},
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    website = create_website(
        client,
        headers,
        slug=slug,
        accept_orders=True,
        require_login=False,
        contact_phone="9000000300",
        contact_email="orders@example.com",
    )
    assert website.status_code == 201, website.text
    published = client.post("/api/v1/seller/website/publish", headers=headers)
    assert published.status_code == 200, published.text
    client.post("/api/v1/auth/logout", headers=headers)
    return seller_user, headers, product


def csrf_headers(client):
    return {"X-CSRF-Token": client.cookies.get("mw_csrf", "")}


def order_payload(product_id, quantity=2, handoff_token=None):
    payload = {
        "items": [{"product_id": product_id, "quantity": quantity}],
        "customer_name": "Asha Buyer",
        "customer_email": "asha@example.com",
        "customer_phone": "9999999999",
        "shipping_address": "12 Market Road",
        "shipping_city": "Hyderabad",
        "shipping_state": "Telangana",
        "shipping_pincode": "500001",
        "payment_method": "cod",
    }
    if handoff_token:
        payload["handoff_token"] = handoff_token
    return payload


def test_inventory_tracks_stock_and_movements(client):
    _, headers, product = setup_shop(client, stock=8)

    rows = client.get("/api/v1/seller/inventory", headers=headers)
    assert rows.status_code == 200
    row = rows.json()["items"][0]
    assert row["track_inventory"] is True
    assert row["stock_quantity"] == 8

    adjusted = client.post(
        f"/api/v1/seller/inventory/{product['id']}/adjust",
        json={"delta": 5, "reason": "restock", "note": "New batch"},
        headers=headers,
    )
    assert adjusted.status_code == 200
    assert adjusted.json()["stock_quantity"] == 13

    movements = client.get(f"/api/v1/seller/inventory/{product['id']}/movements", headers=headers)
    assert movements.status_code == 200
    assert any(m["reason"] == "restock" and m["delta"] == 5 for m in movements.json())


def test_website_order_deducts_stock_and_tracks_publicly(client):
    _, seller_headers, product = setup_shop(client, stock=10)

    placed = client.post(
        "/api/v1/public/sites/shop-orders/orders",
        json=order_payload(product["id"], quantity=3),
        headers=csrf_headers(client),
    )
    assert placed.status_code == 201, placed.text
    body = placed.json()
    order = body["order"]
    assert order["total_paise"] == product["price_paise"] * 3
    assert order["status"] == "pending"
    assert order["payment_status"] == "cod_pending"
    assert len(order["items"]) == 1
    assert body["tracking_url"].startswith("/site/shop-orders/order/")

    inventory = client.get("/api/v1/seller/inventory", headers=seller_headers).json()["items"][0]
    assert inventory["stock_quantity"] == 7

    noted = client.patch(
        f"/api/v1/seller/orders/{order['id']}",
        json={"internal_notes": "Call before dispatch"},
        headers=seller_headers,
    )
    assert noted.status_code == 200
    assert noted.json()["internal_notes"] == "Call before dispatch"

    tracked = client.get(f"/api/v1/public/orders/{order['public_token']}")
    assert tracked.status_code == 200
    assert tracked.json()["order"]["number"] == order["number"]
    assert tracked.json()["order"]["internal_notes"] == ""

    shipped = client.patch(
        f"/api/v1/seller/orders/{order['id']}",
        json={"status": "shipped", "courier": "Delhivery", "tracking_number": "DL12345"},
        headers=seller_headers,
    )
    assert shipped.status_code == 200, shipped.text
    assert shipped.json()["status"] == "shipped"
    assert shipped.json()["tracking_number"] == "DL12345"
    assert shipped.json()["events"][-1]["event_type"] == "order.shipped"

    cancelled = client.patch(
        f"/api/v1/seller/orders/{order['id']}",
        json={"status": "cancelled"},
        headers=seller_headers,
    )
    assert cancelled.status_code == 200
    inventory = client.get("/api/v1/seller/inventory", headers=seller_headers).json()["items"][0]
    assert inventory["stock_quantity"] == 10

    overstock = client.post(
        "/api/v1/public/sites/shop-orders/orders",
        json=order_payload(product["id"], quantity=99),
        headers=csrf_headers(client),
    )
    assert overstock.status_code == 422


def test_enquiry_handoff_prefills_checkout_and_links_order(client):
    seller_user, seller_headers, product = setup_shop(client, stock=12)
    customer = register(client, email="handoff-buyer@example.com", name="Handoff Buyer")
    customer_headers = auth_headers(customer["id"], "customer")

    enquiry = client.post(
        "/api/v1/enquiries",
        json={
            "items": [{"product_id": product["id"], "quantity": 2}],
            "contact_name": "Handoff Buyer",
            "contact_email": "handoff-buyer@example.com",
            "contact_phone": "9888888888",
            "idempotency_key": "handoff-order-1",
        },
        headers=customer_headers,
    )
    assert enquiry.status_code == 201, enquiry.text
    enquiry_id = enquiry.json()["enquiries"][0]["id"]

    handoff = client.post(f"/api/v1/enquiries/{enquiry_id}/handoff", headers=customer_headers)
    assert handoff.status_code == 200, handoff.text
    link = handoff.json()
    assert link["url"].startswith("/site/shop-orders/checkout?handoff=")

    checkout = client.get(f"/api/v1/public/sites/shop-orders/checkout?handoff={link['token']}")
    assert checkout.status_code == 200, checkout.text
    assert checkout.json()["items"][0]["quantity"] == 2

    placed = client.post(
        "/api/v1/public/sites/shop-orders/orders",
        json=order_payload(product["id"], quantity=2, handoff_token=link["token"]),
        headers=customer_headers,
    )
    assert placed.status_code == 201, placed.text
    order = placed.json()["order"]
    assert order["source"] == "handoff"
    assert order["enquiry_id"] == enquiry_id
    assert order["customer_user_id"] == customer["id"]

    reused = client.post(
        "/api/v1/public/sites/shop-orders/orders",
        json=order_payload(product["id"], quantity=1, handoff_token=link["token"]),
        headers=customer_headers,
    )
    assert reused.status_code == 422

    orders = client.get("/api/v1/public/sites/shop-orders/orders", headers=customer_headers)
    assert orders.status_code == 200
    assert orders.json()["total"] == 1

    history = client.get("/api/v1/account/orders", headers=customer_headers)
    assert history.status_code == 200
    assert history.json()["total"] == 1
    assert history.json()["items"][0]["internal_notes"] == ""


def test_package_photos_are_public_and_invoice_waits_for_payment(client):
    _, seller_headers, product = setup_shop(client, slug="shop-photos", stock=6)

    placed = client.post(
        "/api/v1/public/sites/shop-photos/orders",
        json=order_payload(product["id"], quantity=1),
        headers=csrf_headers(client),
    )
    assert placed.status_code == 201, placed.text
    order = placed.json()["order"]

    uploaded = client.post(
        f"/api/v1/seller/orders/{order['id']}/package-photos",
        files={"file": ("packed.png", b"package-photo", "image/png")},
        headers=seller_headers,
    )
    assert uploaded.status_code == 200, uploaded.text
    assert len(uploaded.json()["package_photos"]) == 1
    assert uploaded.json()["package_photos"][0].startswith("/uploads/orders/")

    tracked = client.get(f"/api/v1/public/orders/{order['public_token']}")
    assert tracked.status_code == 200
    assert tracked.json()["order"]["package_photos"] == uploaded.json()["package_photos"]

    public_invoice = client.get(f"/api/v1/public/orders/{order['public_token']}/invoice")
    assert public_invoice.status_code == 422
    assert "available after" in public_invoice.text.lower()

    seller_invoice = client.get(f"/api/v1/seller/orders/{order['id']}/invoice", headers=seller_headers)
    assert seller_invoice.status_code == 200
    assert order["number"] in seller_invoice.text

    removed = client.delete(
        f"/api/v1/seller/orders/{order['id']}/package-photos/0",
        headers=seller_headers,
    )
    assert removed.status_code == 200
    assert removed.json()["package_photos"] == []



def test_seller_generated_upi_payment_link_and_paid_invoice(client):
    _, seller_headers, product = setup_shop(client, slug="shop-payment-link", stock=5)
    configured = client.patch(
        "/api/v1/seller/website",
        json={"upi_id": "shopowner@upi"},
        headers=seller_headers,
    )
    assert configured.status_code == 200, configured.text

    placed = client.post(
        "/api/v1/public/sites/shop-payment-link/orders",
        json=order_payload(product["id"], quantity=1),
        headers=csrf_headers(client),
    )
    assert placed.status_code == 201, placed.text
    order = placed.json()["order"]

    link = client.post(
        f"/api/v1/seller/orders/{order['id']}/payment-link",
        headers=seller_headers,
    )
    assert link.status_code == 200, link.text
    assert link.json()["url"] == f"/site/shop-payment-link/order/{order['public_token']}"
    assert link.json()["payment_method"] == "upi"

    public_order = client.get(f"/api/v1/public/orders/{order['public_token']}")
    assert public_order.status_code == 200
    assert public_order.json()["order"]["payment_method"] == "upi"
    assert public_order.json()["order"]["payment_status"] == "pending"

    premature_invoice = client.get(f"/api/v1/public/orders/{order['public_token']}/invoice")
    assert premature_invoice.status_code == 422

    submitted = client.post(
        f"/api/v1/public/orders/{order['public_token']}/payment-reference",
        json={"reference": "PHONEPE-UTR-123456"},
    )
    assert submitted.status_code == 200
    assert submitted.json()["order"]["payment_status"] == "verification_pending"

    confirmed = client.post(
        f"/api/v1/seller/orders/{order['id']}/payment-confirm",
        headers=seller_headers,
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["payment_status"] == "paid"

    invoice = client.get(f"/api/v1/public/orders/{order['public_token']}/invoice")
    assert invoice.status_code == 200
    assert order["number"] in invoice.text
    assert "Paid" in invoice.text


def test_checkout_requires_seller_to_enable_orders(client):
    _, _, product = setup_shop(client, stock=5)
    # Disable orders after setup.
    seller_user = register(client, role="seller", business_name="No Orders", city="Pune")
    headers = auth_headers(seller_user["id"], "seller")
    other_product = create_product(client, headers, name="Other Item", price_paise=10000)
    website = create_website(client, headers, slug="no-orders", accept_orders=False)
    assert website.status_code == 201
    assert client.post("/api/v1/seller/website/publish", headers=headers).status_code == 200
    client.post("/api/v1/auth/logout", headers=headers)

    response = client.post(
        "/api/v1/public/sites/no-orders/orders",
        json=order_payload(other_product["id"], quantity=1),
        headers=csrf_headers(client),
    )
    assert response.status_code == 422
    assert "not accepting orders" in response.text.lower()


def test_website_login_required_visits_and_seller_order_sync(client):
    _, seller_headers, product = setup_shop(client, slug="shop-login", stock=6)
    website = client.get("/api/v1/seller/website", headers=seller_headers).json()
    updated = client.patch(
        "/api/v1/seller/website",
        json={"require_login": True},
        headers=seller_headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["require_login"] is True

    client.post("/api/v1/auth/logout", headers=seller_headers)
    guest = client.post(
        "/api/v1/public/sites/shop-login/orders",
        json=order_payload(product["id"], quantity=1),
    )
    assert guest.status_code == 403
    assert "sign in" in guest.text.lower()

    for event in ("view", "view", "product_view", "checkout_start"):
        tracked = client.post(
            "/api/v1/public/sites/shop-login/visits",
            json={
                "visitor_id": "visitor-test-1",
                "event": event,
                "product_id": product["id"] if event == "product_view" else None,
                "path": "/site/shop-login",
            },
            headers=csrf_headers(client),
        )
        assert tracked.status_code == 202, tracked.text

    customer = register(client, role="customer")
    customer_headers = auth_headers(customer["id"], "customer")
    placed = client.post(
        "/api/v1/public/sites/shop-login/orders",
        json=order_payload(product["id"], quantity=1),
        headers=customer_headers,
    )
    assert placed.status_code == 201, placed.text
    order = placed.json()["order"]
    assert order["website_id"] == website["id"]
    assert order["customer_user_id"] == customer["id"]
    assert order["source"] == "website"

    analytics = client.get("/api/v1/seller/website/analytics?days=30", headers=seller_headers)
    assert analytics.status_code == 200, analytics.text
    data = analytics.json()
    assert data["visits"] == 2
    assert data["unique_visitors"] == 1
    assert data["product_views"] == 1
    assert data["checkout_starts"] == 1
    assert data["orders"] == 1
    assert data["recent_orders"][0]["customer_email"] == "asha@example.com"
    assert data["top_products"][0]["product_id"] == product["id"]

    cancelled = client.patch(
        f"/api/v1/seller/orders/{order['id']}",
        json={"status": "cancelled"},
        headers=seller_headers,
    )
    assert cancelled.status_code == 200, cancelled.text

    analytics = client.get("/api/v1/seller/website/analytics?days=30", headers=seller_headers)
    assert analytics.status_code == 200
    assert analytics.json()["cancelled"] == 1
    assert analytics.json()["recent_cancelled"][0]["customer_phone"] == "9999999999"

    website_orders = client.get(
        "/api/v1/seller/orders?source=website&website_id=" + website["id"],
        headers=seller_headers,
    )
    assert website_orders.status_code == 200, website_orders.text
    assert website_orders.json()["total"] == 1

    export = client.get(
        "/api/v1/seller/website/orders/export?status=cancelled",
        headers=seller_headers,
    )
    assert export.status_code == 200, export.text
    assert export.headers["content-type"].startswith("text/csv")
    assert "MW-" in export.text
    assert "asha@example.com" in export.text


def test_seller_account_cannot_place_or_view_website_orders(client):
    seller_user, seller_headers, product = setup_shop(client, slug="shop-seller-block", stock=5)
    placed = client.post(
        "/api/v1/public/sites/shop-seller-block/orders",
        json=order_payload(product["id"], quantity=1),
        headers={**seller_headers, **csrf_headers(client)},
    )
    assert placed.status_code == 403
    assert "customer" in placed.text.lower()

    site_orders = client.get("/api/v1/public/sites/shop-seller-block/orders", headers=seller_headers)
    assert site_orders.status_code == 403
    account_orders = client.get("/api/v1/account/orders", headers=seller_headers)
    assert account_orders.status_code == 403


def test_guest_order_appears_after_customer_registers(client):
    _, seller_headers, product = setup_shop(client, slug="shop-guest-history", stock=5)
    placed = client.post(
        "/api/v1/public/sites/shop-guest-history/orders",
        json=order_payload(product["id"], quantity=1),
        headers=csrf_headers(client),
    )
    assert placed.status_code == 201, placed.text

    customer = register(client, email="asha@example.com")
    customer_headers = auth_headers(customer["id"])

    site_orders = client.get(
        "/api/v1/public/sites/shop-guest-history/orders",
        headers=customer_headers,
    )
    assert site_orders.status_code == 200, site_orders.text
    assert site_orders.json()["total"] == 1

    history = client.get("/api/v1/account/orders", headers=customer_headers)
    assert history.status_code == 200, history.text
    assert history.json()["total"] == 1


def test_seller_configured_upi_reference_requires_reconciliation(client):
    _, seller_headers, product = setup_shop(client, slug="shop-upi", stock=5)
    configured = client.patch(
        "/api/v1/seller/website",
        json={"accept_cod": False, "upi_id": "orders@phonepe"},
        headers=seller_headers,
    )
    assert configured.status_code == 200, configured.text

    placed = client.post(
        "/api/v1/public/sites/shop-upi/orders",
        json={**order_payload(product["id"], 1), "payment_method": "upi"},
        headers=csrf_headers(client),
    )
    assert placed.status_code == 201, placed.text
    order = placed.json()["order"]
    assert order["payment_status"] == "pending"
    assert placed.headers["cache-control"] == "private, no-store"
    assert client.get(f"/api/v1/public/orders/{order['public_token']}").headers["cache-control"] == "private, no-store"

    unconfigured_cod = client.post(
        "/api/v1/public/sites/shop-upi/orders",
        json=order_payload(product["id"], 1),
        headers=csrf_headers(client),
    )
    assert unconfigured_cod.status_code == 422

    premature = client.post(
        f"/api/v1/seller/orders/{order['id']}/payment-confirm",
        headers=seller_headers,
    )
    assert premature.status_code == 422

    direct_mark = client.patch(
        f"/api/v1/seller/orders/{order['id']}",
        json={"payment_status": "paid"},
        headers=seller_headers,
    )
    assert direct_mark.status_code == 422
    assert client.get(f"/api/v1/public/orders/{order['public_token']}").json()["order"]["payment_status"] == "pending"

    submitted = client.post(
        f"/api/v1/public/orders/{order['public_token']}/payment-reference",
        json={"reference": "UPI-UTR-992381"},
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["order"]["payment_status"] == "verification_pending"

    confirmed = client.post(
        f"/api/v1/seller/orders/{order['id']}/payment-confirm",
        headers=seller_headers,
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["payment_status"] == "paid"
    assert confirmed.json()["payment_reference"] == "UPI-UTR-992381"
    invoice = client.get(f"/api/v1/public/orders/{order['public_token']}/invoice")
    assert "UPI transfer" in invoice.text
    assert "Paid" in invoice.text


def test_product_checkout_link_returns_current_price_and_enforces_moq(client):
    _, seller_headers, _product = setup_shop(client, slug="shop-product-link", stock=10)
    product = create_product(
        client,
        seller_headers,
        name="Link-only product",
        price_paise=42000,
        moq=3,
    )
    too_few = client.get(
        f"/api/v1/public/sites/shop-product-link/checkout?product_id={product['id']}&quantity=2"
    )
    assert too_few.status_code == 422

    checkout = client.get(
        f"/api/v1/public/sites/shop-product-link/checkout?product_id={product['id']}&quantity=3"
    )
    assert checkout.status_code == 200, checkout.text
    item = checkout.json()["items"][0]
    assert item["product_id"] == product["id"]
    assert item["quantity"] == 3
    assert item["unit_price_paise"] == 42000
    assert item["moq"] == 3

    repriced = client.patch(
        f"/api/v1/seller/products/{product['id']}",
        json={"price_paise": 43000},
        headers=seller_headers,
    )
    assert repriced.status_code == 200, repriced.text
    stale_price = client.post(
        "/api/v1/public/sites/shop-product-link/orders",
        json={
            **order_payload(product["id"], 3),
            "items": [{
                "product_id": product["id"],
                "quantity": 3,
                "expected_unit_price_paise": 42000,
            }],
        },
        headers=csrf_headers(client),
    )
    assert stale_price.status_code == 422
    assert "changed. refresh checkout" in stale_price.text.lower()

    order = client.post(
        "/api/v1/public/sites/shop-product-link/orders",
        json=order_payload(product["id"], 2),
        headers=csrf_headers(client),
    )
    assert order.status_code == 422


def test_customer_delivery_confirmation_does_not_mark_cod_paid(client, db):
    _, seller_headers, product = setup_shop(client, slug="shop-cod-confirm", stock=5)
    placed = client.post(
        "/api/v1/public/sites/shop-cod-confirm/orders",
        json=order_payload(product["id"], 1),
        headers=csrf_headers(client),
    )
    assert placed.status_code == 201, placed.text
    order = placed.json()["order"]

    seller_delivered_early = client.post(
        f"/api/v1/seller/orders/{order['id']}/payment-confirm",
        headers=seller_headers,
    )
    assert seller_delivered_early.status_code == 422

    shipped = client.patch(
        f"/api/v1/seller/orders/{order['id']}",
        json={"status": "shipped", "courier": "India Post", "tracking_number": "AB123"},
        headers=seller_headers,
    )
    assert shipped.status_code == 200, shipped.text
    delivered = client.post(f"/api/v1/public/orders/{order['public_token']}/delivery-confirmation")
    assert delivered.status_code == 200, delivered.text
    assert delivered.json()["order"]["status"] == "delivered"
    assert delivered.json()["order"]["payment_status"] == "cod_pending"

    invoice_before_cash_reconciliation = client.get(
        f"/api/v1/public/orders/{order['public_token']}/invoice"
    )
    assert invoice_before_cash_reconciliation.status_code == 422

    payment = client.post(
        f"/api/v1/seller/orders/{order['id']}/payment-confirm",
        headers=seller_headers,
    )
    assert payment.status_code == 200, payment.text
    assert payment.json()["payment_status"] == "paid"
    assert payment.json()["events"][-1]["event_type"] == "payment.confirmed"

    paid_invoice = client.get(f"/api/v1/public/orders/{order['public_token']}/invoice")
    assert paid_invoice.status_code == 200

    from app.models import TrustRecord

    payment_records = (
        db.query(TrustRecord)
        .filter(
            TrustRecord.subject_type == "payment",
            TrustRecord.subject_id == order["id"],
        )
        .all()
    )
    assert any(
        record.event_type == "payment.seller_confirmed"
        and record.status == "pending"
        and record.evidence.get("evidence_source") == "seller_reported"
        and record.evidence.get("independent_verification") is False
        for record in payment_records
    )
    assert not any(record.event_type == "payment.captured" for record in payment_records)


def test_customer_complaint_evidence_is_private_and_seller_scoped(client):
    _, seller_headers, product = setup_shop(client, slug="shop-complaints", stock=5)
    placed = client.post(
        "/api/v1/public/sites/shop-complaints/orders",
        json=order_payload(product["id"], 1),
        headers=csrf_headers(client),
    )
    assert placed.status_code == 201, placed.text
    order = placed.json()["order"]

    complaint = client.post(
        f"/api/v1/public/orders/{order['public_token']}/complaints",
        data={"category": "damaged", "description": "The parcel arrived with a broken outer seal."},
        files=[("evidence_files", ("unboxing.png", b"private-evidence", "image/png"))],
    )
    assert complaint.status_code == 201, complaint.text
    complaint_body = complaint.json()
    assert complaint_body["status"] == "open"
    evidence_url = complaint_body["evidence_urls"][0]
    evidence = client.get(evidence_url)
    assert evidence.status_code == 200
    assert evidence.content == b"private-evidence"
    assert evidence.headers["cache-control"] == "private, no-store"

    track = client.get(f"/api/v1/public/orders/{order['public_token']}")
    assert track.status_code == 200
    assert track.json()["order"]["complaints"][0]["id"] == complaint_body["id"]

    other_user = register(
        client,
        role="seller",
        business_name="Other Seller",
        city="Pune",
    )
    other_headers = auth_headers(other_user["id"], "seller")
    denied = client.patch(
        f"/api/v1/seller/orders/{order['id']}/complaints/{complaint_body['id']}",
        json={"status": "resolved", "resolution_note": "Closed"},
        headers=other_headers,
    )
    assert denied.status_code == 404

    reviewed = client.patch(
        f"/api/v1/seller/orders/{order['id']}/complaints/{complaint_body['id']}",
        json={"status": "under_review", "resolution_note": "We are checking the packing record."},
        headers=seller_headers,
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["complaints"][0]["status"] == "under_review"
    assert reviewed.json()["complaints"][0]["resolution_note"] == "We are checking the packing record."


def test_end_to_end_seller_checkout_payment_invoice_and_delivery_complaint(client):
    _seller_user, seller_headers, product = setup_shop(
        client,
        slug="shop-full-journey",
        stock=4,
    )
    configured = client.patch(
        "/api/v1/seller/website",
        json={"accept_cod": False, "upi_id": "journey@upi"},
        headers=seller_headers,
    )
    assert configured.status_code == 200, configured.text

    product_link = client.get(
        f"/api/v1/public/sites/shop-full-journey/checkout?product_id={product['id']}&quantity=1"
    )
    assert product_link.status_code == 200
    assert product_link.json()["seller"]["business_name"] == "Order Shop"

    placed = client.post(
        "/api/v1/public/sites/shop-full-journey/orders",
        json={**order_payload(product["id"], 1), "payment_method": "upi"},
        headers=csrf_headers(client),
    )
    assert placed.status_code == 201, placed.text
    order = placed.json()["order"]
    token = order["public_token"]
    assert order["payment_status"] == "pending"

    submitted = client.post(
        f"/api/v1/public/orders/{token}/payment-reference",
        json={"reference": "TEST-UTR-551209"},
    )
    assert submitted.status_code == 200
    confirmed_payment = client.post(
        f"/api/v1/seller/orders/{order['id']}/payment-confirm",
        headers=seller_headers,
    )
    assert confirmed_payment.status_code == 200
    assert confirmed_payment.json()["payment_status"] == "paid"

    invoice = client.get(f"/api/v1/public/orders/{token}/invoice")
    assert invoice.status_code == 200
    assert order["number"] in invoice.text
    assert "UPI transfer" in invoice.text
    assert "Paid" in invoice.text

    dispatched = client.patch(
        f"/api/v1/seller/orders/{order['id']}",
        json={
            "status": "shipped",
            "courier": "Test Courier",
            "tracking_number": "TEST-AWB-1001",
            "tracking_url": "https://tracking.example.test/TEST-AWB-1001",
        },
        headers=seller_headers,
    )
    assert dispatched.status_code == 200
    tracking = client.get(f"/api/v1/public/orders/{token}")
    assert tracking.status_code == 200
    assert tracking.json()["order"]["tracking_number"] == "TEST-AWB-1001"

    delivery = client.post(f"/api/v1/public/orders/{token}/delivery-confirmation")
    assert delivery.status_code == 200
    assert delivery.json()["order"]["status"] == "delivered"
    assert delivery.json()["order"]["payment_status"] == "paid"

    complaint = client.post(
        f"/api/v1/public/orders/{token}/complaints",
        data={"category": "other", "description": "The package was delivered later than promised."},
        files=[("evidence_files", ("parcel.png", b"test-only-image", "image/png"))],
    )
    assert complaint.status_code == 201, complaint.text
    complaint_id = complaint.json()["id"]
    assert client.get(complaint.json()["evidence_urls"][0]).status_code == 200
    resolved = client.patch(
        f"/api/v1/seller/orders/{order['id']}/complaints/{complaint_id}",
        json={"status": "resolved", "resolution_note": "We reviewed the shipment details with the buyer."},
        headers=seller_headers,
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["complaints"][0]["status"] == "resolved"


def test_order_records_recent_rack_qr_attribution(client):
    _, seller_headers, product = setup_shop(client, stock=10)
    visitor_id = "visitor-rack-order-0001"
    scan = client.post(
        "/api/v1/public/sites/shop-orders/visits",
        json={
            "visitor_id": visitor_id,
            "event": "rack_scan",
            "path": "rack:A-12",
        },
        headers=csrf_headers(client),
    )
    assert scan.status_code == 202, scan.text

    payload = order_payload(product["id"], quantity=2)
    payload["visitor_id"] = visitor_id
    placed = client.post(
        "/api/v1/public/sites/shop-orders/orders",
        json=payload,
        headers=csrf_headers(client),
    )
    assert placed.status_code == 201, placed.text
    attribution = placed.json()["order"]["attribution"]
    assert attribution["scan_source"] == "rack_scan"
    assert attribution["rack_code"] == "A-12"
    assert attribution["scanned_product_id"] == ""

    analytics = client.get(
        "/api/v1/seller/website/analytics/rack-sales?days=30",
        headers=seller_headers,
    )
    assert analytics.status_code == 200, analytics.text
    sales = analytics.json()
    assert sales["total_attributed_orders"] == 1
    assert sales["racks"][0] == {
        "rack_code": "A-12",
        "orders": 1,
        "sales_paise": product["price_paise"] * 2,
    }


def test_order_records_product_qr_attribution_and_analytics(client):
    _, seller_headers, product = setup_shop(client, stock=10)
    visitor_id = "visitor-product-order-0001"
    scan = client.post(
        "/api/v1/public/sites/shop-orders/visits",
        json={
            "visitor_id": visitor_id,
            "event": "product_scan",
            "path": "/site/shop-orders?source=product_qr",
            "product_id": product["id"],
        },
        headers=csrf_headers(client),
    )
    assert scan.status_code == 202, scan.text

    payload = order_payload(product["id"], quantity=1)
    payload["visitor_id"] = visitor_id
    placed = client.post(
        "/api/v1/public/sites/shop-orders/orders",
        json=payload,
        headers=csrf_headers(client),
    )
    assert placed.status_code == 201, placed.text
    attribution = placed.json()["order"]["attribution"]
    assert attribution["scan_source"] == "product_scan"
    assert attribution["scanned_product_id"] == product["id"]

    analytics = client.get(
        "/api/v1/seller/website/analytics/qr-sales?days=30",
        headers=seller_headers,
    )
    assert analytics.status_code == 200, analytics.text
    body = analytics.json()
    assert body["total_attributed_orders"] == 1
    assert body["products"][0]["product_id"] == product["id"]
    assert body["products"][0]["orders"] == 1
    assert body["products"][0]["order_value_paise"] == product["price_paise"]


def test_server_cart_persists_guest_and_merges_into_customer_account(client):
    _, _seller_headers, product = setup_shop(client, stock=20)
    cart_key = "guest-cart-key-for-cross-device-sync-001"
    saved = client.put(
        "/api/v1/public/sites/shop-orders/cart",
        json={"cart_key": cart_key, "items": [{"product_id": product["id"], "quantity": 3}]},
        headers=csrf_headers(client),
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["items"] == [{"product_id": product["id"], "quantity": 3}]

    guest = client.get(
        f"/api/v1/public/sites/shop-orders/cart?cart_key={cart_key}",
    )
    assert guest.status_code == 200, guest.text
    assert guest.json()["items"][0]["quantity"] == 3

    buyer = register(client, email="server-cart-buyer@example.com", name="Server Cart Buyer")
    buyer_headers = auth_headers(buyer["id"], "customer")
    account_cart = client.get(
        f"/api/v1/public/sites/shop-orders/cart?cart_key={cart_key}",
        headers=buyer_headers,
    )
    assert account_cart.status_code == 200, account_cart.text
    assert account_cart.json()["items"] == [{"product_id": product["id"], "quantity": 3}]

    updated = client.put(
        "/api/v1/public/sites/shop-orders/cart",
        json={"cart_key": cart_key, "items": [{"product_id": product["id"], "quantity": 5}]},
        headers={**buyer_headers, **csrf_headers(client)},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["items"][0]["quantity"] == 5


def test_quotation_checkout_locks_line_price_tax_and_freight(client):
    _, seller_headers, product = setup_shop(client, stock=20)
    buyer = register(client, email="quote-checkout-buyer@example.com", name="Quote Checkout Buyer")
    buyer_headers = auth_headers(buyer["id"], "customer")
    created = client.post(
        "/api/v1/enquiries",
        json={
            "items": [{"product_id": product["id"], "quantity": 2}],
            "message": "Please quote two units.",
            "contact_name": "Quote Checkout Buyer",
            "contact_email": "quote-checkout-buyer@example.com",
            "contact_phone": "9666666666",
            "idempotency_key": "quote-checkout-0001",
        },
        headers=buyer_headers,
    )
    assert created.status_code == 201, created.text
    enquiry = created.json()["enquiries"][0]
    enquiry_item = enquiry["items"][0]
    custom_unit_price = product["price_paise"] - 2500
    quote = client.post(
        f"/api/v1/seller/enquiries/{enquiry['id']}/quote",
        json={
            "message": "Fixed negotiated price",
            "tax_paise": 2400,
            "shipping_paise": 900,
            "valid_days": 7,
            "items": [{
                "enquiry_item_id": enquiry_item["id"],
                "description": "Negotiated product price",
                "quantity": 2,
                "unit_price_paise": custom_unit_price,
            }],
        },
        headers=seller_headers,
    )
    assert quote.status_code == 201, quote.text
    quotation = quote.json()
    link = client.post(
        f"/api/v1/seller/enquiries/{enquiry['id']}/quotations/{quotation['id']}/checkout-link",
        headers=seller_headers,
    )
    assert link.status_code == 200, link.text
    checkout = client.get(
        f"/api/v1/public/sites/shop-orders/checkout?handoff={link.json()['token']}",
    )
    assert checkout.status_code == 200, checkout.text
    assert checkout.json()["items"][0]["unit_price_paise"] == custom_unit_price

    payload = order_payload(product["id"], quantity=2, handoff_token=link.json()["token"])
    payload["items"][0]["expected_unit_price_paise"] = custom_unit_price
    payload["customer_email"] = "quote-checkout-buyer@example.com"
    placed = client.post(
        "/api/v1/public/sites/shop-orders/orders",
        json=payload,
        headers=csrf_headers(client),
    )
    assert placed.status_code == 201, placed.text
    order = placed.json()["order"]
    assert order["quotation_id"] == quotation["id"]
    assert order["subtotal_paise"] == custom_unit_price * 2
    assert order["tax_paise"] == 2400
    assert order["shipping_paise"] == 900
    assert order["total_paise"] == custom_unit_price * 2 + 2400 + 900
    assert order["items"][0]["unit_price_paise"] == custom_unit_price


def test_razorpay_order_creation_and_signed_webhook_are_idempotent(client, monkeypatch):
    import hashlib
    import hmac
    import json
    from types import SimpleNamespace

    from app.core.config import settings
    from app.models import Order
    from app.core.db import SessionLocal
    from app.api.v1 import seller_commerce

    _seller_user, seller_headers, product = setup_shop(client, slug="razorpay-shop")
    placed = client.post(
        "/api/v1/public/sites/razorpay-shop/orders",
        json={**order_payload(product["id"], quantity=2), "payment_method": "cod"},
        headers=csrf_headers(client),
    )
    assert placed.status_code == 201, placed.text
    order = placed.json()["order"]
    monkeypatch.setattr(settings, "razorpay_key_id", "rzp_test_key")
    monkeypatch.setattr(settings, "razorpay_key_secret", "rzp_test_secret")
    monkeypatch.setattr(settings, "razorpay_webhook_secret", "webhook-secret")

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "id": "order_provider_123",
                "amount": order["total_paise"],
                "currency": "INR",
            }

    monkeypatch.setattr(seller_commerce.httpx, "post", lambda *args, **kwargs: FakeResponse())
    created = client.post(
        f"/api/v1/seller/orders/{order['id']}/razorpay-order",
        headers=seller_headers,
    )
    assert created.status_code == 200, created.text
    assert created.json()["provider_order_id"] == "order_provider_123"

    payload = {
        "event": "payment.captured",
        "payload": {
            "payment": {
                "entity": {
                    "id": "pay_provider_123",
                    "order_id": "order_provider_123",
                    "amount": order["total_paise"],
                    "currency": "INR",
                    "status": "captured",
                    "notes": {"mworigin_order_id": order["id"]},
                }
            }
        },
    }
    raw = json.dumps(payload, separators=(",", ":")).encode()
    signature = hmac.new(b"webhook-secret", raw, hashlib.sha256).hexdigest()
    headers = {
        "x-razorpay-signature": signature,
        "x-razorpay-event-id": "evt_provider_123",
    }
    captured = client.post("/api/v1/webhooks/razorpay", content=raw, headers=headers)
    assert captured.status_code == 200, captured.text
    assert captured.json()["processed"] is True

    duplicate = client.post("/api/v1/webhooks/razorpay", content=raw, headers=headers)
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["duplicate"] is True

    with SessionLocal() as db:
        stored = db.get(Order, order["id"])
        assert stored.payment_status == "paid"
        assert stored.payment_reference == "pay_provider_123"


def test_customer_can_start_public_razorpay_checkout(client, monkeypatch):
    from app.core.config import settings
    from app.api.v1 import commerce_public

    _seller_user, seller_headers, product = make_seller(client, "Public Razorpay")
    website = create_website(
        client, seller_headers, slug="public-razorpay-shop", upi_id="seller@upi",
    )
    assert website.status_code == 201, website.text
    published = client.post("/api/v1/seller/website/publish", headers=seller_headers)
    assert published.status_code == 200, published.text
    client.post("/api/v1/auth/logout", headers=seller_headers)
    placed = client.post(
        "/api/v1/public/sites/public-razorpay-shop/orders",
        json={**order_payload(product["id"], quantity=1), "payment_method": "upi"},
        headers=csrf_headers(client),
    )
    assert placed.status_code == 201, placed.text
    token = placed.json()["order"]["public_token"]
    monkeypatch.setattr(settings, "razorpay_key_id", "rzp_test_public")
    monkeypatch.setattr(settings, "razorpay_key_secret", "rzp_test_secret")

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "id": "order_public_provider_1",
                "amount": placed.json()["order"]["total_paise"],
                "currency": "INR",
            }

    monkeypatch.setattr(commerce_public.httpx, "post", lambda *args, **kwargs: FakeResponse())
    response = client.post(f"/api/v1/public/orders/{token}/razorpay-order")
    assert response.status_code == 200, response.text
    assert response.json()["provider_order_id"] == "order_public_provider_1"
    assert response.json()["key_id"] == "rzp_test_public"


def test_razorpay_webhook_rejects_wrong_signature(client, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "razorpay_webhook_secret", "webhook-secret")
    response = client.post(
        "/api/v1/webhooks/razorpay",
        content=b'{"event":"payment.captured"}',
        headers={
            "x-razorpay-signature": "0" * 64,
            "x-razorpay-event-id": "evt_bad_signature",
        },
    )
    assert response.status_code == 403



def test_razorpay_refund_marks_order_refunded_only_after_provider_accepts(client, monkeypatch):
    import hashlib
    import hmac
    import json
    from app.core.config import settings
    from app.api.v1 import seller_commerce
    from app.models import Order
    from app.core.db import SessionLocal

    _seller_user, seller_headers, product = setup_shop(client, slug="refund-shop")
    placed = client.post(
        "/api/v1/public/sites/refund-shop/orders",
        json=order_payload(product["id"], quantity=1),
        headers=csrf_headers(client),
    )
    assert placed.status_code == 201, placed.text
    order = placed.json()["order"]
    monkeypatch.setattr(settings, "razorpay_key_id", "rzp_test_key")
    monkeypatch.setattr(settings, "razorpay_key_secret", "rzp_test_secret")
    monkeypatch.setattr(settings, "razorpay_webhook_secret", "refund-webhook-secret")

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"id": "rfnd_provider_1", "amount": order["total_paise"]}

    monkeypatch.setattr(seller_commerce.httpx, "post", lambda *args, **kwargs: FakeResponse())
    with SessionLocal() as db:
        row = db.get(Order, order["id"])
        row.payment_method = "razorpay"
        row.payment_status = "paid"
        row.payment_reference = "pay_provider_1"
        db.commit()

    refunded = client.post(
        f"/api/v1/seller/orders/{order['id']}/refund",
        headers=seller_headers,
    )
    assert refunded.status_code == 200, refunded.text
    assert refunded.json()["status"] == "refund_pending"
    duplicate = client.post(
        f"/api/v1/seller/orders/{order['id']}/refund",
        headers=seller_headers,
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["status"] == "refund_pending"

    refund_payload = {
        "event": "refund.processed",
        "payload": {"refund": {"entity": {
            "id": "rfnd_provider_1",
            "payment_id": "pay_provider_1",
            "amount": order["total_paise"],
            "status": "processed",
        }}},
    }
    raw = json.dumps(refund_payload, separators=(",", ":")).encode()
    signature = hmac.new(b"refund-webhook-secret", raw, hashlib.sha256).hexdigest()
    settled = client.post(
        "/api/v1/webhooks/razorpay",
        content=raw,
        headers={"x-razorpay-signature": signature, "x-razorpay-event-id": "evt_refund_1"},
    )
    assert settled.status_code == 200, settled.text
    assert settled.json()["processed"] is True
    with SessionLocal() as db:
        assert db.get(Order, order["id"]).payment_status == "refunded"


def test_whatsapp_cloud_template_send_and_signed_delivery_callback(client, monkeypatch):
    import hashlib
    import hmac
    import json

    from cryptography.fernet import Fernet
    from app.core.config import settings
    from app.services import whatsapp_cloud

    _seller_user, seller_headers, product = setup_shop(client, slug="whatsapp-shop")
    placed = client.post(
        "/api/v1/public/sites/whatsapp-shop/orders",
        json=order_payload(product["id"], quantity=1),
        headers=csrf_headers(client),
    )
    assert placed.status_code == 201, placed.text
    order = placed.json()["order"]

    monkeypatch.setattr(settings, "business_data_encryption_key", Fernet.generate_key().decode())
    monkeypatch.setattr(settings, "meta_app_secret", "meta-app-secret")
    monkeypatch.setattr(settings, "whatsapp_verify_token", "verify-token")
    connection = client.post(
        "/api/v1/seller/whatsapp-connection",
        json={
            "phone": "919999999999",
            "mode": "cloud_api",
            "provider_waba_id": "waba-1",
            "provider_phone_number_id": "phone-number-1",
            "access_token": "seller-access-token",
        },
        headers=seller_headers,
    )
    assert connection.status_code == 200, connection.text
    assert connection.json()["status"] == "configured"
    assert "access_token" not in connection.json()

    class FakeGetResponse:
        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    def fake_meta_get(url, **kwargs):
        if url.endswith("/phone-number-1"):
            return FakeGetResponse({
                "verified_name": "MWOrigin Shop",
                "display_phone_number": "+91 99999 99999",
                "status": "CONNECTED",
                "code_verification_status": "VERIFIED",
                "quality_rating": "GREEN",
            })
        return FakeGetResponse({"data": [
            {"name": "mworigin_order_update", "status": "APPROVED", "language": "en", "category": "UTILITY"},
            {"name": "pending_template", "status": "PENDING", "language": "en", "category": "UTILITY"},
        ]})

    monkeypatch.setattr(whatsapp_cloud.httpx, "get", fake_meta_get)
    verified_account = client.post(
        "/api/v1/seller/whatsapp-connection/verify",
        headers=seller_headers,
    )
    assert verified_account.status_code == 200, verified_account.text
    assert verified_account.json()["phone_verified"] is True
    assert len(verified_account.json()["approved_templates"]) == 1

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"messages": [{"id": "wamid.test.1"}]}

    monkeypatch.setattr(whatsapp_cloud.httpx, "post", lambda *args, **kwargs: FakeResponse())
    sent = client.post(
        f"/api/v1/seller/orders/{order['id']}/whatsapp/send-template?template_name=mworigin_order_update&opt_in_confirmed=true",
        headers=seller_headers,
    )
    assert sent.status_code == 200, sent.text
    assert sent.json()["message_id"] == "wamid.test.1"

    verified = client.get(
        "/api/v1/webhooks/whatsapp",
        params={"hub.mode": "subscribe", "hub.verify_token": "verify-token", "hub.challenge": "challenge-123"},
    )
    assert verified.status_code == 200
    assert verified.text == "challenge-123"

    callback = {
        "entry": [{
            "changes": [{
                "value": {
                    "statuses": [{"id": "wamid.test.1", "status": "delivered", "timestamp": "1800000000"}]
                }
            }]
        }]
    }
    raw = json.dumps(callback, separators=(",", ":")).encode()
    signature = hmac.new(b"meta-app-secret", raw, hashlib.sha256).hexdigest()
    received = client.post(
        "/api/v1/webhooks/whatsapp",
        content=raw,
        headers={"x-hub-signature-256": "sha256=" + signature},
    )
    assert received.status_code == 200, received.text
    assert received.json()["stored"] == 1

    inbound = {
        "entry": [{
            "changes": [{
                "value": {
                    "metadata": {"phone_number_id": "phone-number-1"},
                    "contacts": [{"wa_id": "919888888888", "profile": {"name": "Inbound Buyer"}}],
                    "messages": [{
                        "id": "wamid.inbound.crm.1",
                        "from": "919888888888",
                        "timestamp": "1800000001",
                        "type": "text",
                        "text": {"body": "Is my order ready?"},
                    }],
                },
            }],
        }],
    }
    inbound_raw = json.dumps(inbound, separators=(",", ":")).encode()
    inbound_signature = hmac.new(b"meta-app-secret", inbound_raw, hashlib.sha256).hexdigest()
    inbound_response = client.post(
        "/api/v1/webhooks/whatsapp",
        content=inbound_raw,
        headers={"x-hub-signature-256": "sha256=" + inbound_signature},
    )
    assert inbound_response.status_code == 200, inbound_response.text
    inbox = client.get("/api/v1/seller/crm/conversations?status=all", headers=seller_headers)
    assert inbox.status_code == 200, inbox.text
    assert any(
        message["body"] == "Is my order ready?"
        for conversation in inbox.json()["items"]
        for message in conversation["messages"]
    )




def test_checkout_calculates_product_gst_and_snapshots_hsn(client):
    from app.core.db import SessionLocal
    from app.models import Order, OrderItem, Product

    _seller_user, seller_headers, product = setup_shop(client, slug="gst-auto-shop")
    with SessionLocal() as db:
        row = db.get(Product, product["id"])
        row.gst_rate = 18
        row.hsn_code = "61091000"
        db.commit()
    placed = client.post(
        "/api/v1/public/sites/gst-auto-shop/orders",
        json=order_payload(product["id"], quantity=2),
        headers=csrf_headers(client),
    )
    assert placed.status_code == 201, placed.text
    order_data = placed.json()["order"]
    expected_tax = round(order_data["subtotal_paise"] * 0.18)
    assert order_data["tax_paise"] == expected_tax
    with SessionLocal() as db:
        order = db.get(Order, order_data["id"])
        item = db.query(OrderItem).filter(OrderItem.order_id == order.id).one()
        assert item.hsn_sac_code == "61091000"
        assert item.gst_rate == 18
        assert item.tax_paise == expected_tax


def test_seller_can_issue_credit_note_against_paid_order(client):
    from app.core.db import SessionLocal
    from app.models import Order, CreditNote

    _seller_user, seller_headers, product = setup_shop(client, slug="credit-note-shop")
    placed = client.post(
        "/api/v1/public/sites/credit-note-shop/orders",
        json=order_payload(product["id"], quantity=1),
        headers=csrf_headers(client),
    )
    assert placed.status_code == 201, placed.text
    order = placed.json()["order"]
    with SessionLocal() as db:
        row = db.get(Order, order["id"])
        row.payment_status = "paid"
        db.commit()
    amount = order["total_paise"] // 2
    issued = client.post(
        f"/api/v1/seller/orders/{order['id']}/credit-notes",
        json={"reason": "Partial goods returned", "amount_paise": amount, "tax_paise": 0},
        headers=seller_headers,
    )
    assert issued.status_code == 201, issued.text
    assert issued.json()["status"] == "issued"
    document = client.get(issued.json()["invoice_url"], headers=seller_headers)
    assert document.status_code == 200
    assert "Credit Note" in document.text
    with SessionLocal() as db:
        assert db.query(CreditNote).filter(CreditNote.order_id == order["id"]).count() == 1


def test_shiprocket_account_credentials_are_encrypted_per_seller(client, monkeypatch):
    from cryptography.fernet import Fernet
    from app.core.config import settings
    from app.core.db import SessionLocal
    from app.models import IntegrationConnection, Seller
    from app.services.shiprocket import _credentials

    _seller_user, seller_headers, _product = setup_shop(client, slug="seller-shiprocket")
    monkeypatch.setattr(settings, "business_data_encryption_key", Fernet.generate_key().decode())
    saved = client.post(
        "/api/v1/seller/shiprocket-connection",
        json={
            "email": "seller-shiprocket@example.com",
            "password": "private-shiprocket-password",
            "pickup_location": "Hyderabad Warehouse",
        },
        headers=seller_headers,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["configured"] is True
    assert "password" not in saved.text
    with SessionLocal() as db:
        seller = db.query(Seller).filter(Seller.business_name == "Order Shop").first()
        connection = db.query(IntegrationConnection).filter(
            IntegrationConnection.seller_id == seller.id,
            IntegrationConnection.provider == "shiprocket",
        ).one()
        assert "private-shiprocket-password" not in str(connection.config)
        email, password, _base = _credentials(db, seller.id)
        assert email == "seller-shiprocket@example.com"
        assert password == "private-shiprocket-password"


def test_delhivery_signed_callback_updates_order_once(client, monkeypatch):
    import hashlib
    import hmac
    import json
    from app.core.config import settings
    from app.core.db import SessionLocal
    from app.models import Order

    _seller_user, seller_headers, product = setup_shop(client, slug="delhivery-callback-shop")
    placed = client.post(
        "/api/v1/public/sites/delhivery-callback-shop/orders",
        json=order_payload(product["id"], quantity=1),
        headers=csrf_headers(client),
    )
    assert placed.status_code == 201, placed.text
    order_id = placed.json()["order"]["id"]
    with SessionLocal() as db:
        row = db.get(Order, order_id)
        row.courier = "Delhivery"
        row.tracking_number = "DLV-TEST-1"
        row.status = "shipped"
        db.commit()
    monkeypatch.setattr(settings, "delhivery_webhook_secret", "delhivery-webhook-secret")
    payload = {"waybill": "DLV-TEST-1", "status": "Delivered", "status_date": "2027-01-02T10:00:00Z"}
    raw = json.dumps(payload, separators=(",", ":")).encode()
    signature = hmac.new(b"delhivery-webhook-secret", raw, hashlib.sha256).hexdigest()
    headers = {"x-delhivery-signature": signature, "x-delhivery-event-id": "delhivery-event-1"}
    callback = client.post("/api/v1/webhooks/delhivery", content=raw, headers=headers)
    assert callback.status_code == 200, callback.text
    assert callback.json()["processed"] is True
    duplicate = client.post("/api/v1/webhooks/delhivery", content=raw, headers=headers)
    assert duplicate.status_code == 200
    assert duplicate.json()["duplicate"] is True
    with SessionLocal() as db:
        assert db.get(Order, order_id).status == "delivered"


def test_invoice_shows_gstin_and_splits_intra_and_inter_state_tax(client):
    from app.core.db import SessionLocal
    from app.models import Order, Seller
    from app.services.commerce import invoice_html

    _seller_user, _seller_headers, product = setup_shop(client, slug="gst-invoice-shop")
    placed = client.post(
        "/api/v1/public/sites/gst-invoice-shop/orders",
        json=order_payload(product["id"], quantity=1),
        headers=csrf_headers(client),
    )
    assert placed.status_code == 201, placed.text
    order_id = placed.json()["order"]["id"]
    with SessionLocal() as db:
        order = db.get(Order, order_id)
        seller = db.get(Seller, order.seller_id)
        seller.gstin = "36ABCDE1234F1Z5"
        seller.state = "Telangana"
        order.tax_paise = 18000
        intra = invoice_html(db, order)
        assert "GSTIN: 36ABCDE1234F1Z5" in intra
        assert "CGST" in intra and "SGST" in intra
        assert "IGST" not in intra

        order.shipping_state = "Karnataka"
        inter = invoice_html(db, order)
        assert "IGST" in inter
        assert "CGST" not in inter and "SGST" not in inter
