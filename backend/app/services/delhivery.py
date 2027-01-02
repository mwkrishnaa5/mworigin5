"""Delhivery B2C booking and tracking adapter.

Uses seller-independent platform credentials; do not mark delivery complete from
an unauthenticated client request. Carrier callbacks are authenticated separately.
"""
from typing import Any
import json

import httpx

from app.core.config import settings
from app.core.errors import ServiceUnavailable


def _base() -> str:
    if not settings.delhivery_api_token:
        raise ServiceUnavailable("Delhivery API token is not configured")
    base = settings.delhivery_base_url.rstrip("/")
    if not base.startswith("https://"):
        raise ServiceUnavailable("Delhivery API must use HTTPS")
    return base


def create_shipment(order: dict[str, Any], items: list[dict[str, Any]], pickup_location: str) -> dict[str, Any]:
    if not items:
        raise ServiceUnavailable("Cannot book a Delhivery shipment without order items")
    if not pickup_location.strip():
        raise ServiceUnavailable("A Delhivery pickup location is required")
    base = _base()
    payment_mode = "COD" if order.get("payment_method") == "cod" else "Pre-paid"
    shipment = {
        "name": order["customer_name"],
        "add": order["address"],
        "pin": order["pincode"],
        "city": order["city"],
        "state": order["state"],
        "country": "India",
        "phone": order["phone"],
        "order": order["number"],
        "payment_mode": payment_mode,
        "cod_amount": order["total_rupees"] if payment_mode == "COD" else 0,
        "total_amount": order["total_rupees"],
        "products_desc": ", ".join(row["name"] for row in items)[:250],
        "quantity": sum(int(row["units"]) for row in items),
        "weight": float(order.get("weight_kg") or 0.5),
        "shipping_mode": "Surface",
    }
    body = {"pickup_location": {"name": pickup_location}, "shipments": [shipment]}
    try:
        response = httpx.post(
            f"{base}/api/cmu/create.json",
            headers={"Authorization": f"Token {settings.delhivery_api_token}"},
            data={"format": "json", "data": json.dumps(body)},
            timeout=25.0,
        )
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ServiceUnavailable("Delhivery returned an invalid booking response")
    except (httpx.HTTPError, ValueError) as exc:
        raise ServiceUnavailable("Delhivery booking failed; verify pickup location and account configuration") from exc
    rows = data.get("packages") or []
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list):
        rows = []
    waybill = str(rows[0].get("waybill", "")) if rows and isinstance(rows[0], dict) else ""
    if not waybill:
        raise ServiceUnavailable("Delhivery did not return a waybill")
    return {"shipment_id": waybill, "waybill": waybill, "tracking_url": f"https://www.delhivery.com/track/package/{waybill}"}


def track_shipment(waybill: str) -> dict[str, Any]:
    if not waybill.strip():
        raise ServiceUnavailable("A Delhivery waybill is required")
    base = _base()
    try:
        response = httpx.get(
            f"{base}/api/v1/packages/json/",
            headers={"Authorization": f"Token {settings.delhivery_api_token}"},
            params={"waybill": waybill},
            timeout=20.0,
        )
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ServiceUnavailable("Delhivery returned an invalid tracking response")
    except (httpx.HTTPError, ValueError) as exc:
        raise ServiceUnavailable("Delhivery tracking lookup failed") from exc
    shipments = data.get("ShipmentData", [])
    shipment = shipments[0].get("Shipment", {}) if shipments else {}
    status = shipment.get("Status", {}) if isinstance(shipment, dict) else {}
    return {
        "waybill": waybill,
        "status": str(status.get("Status", ""))[:80] if isinstance(status, dict) else "",
        "status_type": str(status.get("StatusType", ""))[:30] if isinstance(status, dict) else "",
        "status_date": str(status.get("StatusDateTime", ""))[:50] if isinstance(status, dict) else "",
    }
