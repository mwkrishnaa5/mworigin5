from tests.conftest import auth_headers, create_product, register


def seller_with_product(client, business_name):
    user = register(
        client,
        role="seller",
        business_name=business_name,
        city="Hyderabad",
        name="Shop Owner",
        phone="9876500011",
    )
    headers = auth_headers(user["id"], "seller")
    product = create_product(client, headers, name=f"{business_name} Shirt")
    return headers, product


def test_rack_qr_lists_only_assigned_active_seller_products(client):
    seller_headers, product = seller_with_product(client, "Rack Shop")
    other_headers, other_product = seller_with_product(client, "Other Shop")

    rack = client.post(
        "/api/v1/seller/qr-shop/racks",
        json={"name": "Men's Shirts", "description": "First floor"},
        headers=seller_headers,
    )
    assert rack.status_code == 201, rack.text
    assert rack.json()["qr_path"].startswith("/qr/racks/")
    assert rack.json()["qr_svg_data_uri"].startswith("data:image/svg+xml;base64,")
    rack_id = rack.json()["id"]
    token = rack.json()["qr_path"].rsplit("/", 1)[-1]

    added = client.post(
        f"/api/v1/seller/qr-shop/racks/{rack_id}/items",
        json={"product_id": product["id"]},
        headers=seller_headers,
    )
    assert added.status_code == 201, added.text

    cross_tenant = client.post(
        f"/api/v1/seller/qr-shop/racks/{rack_id}/items",
        json={"product_id": other_product["id"]},
        headers=other_headers,
    )
    assert cross_tenant.status_code == 404

    public = client.get(f"/api/v1/public/qr/racks/{token}")
    assert public.status_code == 200, public.text
    assert public.json()["rack"]["name"] == "Men's Shirts"
    assert [item["id"] for item in public.json()["products"]] == [product["id"]]

    removed = client.delete(
        f"/api/v1/seller/qr-shop/racks/{rack_id}/items/{added.json()['id']}",
        headers=seller_headers,
    )
    assert removed.status_code == 204
    public_after_removal = client.get(f"/api/v1/public/qr/racks/{token}")
    assert public_after_removal.status_code == 200
    assert public_after_removal.json()["products"] == []


def test_product_qr_is_independent_of_rack_and_revocation(client):
    seller_headers, product = seller_with_product(client, "Product QR Shop")
    rack = client.post(
        "/api/v1/seller/qr-shop/racks",
        json={"name": "Rack One"},
        headers=seller_headers,
    ).json()
    added = client.post(
        f"/api/v1/seller/qr-shop/racks/{rack['id']}/items",
        json={"product_id": product["id"]},
        headers=seller_headers,
    )
    assert added.status_code == 201

    created = client.post(
        f"/api/v1/seller/qr-shop/products/{product['id']}/qr",
        json={},
        headers=seller_headers,
    )
    assert created.status_code == 201, created.text
    assert created.json()["qr_svg_data_uri"].startswith("data:image/svg+xml;base64,")
    token = created.json()["qr_path"].rsplit("/", 1)[-1]

    first_scan = client.get(f"/api/v1/public/qr/products/{token}")
    assert first_scan.status_code == 200
    assert first_scan.json()["product"]["id"] == product["id"]

    # Moving/removing the product from a rack does not change its independent QR identity.
    client.delete(
        f"/api/v1/seller/qr-shop/racks/{rack['id']}/items/{added.json()['id']}",
        headers=seller_headers,
    )
    second_scan = client.get(f"/api/v1/public/qr/products/{token}")
    assert second_scan.status_code == 200
    assert second_scan.json()["product"]["id"] == product["id"]


def test_invalid_qr_tokens_are_not_resolved(client):
    response = client.get("/api/v1/public/qr/racks/not-a-valid-token")
    assert response.status_code == 404



def test_rack_qr_rotation_invalidates_old_token(client):
    seller_headers, _product = seller_with_product(client, "Rotate Shop")
    rack = client.post(
        "/api/v1/seller/qr-shop/racks",
        json={"name": "Rack Rotate"},
        headers=seller_headers,
    ).json()
    old_token = rack["qr_path"].rsplit("/", 1)[-1]
    rotated = client.post(
        f"/api/v1/seller/qr-shop/racks/{rack['id']}/rotate-qr",
        headers=seller_headers,
    )
    assert rotated.status_code == 200, rotated.text
    new_token = rotated.json()["qr_path"].rsplit("/", 1)[-1]
    assert new_token != old_token
    assert client.get(f"/api/v1/public/qr/racks/{old_token}").status_code == 404
    assert client.get(f"/api/v1/public/qr/racks/{new_token}").status_code == 200


def test_product_qr_can_be_revoked(client):
    seller_headers, product = seller_with_product(client, "Revoke Shop")
    created = client.post(
        f"/api/v1/seller/qr-shop/products/{product['id']}/qr",
        json={},
        headers=seller_headers,
    )
    assert created.status_code == 201, created.text
    token = created.json()["qr_path"].rsplit("/", 1)[-1]
    revoked = client.delete(
        f"/api/v1/seller/qr-shop/products/{product['id']}/qr/{created.json()['id']}",
        headers=seller_headers,
    )
    assert revoked.status_code == 204
    assert client.get(f"/api/v1/public/qr/products/{token}").status_code == 404

def test_public_product_qr_exposes_only_published_seller_checkout(client):
    seller_headers, product = seller_with_product(client, "QR Checkout Shop")
    website = client.post(
        "/api/v1/seller/website",
        json={"name": "QR Checkout Shop", "slug": "qr-checkout-shop", "mode": "minuteway", "accept_orders": True},
        headers=seller_headers,
    )
    assert website.status_code == 201, website.text
    published = client.post("/api/v1/seller/website/publish", headers=seller_headers)
    assert published.status_code == 200, published.text

    created = client.post(
        f"/api/v1/seller/qr-shop/products/{product['id']}/qr",
        json={},
        headers=seller_headers,
    )
    assert created.status_code == 201, created.text
    token = created.json()["qr_path"].rsplit("/", 1)[-1]
    public = client.get(f"/api/v1/public/qr/products/{token}")
    assert public.status_code == 200, public.text
    assert public.json()["website"] == {
        "slug": "qr-checkout-shop",
        "mode": "minuteway",
        "accept_orders": True,
        "checkout_enabled": True,
    }
