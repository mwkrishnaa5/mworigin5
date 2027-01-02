"""WhatsApp Cloud API adapter using encrypted seller-owned credentials."""
import re

import httpx
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import ServiceUnavailable, ValidationError
from app.models import WhatsAppConnection


def _credentials(db: Session, seller_id: str) -> tuple[str, str]:
    row = db.query(WhatsAppConnection).filter(
        WhatsAppConnection.seller_id == seller_id,
        WhatsAppConnection.mode == "cloud_api",
        WhatsAppConnection.status.in_(("configured", "verified")),
    ).first()
    if not row or not row.provider_phone_number_id or not row.provider_access_token_encrypted:
        raise ServiceUnavailable("Seller WhatsApp Cloud API credentials are not configured")
    if not settings.business_data_encryption_key:
        raise ServiceUnavailable("WhatsApp credential encryption key is unavailable")
    try:
        token = Fernet(settings.business_data_encryption_key.encode()).decrypt(
            row.provider_access_token_encrypted.encode()
        ).decode()
    except (InvalidToken, ValueError) as exc:
        raise ServiceUnavailable("Stored WhatsApp credentials cannot be decrypted") from exc
    return row.provider_phone_number_id, token


def send_template(
    db: Session,
    seller_id: str,
    recipient: str,
    template_name: str,
    language: str,
    body_parameters: list[str],
) -> dict:
    phone_number_id, token = _credentials(db, seller_id)
    if not re.fullmatch(r"[a-z0-9_]{2,128}", template_name):
        raise ValidationError("Template name must be a lowercase approved WhatsApp template name")
    if not re.fullmatch(r"[a-z]{2,3}(?:_[A-Z]{2})?", language):
        raise ValidationError("Invalid WhatsApp template language code")
    digits = re.sub(r"\D", "", recipient)
    if not 8 <= len(digits) <= 15:
        raise ValidationError("Customer phone number is invalid")
    body = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": digits,
        "type": "template",
        "template": {
            "name": template_name,
            "language": {"code": language},
            "components": [{
                "type": "body",
                "parameters": [{"type": "text", "text": str(value)[:1024]} for value in body_parameters],
            }],
        },
    }
    version = settings.whatsapp_graph_version.strip()
    if not re.fullmatch(r"v\d+\.\d+", version):
        raise ServiceUnavailable("WhatsApp Graph API version is invalid")
    try:
        response = httpx.post(
            f"https://graph.facebook.com/{version}/{phone_number_id}/messages",
            headers={"Authorization": f"Bearer {token}"},
            json=body,
            timeout=15.0,
        )
        response.raise_for_status()
        result = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ServiceUnavailable("WhatsApp Cloud API send failed; verify template approval and recipient opt-in") from exc
    messages = result.get("messages") if isinstance(result, dict) else None
    message_id = str(messages[0].get("id", "")) if messages else ""
    if not message_id:
        raise ServiceUnavailable("WhatsApp Cloud API did not return a message ID")
    return {"message_id": message_id, "recipient": digits, "template": template_name}


def send_text(db: Session, seller_id: str, recipient: str, message: str) -> dict:
    """Send a free-form reply; Meta enforces its 24-hour customer-service window."""
    phone_number_id, token = _credentials(db, seller_id)
    digits = re.sub(r"\D", "", recipient)
    text = message.strip()
    if not 8 <= len(digits) <= 15:
        raise ValidationError("Customer phone number is invalid")
    if not text or len(text) > 4096:
        raise ValidationError("WhatsApp reply must contain 1–4096 characters")
    version = settings.whatsapp_graph_version.strip()
    if not re.fullmatch(r"v\d+\.\d+", version):
        raise ServiceUnavailable("WhatsApp Graph API version is invalid")
    try:
        response = httpx.post(
            f"https://graph.facebook.com/{version}/{phone_number_id}/messages",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": digits,
                "type": "text",
                "text": {"preview_url": False, "body": text},
            },
            timeout=15.0,
        )
        response.raise_for_status()
        result = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ServiceUnavailable("WhatsApp reply failed; use an approved template outside the 24-hour window") from exc
    messages = result.get("messages") if isinstance(result, dict) else None
    message_id = str(messages[0].get("id", "")) if messages else ""
    if not message_id:
        raise ServiceUnavailable("WhatsApp Cloud API did not return a message ID")
    return {"message_id": message_id, "recipient": digits}


def verify_account(db: Session, seller_id: str, waba_id: str) -> dict:
    """Read Meta phone registration and approved template state without exposing credentials."""
    phone_number_id, token = _credentials(db, seller_id)
    if not waba_id.strip():
        raise ValidationError("WhatsApp Business Account ID is required for verification")
    version = settings.whatsapp_graph_version.strip()
    if not re.fullmatch(r"v\\d+\\.\\d+", version):
        raise ServiceUnavailable("WhatsApp Graph API version is invalid")
    headers = {"Authorization": f"Bearer {token}"}
    try:
        phone_response = httpx.get(
            f"https://graph.facebook.com/{version}/{phone_number_id}",
            headers=headers,
            params={"fields": "verified_name,code_verification_status,display_phone_number,quality_rating,status"},
            timeout=15.0,
        )
        phone_response.raise_for_status()
        phone_data = phone_response.json()
        templates_response = httpx.get(
            f"https://graph.facebook.com/{version}/{waba_id}/message_templates",
            headers=headers,
            params={"fields": "name,status,language,category", "limit": 100},
            timeout=15.0,
        )
        templates_response.raise_for_status()
        templates_data = templates_response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ServiceUnavailable("Meta account verification failed; check app permissions and WABA access") from exc
    templates = [
        {
            "name": str(row.get("name", "")),
            "status": str(row.get("status", "")),
            "language": str(row.get("language", "")),
            "category": str(row.get("category", "")),
        }
        for row in templates_data.get("data", [])
        if isinstance(row, dict)
    ]
    approved = [row for row in templates if row["status"].upper() == "APPROVED"]
    phone_verified = (
        str(phone_data.get("status", "")).upper() == "CONNECTED"
        and str(phone_data.get("code_verification_status", "")).upper() == "VERIFIED"
    )
    return {
        "phone_number_id": phone_number_id,
        "display_phone_number": str(phone_data.get("display_phone_number", "")),
        "verified_name": str(phone_data.get("verified_name", "")),
        "phone_status": str(phone_data.get("status", "")),
        "code_verification_status": str(phone_data.get("code_verification_status", "")),
        "quality_rating": str(phone_data.get("quality_rating", "")),
        "phone_verified": phone_verified,
        "approved_templates": approved,
        "templates": templates,
    }
