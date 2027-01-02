"""Shiprocket API adapter with encrypted per-seller credentials and legacy global fallback."""
from typing import Any
import json

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

import httpx

from app.core.config import settings
from app.core.errors import ServiceUnavailable
from app.models import IntegrationConnection


def _credentials(db: Session | None = None, seller_id: str | None = None) -> tuple[str, str, str]:
    if db is not None and seller_id:
        connection = db.query(IntegrationConnection).filter(
            IntegrationConnection.seller_id == seller_id,
            IntegrationConnection.provider == "shiprocket",
        ).first()
        if connection:
            if connection.status != "configured":
                raise ServiceUnavailable("This seller Shiprocket account is disconnected")
            encrypted = str((connection.config or {}).get("credentials_encrypted", ""))
            if not encrypted or not settings.business_data_encryption_key:
                raise ServiceUnavailable("Seller Shiprocket credentials cannot be decrypted")
            try:
                raw = Fernet(settings.business_data_encryption_key.encode()).decrypt(encrypted.encode())
                credentials = json.loads(raw.decode())
            except (InvalidToken, ValueError, TypeError) as exc:
                raise ServiceUnavailable("Seller Shiprocket credentials are invalid") from exc
            email = str(credentials.get("email", "")).strip()
            password = str(credentials.get("password", ""))
            base_url = settings.shiprocket_base_url.rstrip("/")
            if email and password and base_url.startswith("https://"):
                return email, password, base_url
            raise ServiceUnavailable("Seller Shiprocket account configuration is incomplete")
    email = settings.shiprocket_email.strip()
    password = settings.shiprocket_password
    base_url = settings.shiprocket_base_url.rstrip("/")
    if not email or not password:
        raise ServiceUnavailable("Shiprocket is not configured for this seller")
    if not base_url.startswith("https://"):
        raise ServiceUnavailable("Shiprocket base URL must use HTTPS")
    return email, password, base_url


def _request(method: str, path: str, *, body: dict | None = None, db: Session | None = None, seller_id: str | None = None) -> dict[str, Any]:
    email, password, base_url = _credentials(db, seller_id)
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


def create_shipment(order: dict, items: list[dict], pickup_location: str = "Primary", *, db: Session | None = None, seller_id: str | None = None) -> dict:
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
        "payment_method": "COD" if order["payment_method"] == "cod" else "Prepaid",
        "sub_total": order["subtotal_rupees"],
        "cod_amount": order["total_rupees"] if order["payment_method"] == "cod" else 0,
        "length": 10,
        "breadth": 10,
        "height": 10,
        "weight": 0.5,
    }
    return _request("POST", "/orders/create/adhoc", body=body, db=db, seller_id=seller_id)


def assign_awb(shipment_id: int, courier_id: int | None = None, *, db: Session | None = None, seller_id: str | None = None) -> dict:
    body: dict[str, Any] = {"shipment_id": shipment_id}
    if courier_id is not None:
        body["courier_id"] = courier_id
    return _request("POST", "/courier/assign/awb", body=body, db=db, seller_id=seller_id)


def track_awb(awb: str, *, db: Session | None = None, seller_id: str | None = None) -> dict:
    return _request("GET", f"/courier/track/awb/{awb}", db=db, seller_id=seller_id)


def create_return(order: dict, items: list[dict], pickup_location: str = "Primary", *, db: Session | None = None, seller_id: str | None = None) -> dict:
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
    return _request("POST", "/orders/create/return", body=body, db=db, seller_id=seller_id)
