import hashlib
import hmac
import json
import re
import secrets
import smtplib
import socket
import struct
import base64
from dataclasses import dataclass
from difflib import SequenceMatcher
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Literal, Protocol
from urllib.parse import urlparse

import httpx
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings
from app.core.errors import NotFound, ServiceUnavailable, ValidationError

GSTIN_PATTERN = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_BASE36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_DOCUMENT_TYPES = {
    "gst_certificate",
    "business_registration",
    "pan",
    "bank_statement",
    "utility_bill",
    "representative_identity",
    "other",
}


@dataclass(frozen=True)
class GSTProviderResult:
    status: Literal["received", "api_unavailable"]
    provider_name: str
    raw_response: dict[str, Any]
    taxpayer_record: dict[str, Any]


class GSTProvider(Protocol):
    def lookup(self, gstin: str) -> GSTProviderResult: ...


class ConfiguredGSTProvider:
    """Adapter contract: return normalized taxpayer fields from an authorized HTTPS provider."""

    def lookup(self, gstin: str) -> GSTProviderResult:
        if not (
            settings.gst_provider_url
            and settings.gst_provider_api_key
            and settings.gst_provider_name
        ):
            return GSTProviderResult("api_unavailable", "", {}, {})
        parsed = urlparse(settings.gst_provider_url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ServiceUnavailable("GST provider endpoint must be configured as HTTPS")
        try:
            response = httpx.post(
                settings.gst_provider_url,
                json={"gstin": gstin},
                headers={"Authorization": f"Bearer {settings.gst_provider_api_key}"},
                timeout=httpx.Timeout(8.0, connect=3.0),
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError):
            return GSTProviderResult("api_unavailable", settings.gst_provider_name, {}, {})
        if not isinstance(payload, dict) or not isinstance(payload.get("gstin"), str):
            return GSTProviderResult("api_unavailable", settings.gst_provider_name, {}, {})
        fields = (
            "gstin",
            "legal_name",
            "trade_name",
            "status",
            "constitution",
            "taxpayer_type",
            "registration_date",
            "principal_place_of_business",
            "pan",
            "provider_reference_id",
            "provider_response_at",
        )
        record = {
            key: str(payload[key])
            for key in fields
            if payload.get(key) is not None and isinstance(payload[key], (str, int, float))
        }
        return GSTProviderResult(
            "received",
            settings.gst_provider_name,
            payload,
            record,
        )


def gst_provider_lookup(gstin: str) -> GSTProviderResult:
    return ConfiguredGSTProvider().lookup(gstin)


def _fernet() -> Fernet:
    key = settings.business_data_encryption_key
    if not key:
        key = base64.urlsafe_b64encode(hashlib.sha256(settings.secret_key.encode()).digest())
    try:
        return Fernet(key.encode() if isinstance(key, str) else key)
    except (ValueError, TypeError) as exc:
        raise ServiceUnavailable("Verification-data encryption is not configured correctly") from exc


def encrypt_text(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt_text(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode()).decode()
    except (InvalidToken, ValueError) as exc:
        raise ServiceUnavailable("Verification data cannot be decrypted; check the encryption key") from exc


def encrypt_json(value: dict) -> str:
    return encrypt_text(json.dumps(value, separators=(",", ":"), sort_keys=True))


def decrypt_json(value: str) -> dict:
    return json.loads(decrypt_text(value)) if value else {}


def normalize_gstin(value: str) -> str:
    return value.strip().upper()


def valid_gstin(value: str) -> bool:
    gstin = normalize_gstin(value)
    if not GSTIN_PATTERN.fullmatch(gstin):
        return False
    state_code = int(gstin[:2])
    if not (1 <= state_code <= 38 or state_code in {97, 99}):
        return False
    total = 0
    factor = 2
    for character in reversed(gstin[:-1]):
        product = _BASE36.index(character) * factor
        total += product // 36 + product % 36
        factor = 1 if factor == 2 else 2
    check_character = _BASE36[(36 - total % 36) % 36]
    return hmac.compare_digest(check_character, gstin[-1])


def _normalized_text(value: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value.lower()).split())


def _similar(left: str, right: str, threshold: float = 0.78) -> bool:
    a, b = _normalized_text(left), _normalized_text(right)
    return bool(a and b and SequenceMatcher(None, a, b).ratio() >= threshold)


def match_gst_record(
    gstin: str,
    seller_data: dict,
    record: dict,
    submitted_pan: str = "",
) -> tuple[str, dict]:
    matches = {
        "gstin": normalize_gstin(gstin) == normalize_gstin(str(record.get("gstin", ""))),
        "legal_name": _similar(str(record.get("legal_name", "")), str(seller_data.get("business_name", ""))),
        "trade_name": (
            _similar(str(record.get("trade_name", "")), str(seller_data.get("store_name", "")))
            if record.get("trade_name") and seller_data.get("store_name")
            else None
        ),
        "pan": (
            str(record.get("pan", "")).strip().upper() == normalize_gstin(gstin)[2:12]
            if record.get("pan")
            else None
        ),
        "submitted_pan": (
            submitted_pan.strip().upper() == normalize_gstin(gstin)[2:12]
            if submitted_pan
            else None
        ),
        "constitution": (
            _similar(str(record.get("constitution", "")), str(seller_data.get("business_type", "")), 0.68)
            if record.get("constitution")
            else None
        ),
        "address": (
            _similar(
                str(record.get("principal_place_of_business", "")),
                str(seller_data.get("operational_address", "")),
                0.72,
            )
            if record.get("principal_place_of_business") and not seller_data.get("use_registered_address")
            else None
        ),
        "registration_status": str(record.get("status", "")).strip().lower()
        in {"active", "regular", "composition"},
    }
    if not matches["registration_status"]:
        return "inactive_registration", matches
    if not matches["gstin"] or matches["pan"] is False or matches["submitted_pan"] is False:
        return "mismatch", matches
    compared = [value for value in matches.values() if value is not None]
    if all(compared):
        return "exact_match", matches
    if matches["legal_name"] or matches["trade_name"] or matches["address"]:
        return "partial_match", matches
    return "mismatch", matches


def new_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def otp_hash(user_id: str, channel: str, code: str) -> str:
    message = f"business-verification:{user_id}:{channel}:{code}".encode()
    return hmac.new(settings.secret_key.encode(), message, hashlib.sha256).hexdigest()


def send_otp(destination: str, channel: str, code: str) -> None:
    body = f"Your MinuteWay business verification code is {code}. It expires in 10 minutes."
    if channel.endswith("email"):
        if not settings.smtp_host:
            raise ServiceUnavailable("Email delivery is not configured")
        message = EmailMessage()
        message["Subject"] = "MinuteWay business verification code"
        message["From"] = settings.smtp_from
        message["To"] = destination
        message.set_content(body)
        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
                smtp.starttls()
                if settings.smtp_user:
                    smtp.login(settings.smtp_user, settings.smtp_password)
                smtp.send_message(message)
        except (OSError, smtplib.SMTPException) as exc:
            raise ServiceUnavailable("Email delivery is temporarily unavailable") from exc
        return
    if not (settings.sms_provider_url and settings.sms_provider_token):
        raise ServiceUnavailable("Phone verification is unavailable because SMS delivery is not configured")
    try:
        response = httpx.post(
            settings.sms_provider_url,
            json={"to": destination, "message": body},
            headers={"Authorization": f"Bearer {settings.sms_provider_token}"},
            timeout=httpx.Timeout(8.0, connect=3.0),
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise ServiceUnavailable("SMS delivery is temporarily unavailable") from exc


def _scan_with_clamav(data: bytes) -> str:
    if not settings.clamav_host:
        if settings.environment.lower() in {"prod", "production"}:
            raise ServiceUnavailable("Malware scanning is not configured")
        return "not_configured"
    try:
        with socket.create_connection((settings.clamav_host, settings.clamav_port), timeout=5) as client:
            client.sendall(b"zINSTREAM\0")
            for offset in range(0, len(data), 64 * 1024):
                chunk = data[offset : offset + 64 * 1024]
                client.sendall(struct.pack("!I", len(chunk)) + chunk)
            client.sendall(struct.pack("!I", 0))
            result = client.recv(4096).decode(errors="replace").strip("\0 ")
    except OSError as exc:
        raise ServiceUnavailable("Malware scanning is temporarily unavailable") from exc
    if result.endswith("OK"):
        return "clean"
    if "FOUND" in result:
        raise ValidationError("The uploaded file did not pass malware scanning")
    raise ServiceUnavailable("Malware scanner returned an unexpected response")


def save_private_document(
    seller_id: str, filename: str, data: bytes, content_type: str
) -> tuple[str, str]:
    filename = Path(filename).name[:255] or "document"
    signature_types = [
        (b"%PDF-", "application/pdf", ".pdf"),
        (b"\xFF\xD8\xFF", "image/jpeg", ".jpg"),
        (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    ]
    detected = next((item for item in signature_types if data.startswith(item[0])), None)
    if not detected or detected[1] != content_type:
        raise ValidationError("Upload a valid PDF, JPEG or PNG document")
    if len(data) > settings.max_upload_bytes:
        raise ValidationError("Document exceeds the allowed upload size")
    scan_status = _scan_with_clamav(data)
    from app.core.utils import new_id

    relative = f"verification-private/{seller_id}/{new_id()}{detected[2]}.enc"
    target = Path(settings.upload_dir) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.parent.chmod(0o700)
    encrypted = _fernet().encrypt(data)
    target.write_bytes(encrypted)
    target.chmod(0o600)
    return relative, scan_status


def read_private_document(storage_key: str, seller_id: str) -> tuple[bytes, str]:
    expected_prefix = f"verification-private/{seller_id}/"
    if not storage_key.startswith(expected_prefix) or ".." in Path(storage_key).parts:
        raise NotFound("Verification document not found")
    root = Path(settings.upload_dir).resolve()
    target = (root / storage_key).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise NotFound("Verification document not found")
    try:
        data = _fernet().decrypt(target.read_bytes())
    except InvalidToken as exc:
        raise ServiceUnavailable("Verification document could not be decrypted") from exc
    content_type = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".png": "image/png"}
    suffix = target.name.removesuffix(".enc")[-4:]
    return data, content_type.get(suffix, "application/octet-stream")


def delete_private_document(storage_key: str, seller_id: str) -> None:
    expected_prefix = f"verification-private/{seller_id}/"
    if not storage_key.startswith(expected_prefix) or ".." in Path(storage_key).parts:
        raise NotFound("Verification document not found")
    root = Path(settings.upload_dir).resolve()
    target = (root / storage_key).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise NotFound("Verification document not found")
    target.unlink()


def delete_private_document(storage_key: str, seller_id: str) -> None:
    expected_prefix = f"verification-private/{seller_id}/"
    if not storage_key.startswith(expected_prefix) or ".." in Path(storage_key).parts:
        raise NotFound("Verification document not found")
    root = Path(settings.upload_dir).resolve()
    target = (root / storage_key).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise NotFound("Verification document not found")
    target.unlink()


def valid_document_type(value: str) -> bool:
    return value in _DOCUMENT_TYPES
