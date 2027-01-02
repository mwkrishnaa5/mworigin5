"""Cryptographic verification helpers for external provider callbacks.

These helpers intentionally do not mark an order paid by themselves. Callers
must additionally validate the provider event type, merchant/order mapping,
amount, currency, and idempotency before applying business state changes.
"""
import hashlib
import hmac
import json
from typing import Any


class ProviderSignatureError(ValueError):
    """Raised when a provider callback cannot be authenticated."""


def verify_razorpay_webhook(raw_body: bytes, signature: str, secret: str) -> dict[str, Any]:
    if not secret:
        raise ProviderSignatureError("Razorpay webhook secret is not configured")
    if not signature or len(signature) != 64:
        raise ProviderSignatureError("Missing or malformed Razorpay signature")
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature.lower()):
        raise ProviderSignatureError("Invalid Razorpay webhook signature")
    try:
        payload = json.loads(raw_body)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProviderSignatureError("Invalid Razorpay webhook JSON") from exc
    if not isinstance(payload, dict):
        raise ProviderSignatureError("Invalid Razorpay webhook payload")
    return payload


def verify_meta_appsecret_proof(raw_body: bytes, signature_header: str, app_secret: str) -> bool:
    """Verify Meta's X-Hub-Signature-256 header against the exact raw body."""
    if not app_secret or not signature_header.startswith("sha256="):
        return False
    supplied = signature_header.removeprefix("sha256=").strip()
    expected = hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return len(supplied) == 64 and hmac.compare_digest(expected, supplied)


def verify_shared_secret_token(supplied: str, expected: str) -> bool:
    """Constant-time comparison for providers using a configured shared token."""
    if not supplied or not expected:
        return False
    return hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))
