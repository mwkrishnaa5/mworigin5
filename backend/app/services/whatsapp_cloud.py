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
        WhatsAppConnection.status == "configured",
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
    digits = re.sub(r"\\D", "", recipient)
    text = message.strip()
    if not 8 <= len(digits) <= 15:
        raise ValidationError("Customer phone number is invalid")
    if not text or len(text) > 4096:
        raise ValidationError("WhatsApp reply must contain 1–4096 characters")
    version = settings.whatsapp_graph_version.strip()
    if not re.fullmatch(r"v\\d+\\.\\d+", version):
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
