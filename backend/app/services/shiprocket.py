"""Shiprocket API adapter. Credentials are read only from server configuration."""
from typing import Any

import httpx

from app.core.config import settings
from app.core.errors import ServiceUnavailable


def _credentials() -> tuple[str, str, str]:
    email = settings.shiprocket_email.strip()
    password = settings.shiprocket_password
    base_url = settings.shiprocket_base_url.rstrip("/")
    if not email or not password:
        raise ServiceUnavailable("Shiprocket is not configured for this environment")
    if not base_url.startswith("https://"):
        raise ServiceUnavailable("Shiprocket base URL must use HTTPS")
    return email, password, base_url


def _request(method: str, path: str, *, body: dict | None = None) -> dict[str, Any]:
    email, password, base_url = _credentials()
    try:
        login = httpx.post(
            f"{base_url}/auth/login",
            json={"email": email, "password": password},
            timeout=15.0,
        )
        login.raise_for_status()
        token = str(login.json().get("token", ""))
        if not token:
            raise ServiceUnavailable("Shiprocket authentication returned no token")
        response = httpx.request(
            method,
            f"{base_url}{path}",
            headers={"Authorization": f"Bearer {token}"},
            json=body,
            timeout=20.0,
        )
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ServiceUnavailable("Shiprocket returned an invalid response")
        return data
    except ServiceUnavailable:
        raise
    except (httpx.HTTPError, ValueError) as exc:
        raise ServiceUnavailable("Shiprocket request failed; verify provider account and shipment status") from exc


def create_shipment(order: dict, items: list[dict], pickup_location: str = "Primary") -> dict:
    if not items:
        raise ServiceUnavailable("Cannot book a shipment without order items")
    body = {
        "order_id": order["number"],
        "order_date": order["order_date"],
        "pickup_location": pickup_location,
        "billing_customer_name": order["customer_name"],
        "billing_last_name": "",
        "billing_address": order["address"],
        "billing_city": order["city"],
        "billing_pincode": order["pincode"],
        "billing_state": order["state"],
        "billing_country": "India",
        "billing_email": order["email"],
        "billing_phone": order["phone"],
        "shipping_is_billing": True,
        "order_items": items,
        "payment_method": "Prepaid" if order["payment_status"] == "paid" else "COD",
        "sub_total": order["subtotal_rupees"],
        "cod_amount": order["subtotal_rupees"] if order["payment_status"] != "paid" else 0,
        "length": 10,
        "breadth": 10,
        "height": 10,
        "weight": 0.5,
    }
    return _request("POST", "/orders/create/adhoc", body=body)


def assign_awb(shipment_id: int, courier_id: int | None = None) -> dict:
    body: dict[str, Any] = {"shipment_id": shipment_id}
    if courier_id is not None:
        body["courier_id"] = courier_id
    return _request("POST", "/courier/assign/awb", body=body)


def track_awb(awb: str) -> dict:
    return _request("GET", f"/courier/track/awb/{awb}")


def create_return(order: dict, items: list[dict], pickup_location: str = "Primary") -> dict:
    body = {
        "order_id": f"R-{order['number']}",
        "order_date": order["order_date"],
        "pickup_customer_name": order["customer_name"],
        "pickup_address": order["address"],
        "pickup_city": order["city"],
        "pickup_pincode": order["pincode"],
        "pickup_state": order["state"],
        "pickup_country": "India",
        "pickup_email": order["email"],
        "pickup_phone": order["phone"],
        "shipping_customer_name": order["customer_name"],
        "shipping_address": order["address"],
        "shipping_city": order["city"],
        "shipping_pincode": order["pincode"],
        "shipping_state": order["state"],
        "shipping_country": "India",
        "shipping_email": order["email"],
        "shipping_phone": order["phone"],
        "order_items": items,
        "payment_method": "Prepaid",
        "sub_total": order["subtotal_rupees"],
        "length": 10,
        "breadth": 10,
        "height": 10,
        "weight": 0.5,
        "pickup_location": pickup_location,
    }
    return _request("POST", "/orders/create/return", body=body)
