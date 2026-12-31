import hashlib
import hmac
import json
import math
import secrets
from datetime import timedelta, timezone
from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.core.deps import CurrentAdmin, CurrentSeller, CurrentUser
from app.core.errors import Conflict, Forbidden, NotFound, RateLimited, ValidationError
from app.core.rate_limit import client_key, limiter
from app.core.utils import new_id, paginate, utcnow
from app.models import (
    Seller,
    User,
    VerificationConsent,
    VerificationDocument,
    VerificationHistory,
    VerificationLookup,
    VerificationOTP,
    VerificationOwnershipAttempt,
    VerificationRequest,
)
from app.schemas.models import (
    VerificationAdminActionIn,
    VerificationApplicationIn,
    VerificationConsentIn,
    VerificationOTPRequestIn,
    VerificationOTPVerifyIn,
    VerificationDocumentType,
)
from app.services import audit
from app.services.business_verification import (
    decrypt_json,
    decrypt_text,
    delete_private_document,
    encrypt_json,
    encrypt_text,
    gst_provider_lookup,
    match_gst_record,
    new_otp,
    normalize_gstin,
    otp_hash,
    read_private_document,
    save_private_document,
    send_otp,
    valid_document_type,
    valid_gstin,
)
from app.services.notifications import notify, notify_admins

seller_router = APIRouter(prefix="/seller/verification", tags=["seller-verification"])
admin_router = APIRouter(prefix="/admin/business-verifications", tags=["admin-verification"])
_CONSENT_TEXT_VERSION = "2026-12"
_OTP_RESEND_COOLDOWN_SECONDS = 60


def _record_history(
    db: Session,
    row: VerificationRequest,
    actor_id: str | None,
    event_type: str,
    reason: str = "",
    metadata: dict | None = None,
    new_status: str | None = None,
) -> None:
    previous = row.onboarding_status
    if new_status:
        row.onboarding_status = new_status
    db.add(
        VerificationHistory(
            verification_id=row.id,
            actor_user_id=actor_id,
            event_type=event_type,
            from_status=previous,
            to_status=row.onboarding_status,
            reason=reason,
            metadata_json=metadata or {},
        )
    )


def _latest_application(db: Session, seller_id: str) -> VerificationRequest | None:
    return (
        db.query(VerificationRequest)
        .filter(VerificationRequest.seller_id == seller_id)
        .order_by(VerificationRequest.created_at.desc(), VerificationRequest.id.desc())
        .first()
    )


def _require_application(db: Session, seller: Seller, user: User) -> VerificationRequest:
    row = _latest_application(db, seller.id)
    if row:
        return row
    row = VerificationRequest(seller_id=seller.id, status="draft", onboarding_status="draft")
    db.add(row)
    db.flush()
    _record_history(db, row, user.id, "draft_created")
    db.commit()
    db.refresh(row)
    return row


def _government_record(db: Session, row: VerificationRequest) -> dict:
    lookup = (
        db.query(VerificationLookup)
        .filter(VerificationLookup.verification_id == row.id)
        .order_by(VerificationLookup.retrieved_at.desc())
        .first()
    )
    if not lookup or not lookup.response_ciphertext:
        return {}
    raw = json.loads(decrypt_text(lookup.response_ciphertext))
    return {
        key: raw.get(key)
        for key in (
            "legal_name", "trade_name", "gstin", "status", "constitution",
            "taxpayer_type", "registration_date", "principal_place_of_business",
            "provider_reference_id", "provider_response_at",
        )
        if raw.get(key) is not None
    }


def _lookup_matches(db: Session, row: VerificationRequest) -> dict:
    lookup = (
        db.query(VerificationLookup)
        .filter(VerificationLookup.verification_id == row.id)
        .order_by(VerificationLookup.retrieved_at.desc())
        .first()
    )
    return lookup.match_results if lookup else {}


def _duplicate_gstin(db: Session, seller: Seller, gstin: str) -> bool:
    if not gstin:
        return False
    return bool(
        db.query(Seller.id)
        .filter(Seller.gstin == gstin, Seller.id != seller.id)
        .first()
        or db.query(VerificationRequest.id)
        .filter(
            VerificationRequest.gstin == gstin,
            VerificationRequest.seller_id != seller.id,
        )
        .first()
    )


def _serialize_application(
    db: Session,
    row: VerificationRequest,
    seller: Seller,
    user: User,
    include_identifier: bool = False,
) -> dict:
    data = decrypt_json(row.application_data_ciphertext)
    documents = (
        db.query(VerificationDocument)
        .filter(VerificationDocument.verification_id == row.id)
        .order_by(VerificationDocument.uploaded_at.desc())
        .all()
    )
    history = (
        db.query(VerificationHistory)
        .filter(VerificationHistory.verification_id == row.id)
        .order_by(VerificationHistory.created_at.asc())
        .all()
    )
    history_actor_ids = {item.actor_user_id for item in history if item.actor_user_id}
    history_actors = (
        {
            actor.id: actor.name
            for actor in db.query(User).filter(User.id.in_(history_actor_ids)).all()
        }
        if history_actor_ids
        else {}
    )
    reviewer = db.get(User, row.reviewer_id) if row.reviewer_id else None
    consents = (
        db.query(VerificationConsent)
        .filter(VerificationConsent.verification_id == row.id)
        .order_by(VerificationConsent.granted_at.desc())
        .all()
    )
    return {
        "id": row.id,
        "seller_id": seller.id,
        "seller_name": seller.business_name,
        "seller_status": seller.verification_status,
        "status": row.onboarding_status,
        "legacy_status": row.status,
        "business_type": row.business_type,
        "registration_status": row.registration_status,
        "registration_identifier_type": row.registration_identifier_type,
        "registration_identifier": (
            decrypt_text(row.registration_identifier_ciphertext)
            if include_identifier and row.registration_identifier_ciphertext
            else ""
        ),
        "gstin": row.gstin,
        "gst_lookup_status": row.gst_match_status,
        "duplicate_registration_requires_review": _duplicate_gstin(db, seller, row.gstin),
        "gst_provider": row.provider_name,
        "gst_lookup_at": row.provider_lookup_at,
        "government_record": _government_record(db, row),
        "match_results": _lookup_matches(db, row),
        "seller_data": data,
        "ownership_status": row.ownership_status,
        "ownership_method": row.ownership_method,
        "business_email_verified": row.business_email_verified,
        "business_phone_verified": row.business_phone_verified,
        "ownership_attempts": [
            {
                "method": attempt.method,
                "status": attempt.status,
                "attempted_at": attempt.attempted_at,
            }
            for attempt in db.query(VerificationOwnershipAttempt)
            .filter(VerificationOwnershipAttempt.verification_id == row.id)
            .order_by(VerificationOwnershipAttempt.attempted_at.asc())
            .all()
        ],
        "account_contacts": {
            "email": user.email,
            "email_verified": user.email_verified,
            "phone": user.phone,
            "phone_verified": user.phone_verified,
        },
        "documents": [
            {
                "id": document.id,
                "document_type": document.document_type,
                "filename": document.filename,
                "content_type": document.content_type,
                "size_bytes": document.size_bytes,
                "scan_status": document.scan_status,
                "expires_at": document.expires_at,
                "uploaded_at": document.uploaded_at,
                "url": f"/seller/verification/applications/{row.id}/documents/{document.id}",
            }
            for document in documents
        ],
        "consents": [
            {
                "consent_type": item.consent_type,
                "text_version": item.text_version,
                "granted_at": item.granted_at,
                "revoked_at": item.revoked_at,
            }
            for item in consents
        ],
        "history": [
            {
                "event_type": item.event_type,
                "from_status": item.from_status,
                "to_status": item.to_status,
                "reason": item.reason,
                "created_at": item.created_at,
                "actor_name": history_actors.get(item.actor_user_id, "System"),
            }
            for item in history
        ],
        "reviewer": {
            "name": reviewer.name if reviewer else "",
            "reviewed_at": row.reviewed_at,
        },
        "rejection_reason": row.rejection_reason,
        "submitted_at": row.submitted_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _consent_active(db: Session, row: VerificationRequest, consent_type: str) -> bool:
    consent = (
        db.query(VerificationConsent)
        .filter(
            VerificationConsent.verification_id == row.id,
            VerificationConsent.consent_type == consent_type,
        )
        .order_by(VerificationConsent.granted_at.desc())
        .first()
    )
    return bool(consent and consent.revoked_at is None)


def _perform_lookup(db: Session, row: VerificationRequest, user: User, seller: Seller) -> dict:
    limiter.check(f"verification-gst:{seller.id}", 5, 3600)
    gstin = normalize_gstin(row.gstin)
    if not valid_gstin(gstin):
        raise ValidationError("Enter a GSTIN with a valid format and checksum")
    if not _consent_active(db, row, "gst_lookup"):
        raise Forbidden("Consent is required before requesting a GST lookup")

    provider_result = gst_provider_lookup(gstin)
    status = provider_result.status
    provider_name = provider_result.provider_name
    raw = provider_result.raw_response
    record = provider_result.taxpayer_record
    duplicate = _duplicate_gstin(db, seller, gstin)
    match_results: dict = {}
    if status == "received":
        status, match_results = match_gst_record(
            gstin,
            decrypt_json(row.application_data_ciphertext),
            record,
            decrypt_text(row.registration_identifier_ciphertext)
            if row.registration_identifier_type == "pan" and row.registration_identifier_ciphertext
            else "",
        )
    else:
        status = "api_unavailable"
    if duplicate:
        match_results["duplicate_gstin"] = True
        status = "manual_review_required"
    retrieved_at = utcnow()
    lookup = VerificationLookup(
        verification_id=row.id,
        provider_name=provider_name,
        status=status,
        response_ciphertext=encrypt_text(json.dumps(raw, separators=(",", ":"), sort_keys=True))
        if raw
        else "",
        match_results=match_results,
        retrieved_at=retrieved_at,
    )
    db.add(lookup)
    previous = row.gst_match_status
    row.gstin = gstin
    row.provider_name = provider_name
    row.provider_lookup_at = retrieved_at if raw else None
    row.gst_match_status = status
    if status in {"exact_match", "partial_match"}:
        _record_history(db, row, user.id, "gst_lookup_succeeded", metadata={"status": status}, new_status="gst_verified")
    else:
        _record_history(db, row, user.id, "gst_lookup_result", metadata={"status": status})
    audit.record(
        db,
        user,
        "verification.gst_lookup",
        "verification",
        row.id,
        {"result": status, "provider": provider_name, "duplicate_gstin": bool(duplicate)},
    )
    notify(
        db,
        user.id,
        "verification.gst_lookup",
        "GST lookup updated",
        f"Provider lookup result: {status.replace('_', ' ')}.",
        "/seller/verification",
    )
    return {
        "status": status,
        "provider": provider_name,
        "retrieved_at": retrieved_at if raw else None,
        "government_record": {
            key: record.get(key)
            for key in (
                "legal_name", "trade_name", "gstin", "status", "constitution",
                "taxpayer_type", "registration_date", "principal_place_of_business",
                "provider_reference_id", "provider_response_at",
            )
            if record.get(key) is not None
        },
        "matches": match_results,
        "duplicate_registration_requires_review": bool(duplicate),
        "previous_status": previous,
    }


@seller_router.get("/application")
def get_application(seller: CurrentSeller, user: CurrentUser, db: Session = Depends(get_db)):
    row = _require_application(db, seller, user)
    return _serialize_application(db, row, seller, user, include_identifier=True)


@seller_router.post("/application/new", status_code=201)
def new_application(seller: CurrentSeller, user: CurrentUser, db: Session = Depends(get_db)):
    latest = _latest_application(db, seller.id)
    if latest and latest.onboarding_status not in {"approved", "rejected", "suspended"}:
        raise Conflict("Finish or update the current verification application first")
    row = VerificationRequest(seller_id=seller.id, status="draft", onboarding_status="draft")
    db.add(row)
    db.flush()
    _record_history(db, row, user.id, "draft_created")
    audit.record(db, user, "verification.application_created", "verification", row.id)
    db.commit()
    db.refresh(row)
    return _serialize_application(db, row, seller, user, include_identifier=True)


@seller_router.put("/application")
def save_application(
    payload: VerificationApplicationIn,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    row = _require_application(db, seller, user)
    if row.onboarding_status not in {"draft", "gst_verified", "more_information_required", "rejected"}:
        raise Conflict("This application is already submitted and cannot be edited")
    identifier = payload.registration_identifier.strip().upper()
    if payload.registration_status == "registered" and payload.registration_identifier_type == "none":
        raise ValidationError("Select the registration identifier used by this registered business")
    if payload.registration_status == "registered" and payload.registration_identifier_type != "none" and not identifier:
        raise ValidationError("Enter the registration identifier for this registered business")
    if payload.registration_identifier_type == "gstin" and payload.registration_status == "registered":
        if not valid_gstin(identifier):
            raise ValidationError("Enter a GSTIN with a valid format and checksum")
        row.gstin = identifier
    elif payload.registration_identifier_type == "pan" and identifier:
        if not __import__("re").fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", identifier):
            raise ValidationError("Enter a valid PAN format")
        row.pan = ""
    row.business_type = payload.business_type.strip()
    row.registration_status = payload.registration_status
    row.registration_identifier_type = payload.registration_identifier_type
    row.registration_identifier_ciphertext = encrypt_text(identifier) if identifier else ""
    safe_data = payload.model_dump(exclude={"registration_identifier"})
    safe_data["business_name"] = payload.business_name.strip() or seller.business_name
    safe_data["store_name"] = payload.store_name.strip()
    safe_data["contact_person"] = payload.contact_person.strip() or user.name
    safe_data["business_email"] = payload.business_email.strip().lower() or user.email.lower()
    safe_data["mobile_number"] = payload.mobile_number.strip() or user.phone
    safe_data["website"] = payload.website.strip()
    safe_data["operational_address"] = payload.operational_address.strip()
    safe_data["business_type"] = row.business_type
    row.business_email_verified = bool(
        user.email_verified
        and safe_data["business_email"]
        and safe_data["business_email"] == user.email.lower()
    )
    row.business_phone_verified = bool(
        user.phone_verified
        and safe_data["mobile_number"]
        and safe_data["mobile_number"] == user.phone
    )
    row.application_data_ciphertext = encrypt_json(safe_data)
    if row.gstin and _duplicate_gstin(db, seller, row.gstin):
        row.gst_match_status = "manual_review_required"
        _record_history(db, row, user.id, "duplicate_gstin_flagged", metadata={"requires_manual_review": True})
    saved_status = (
        "gst_verified"
        if row.gst_match_status in {"exact_match", "partial_match"}
        else "draft"
    )
    _record_history(db, row, user.id, "application_saved", new_status=saved_status)
    audit.record(db, user, "verification.application_saved", "verification", row.id)
    db.commit()
    db.refresh(row)
    return _serialize_application(db, row, seller, user, include_identifier=True)


@seller_router.post("/application/consent")
def update_consent(
    payload: VerificationConsentIn,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    row = _require_application(db, seller, user)
    if payload.granted:
        db.add(
            VerificationConsent(
                verification_id=row.id,
                user_id=user.id,
                consent_type=payload.consent_type,
                text_version=_CONSENT_TEXT_VERSION,
            )
        )
        event = "consent_granted"
    else:
        active = (
            db.query(VerificationConsent)
            .filter(
                VerificationConsent.verification_id == row.id,
                VerificationConsent.consent_type == payload.consent_type,
                VerificationConsent.revoked_at.is_(None),
            )
            .all()
        )
        for item in active:
            item.revoked_at = utcnow()
        event = "consent_revoked"
        if payload.consent_type == "gst_lookup":
            row.gst_match_status = "api_unavailable"
        if (
            payload.consent_type in {"ownership_contact", "document_processing"}
            and row.onboarding_status == "approved"
        ):
            seller.verification_status = "suspended"
            row.status = "suspended"
            _record_history(
                db,
                row,
                user.id,
                event,
                metadata={"consent_type": payload.consent_type},
                new_status="suspended",
            )
            notify(
                db,
                user.id,
                "verification.consent_revoked",
                "Business verification suspended",
                "Required verification consent was revoked. Contact support if this was unintentional.",
                "/seller/verification",
            )
        else:
            _record_history(db, row, user.id, event, metadata={"consent_type": payload.consent_type})
    if payload.granted:
        _record_history(db, row, user.id, event, metadata={"consent_type": payload.consent_type})
    audit.record(db, user, f"verification.{event}", "verification", row.id, {"consent_type": payload.consent_type})
    db.commit()
    return {"consent_type": payload.consent_type, "granted": payload.granted}


@seller_router.post("/application/gst-lookup")
def gst_lookup(
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    row = _require_application(db, seller, user)
    if not row.gstin:
        raise ValidationError("Save a GSTIN before requesting a lookup")
    result = _perform_lookup(db, row, user, seller)
    db.commit()
    return result


@seller_router.post("/application/otp")
def request_otp(
    payload: VerificationOTPRequestIn,
    request: Request,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    row = _require_application(db, seller, user)
    if not _consent_active(db, row, "ownership_contact"):
        raise Forbidden("Consent is required before confirming account contact details")
    db.query(User).filter(User.id == user.id).with_for_update().first()
    latest_otp = (
        db.query(VerificationOTP)
        .filter(
            VerificationOTP.user_id == user.id,
            VerificationOTP.channel == payload.channel,
        )
        .order_by(VerificationOTP.created_at.desc())
        .first()
    )
    if latest_otp:
        created_at = latest_otp.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        retry_after = _OTP_RESEND_COOLDOWN_SECONDS - int((utcnow() - created_at).total_seconds())
        if retry_after > 0:
            raise RateLimited(
                f"Wait {retry_after} seconds before requesting another verification code.",
                retry_after=retry_after,
            )
    application_data = decrypt_json(row.application_data_ciphertext)
    application_data["business_email"] = application_data.get("business_email") or user.email.lower()
    application_data["mobile_number"] = application_data.get("mobile_number") or user.phone
    row.business_email_verified = bool(
        user.email_verified
        and application_data["business_email"].lower() == user.email.lower()
    )
    row.business_phone_verified = bool(
        user.phone_verified and application_data["mobile_number"] == user.phone
    )
    if payload.channel == "account_email":
        destination = user.email
    elif payload.channel == "account_phone":
        destination = user.phone
    elif payload.channel == "business_email":
        destination = str(application_data.get("business_email") or user.email)
    else:
        destination = str(application_data.get("mobile_number") or user.phone)
    if not destination:
        raise ValidationError(f"No {payload.channel} is saved on this MWOrigin account")
    limiter.check(f"verification-otp:{user.id}:{payload.channel}", 3, 3600)
    limiter.check(f"verification-otp-ip:{client_key(request, 'verification-otp')}", 10, 3600)
    now = utcnow()
    db.query(VerificationOTP).filter(
        VerificationOTP.user_id == user.id,
        VerificationOTP.channel == payload.channel,
        VerificationOTP.consumed_at.is_(None),
    ).update({"consumed_at": now})
    code = new_otp()
    attempt = VerificationOTP(
        user_id=user.id,
        verification_id=row.id,
        channel=payload.channel,
        target_hash=hashlib.sha256(destination.lower().strip().encode()).hexdigest(),
        code_hash=otp_hash(user.id, payload.channel, code),
        expires_at=now + timedelta(minutes=10),
        delivery_status="pending",
    )
    db.add(attempt)
    db.flush()
    send_otp(destination, payload.channel, code)
    attempt.delivery_status = "sent"
    _record_history(db, row, user.id, "ownership_otp_sent", metadata={"channel": payload.channel})
    db.commit()
    return {"otp_id": attempt.id, "channel": payload.channel, "expires_in_seconds": 600}


@seller_router.post("/application/otp/verify")
def verify_otp(
    payload: VerificationOTPVerifyIn,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    attempt = (
        db.query(VerificationOTP)
        .filter(VerificationOTP.id == payload.otp_id)
        .with_for_update()
        .first()
    )
    if not attempt or attempt.user_id != user.id or attempt.verification_id != _require_application(db, seller, user).id:
        raise NotFound("Verification code not found")
    row = db.get(VerificationRequest, attempt.verification_id)
    if not row:
        raise NotFound("Verification application not found")
    now = utcnow()
    expiry = attempt.expires_at
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    if attempt.consumed_at or expiry <= now or attempt.attempts >= 5:
        raise ValidationError("Verification code expired or can no longer be used")
    attempt.attempts += 1
    expected = otp_hash(user.id, attempt.channel, payload.code)
    application_data = decrypt_json(row.application_data_ciphertext)
    if attempt.channel == "account_email":
        destination = user.email
    elif attempt.channel == "account_phone":
        destination = user.phone
    elif attempt.channel == "business_email":
        destination = str(application_data.get("business_email") or user.email)
    else:
        destination = str(application_data.get("mobile_number") or user.phone)
    current_target_hash = hashlib.sha256(destination.lower().strip().encode()).hexdigest()
    if (
        not hmac.compare_digest(attempt.code_hash, expected)
        or not hmac.compare_digest(attempt.target_hash, current_target_hash)
    ):
        db.commit()
        raise ValidationError("Verification code is incorrect")
    attempt.consumed_at = now
    if attempt.channel == "account_email":
        user.email_verified = True
        user.email_verified_at = now
        if application_data.get("business_email", "").lower() == user.email.lower():
            row.business_email_verified = True
    elif attempt.channel == "account_phone":
        user.phone_verified = True
        user.phone_verified_at = now
        if application_data.get("mobile_number") == user.phone:
            row.business_phone_verified = True
    elif attempt.channel == "business_email":
        row.business_email_verified = True
    else:
        row.business_phone_verified = True
    contacts_verified = (
        user.email_verified
        and user.phone_verified
        and row.business_email_verified
        and row.business_phone_verified
    )
    row.ownership_status = "contacts_verified" if contacts_verified else "contact_verification_pending"
    row.ownership_method = "mw_account_email_phone_otp"
    db.add(
        VerificationOwnershipAttempt(
            verification_id=row.id,
            user_id=user.id,
            method=f"{attempt.channel}_otp",
            status="verified",
            evidence={"account_contact": attempt.channel, "destination_hash": attempt.target_hash},
        )
    )
    _record_history(
        db,
        row,
        user.id,
        "ownership_contact_verified",
        metadata={"channel": attempt.channel},
        new_status="ownership_verification_pending" if contacts_verified else None,
    )
    audit.record(db, user, "verification.ownership_otp_verified", "verification", row.id, {"channel": attempt.channel})
    notify(db, user.id, "verification.ownership_verified", "Contact verified", f"Your {attempt.channel.replace('_', ' ')} is verified.", "/seller/verification")
    db.commit()
    return {
        "channel": attempt.channel,
        "email_verified": user.email_verified,
        "phone_verified": user.phone_verified,
        "ownership_status": row.ownership_status,
    }


@seller_router.post("/application/documents", status_code=201)
def upload_document(
    seller: CurrentSeller,
    user: CurrentUser,
    document_type: VerificationDocumentType = Query(...),
    file: UploadFile = File(...),
    expires_at: str | None = Query(default=None, max_length=40),
    db: Session = Depends(get_db),
):
    row = _require_application(db, seller, user)
    if row.onboarding_status not in {"draft", "gst_verified", "ownership_verification_pending", "documents_required", "more_information_required", "rejected"}:
        raise Conflict("Documents cannot be changed after submission")
    if not _consent_active(db, row, "document_processing"):
        raise Forbidden("Consent is required before uploading verification documents")
    limiter.check(f"verification-documents:{seller.id}", 20, 3600)
    if not valid_document_type(document_type):
        raise ValidationError("Unsupported verification document type")
    expires = None
    if expires_at:
        from datetime import datetime

        try:
            expires = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValidationError("Enter a valid document expiry date") from exc
    data = file.file.read(settings.max_upload_bytes + 1)
    content_type = (file.content_type or "").lower()
    key, scan_status = save_private_document(seller.id, file.filename or "", data, content_type)
    document = VerificationDocument(
        verification_id=row.id,
        seller_id=seller.id,
        document_type=document_type,
        filename=(file.filename or "document")[:255],
        content_type=content_type,
        storage_key=key,
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        scan_status=scan_status,
        expires_at=expires,
    )
    db.add(document)
    _record_history(db, row, user.id, "document_uploaded", metadata={"document_type": document_type, "scan_status": scan_status})
    audit.record(db, user, "verification.document_uploaded", "verification", row.id, {"document_type": document_type})
    notify(db, user.id, "verification.document_uploaded", "Verification document uploaded", f"{document_type.replace('_', ' ').title()} uploaded.", "/seller/verification")
    db.commit()
    db.refresh(document)
    return {
        "id": document.id,
        "document_type": document.document_type,
        "filename": document.filename,
        "content_type": document.content_type,
        "size_bytes": document.size_bytes,
        "scan_status": document.scan_status,
        "uploaded_at": document.uploaded_at,
    }


@seller_router.delete("/application/documents/{document_id}")
def remove_document(
    document_id: str,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    row = _require_application(db, seller, user)
    if row.onboarding_status not in {
        "draft", "gst_verified", "ownership_verification_pending",
        "documents_required", "more_information_required", "rejected",
    }:
        raise Conflict("Documents cannot be changed after submission")
    document = db.get(VerificationDocument, document_id)
    if not document or document.verification_id != row.id or document.seller_id != seller.id:
        raise NotFound("Verification document not found")
    delete_private_document(document.storage_key, seller.id)
    document_type = document.document_type
    db.delete(document)
    _record_history(db, row, user.id, "document_removed", metadata={"document_type": document_type})
    audit.record(
        db,
        user,
        "verification.document_removed",
        "verification_document",
        document_id,
        {"document_type": document_type},
    )
    db.commit()
    return {"deleted": True}


@seller_router.get("/applications/{application_id}/documents/{document_id}")
def seller_document(
    application_id: str,
    document_id: str,
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    document = db.get(VerificationDocument, document_id)
    if not document or document.verification_id != application_id or document.seller_id != seller.id:
        raise NotFound("Verification document not found")
    content, content_type = read_private_document(document.storage_key, seller.id)
    audit.record(db, user, "verification.document_accessed", "verification_document", document.id)
    db.commit()
    return Response(
        content=content,
        media_type=content_type,
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f'inline; filename="verification-document{content_type_suffix(content_type)}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


def content_type_suffix(content_type: str) -> str:
    return {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png"}.get(content_type, "")


@seller_router.post("/application/submit")
def submit_application(
    seller: CurrentSeller,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    row = _require_application(db, seller, user)
    if row.onboarding_status not in {"draft", "gst_verified", "ownership_verification_pending", "documents_required", "more_information_required", "rejected"}:
        raise Conflict("This application has already been submitted")
    if not _consent_active(db, row, "ownership_contact"):
        raise Forbidden("Consent is required for account and business contact verification")
    if not _consent_active(db, row, "document_processing"):
        raise Forbidden("Consent is required for verification document processing")
    application_data = decrypt_json(row.application_data_ciphertext)
    application_data["business_email"] = application_data.get("business_email") or user.email.lower()
    application_data["mobile_number"] = application_data.get("mobile_number") or user.phone
    row.business_email_verified = bool(
        user.email_verified
        and application_data.get("business_email", "").lower() == user.email.lower()
    )
    row.business_phone_verified = bool(
        user.phone_verified and application_data.get("mobile_number") == user.phone
    )
    if not (
        user.email_verified
        and user.phone_verified
        and row.business_email_verified
        and row.business_phone_verified
    ):
        raise ValidationError("Verify your MWOrigin account email/mobile and the business email/mobile before submission")
    docs = db.query(VerificationDocument).filter(VerificationDocument.verification_id == row.id).all()
    if not docs:
        _record_history(db, row, user.id, "documents_required", new_status="documents_required")
        db.commit()
        raise ValidationError("Upload at least one supporting business or representative document")
    if any(document.scan_status == "infected" for document in docs):
        raise ValidationError("Remove documents that did not pass malware scanning")
    if row.gstin and row.gst_match_status in {"mismatch", "inactive_registration"}:
        raise ValidationError("Resolve the GST record mismatch before submitting")
    row.status = "pending"
    row.submitted_at = utcnow()
    seller.verification_status = "pending"
    _record_history(db, row, user.id, "application_submitted", new_status="submitted_for_review")
    audit.record(db, user, "verification.submitted", "verification", row.id)
    notify_admins(
        db,
        "verification.submitted",
        "Business verification submitted",
        f"{seller.business_name} submitted a business verification application.",
        f"/admin/verifications?request={row.id}",
    )
    notify(db, user.id, "verification.submitted", "Application submitted", "Your business verification is waiting for admin review.", "/seller/verification")
    db.commit()
    return _serialize_application(db, row, seller, user, include_identifier=True)


@admin_router.get("")
def list_applications(
    _admin: CurrentAdmin,
    db: Session = Depends(get_db),
    status: str | None = Query(default=None, max_length=40),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
):
    query = db.query(VerificationRequest, Seller, User).join(
        Seller, Seller.id == VerificationRequest.seller_id
    ).join(User, User.id == Seller.user_id)
    if status:
        query = query.filter(VerificationRequest.onboarding_status == status)
    query = query.order_by(VerificationRequest.updated_at.desc())
    rows, total = paginate(query, page, page_size)
    return {
        "items": [
            {
                "id": row.id,
                "seller_id": seller.id,
                "seller_name": seller.business_name,
                "seller_slug": seller.slug,
                "seller_status": seller.verification_status,
                "business_type": row.business_type,
                "gstin": row.gstin,
                "gst_status": row.gst_match_status,
                "legal_name": _government_record(db, row).get("legal_name", ""),
                "trade_name": _government_record(db, row).get("trade_name", ""),
                "account_email": user.email,
                "email_verified": user.email_verified,
                "phone": user.phone,
                "phone_verified": user.phone_verified,
                "status": row.onboarding_status,
                "submitted_at": row.submitted_at,
                "updated_at": row.updated_at,
            }
            for row, seller, user in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, math.ceil(total / page_size)),
    }


@admin_router.get("/{application_id}")
def admin_application(
    application_id: str,
    admin: CurrentAdmin,
    db: Session = Depends(get_db),
):
    row = db.get(VerificationRequest, application_id)
    if not row:
        raise NotFound("Verification application not found")
    seller = db.get(Seller, row.seller_id)
    user = db.get(User, seller.user_id) if seller else None
    if not seller or not user:
        raise NotFound("Seller account not found")
    if row.onboarding_status == "submitted_for_review":
        _record_history(db, row, admin.id, "admin_review_started", new_status="under_admin_review")
    result = _serialize_application(db, row, seller, user)
    lookups = (
        db.query(VerificationLookup)
        .filter(VerificationLookup.verification_id == row.id)
        .order_by(VerificationLookup.retrieved_at.desc())
        .all()
    )
    result["lookup_history"] = [
        {
            "provider": lookup.provider_name,
            "status": lookup.status,
            "matches": lookup.match_results,
            "retrieved_at": lookup.retrieved_at,
        }
        for lookup in lookups
    ]
    result["seller_data"]["account_email"] = user.email
    result["seller_data"]["account_phone"] = user.phone
    for document in result["documents"]:
        document["url"] = (
            f"/admin/business-verifications/{row.id}/documents/{document['id']}"
        )
    for document_type, legacy_path, title in (
        ("address", row.address_proof_path, "Legacy address proof"),
        ("identity", row.id_proof_path, "Legacy identity proof"),
    ):
        if legacy_path:
            result["documents"].append(
                {
                    "id": f"legacy-{document_type}",
                    "document_type": f"legacy_{document_type}_proof",
                    "filename": title,
                    "content_type": "application/octet-stream",
                    "size_bytes": 0,
                    "scan_status": "legacy_scan_status_unknown",
                    "expires_at": None,
                    "uploaded_at": row.submitted_at,
                    "url": f"/admin/verifications/{row.id}/documents/{document_type}",
                }
            )
    audit.record(db, admin, "admin.verification_application_viewed", "verification", row.id)
    db.commit()
    return result


@admin_router.get("/{application_id}/documents/{document_id}")
def admin_document(
    application_id: str,
    document_id: str,
    admin: CurrentAdmin,
    db: Session = Depends(get_db),
):
    document = db.get(VerificationDocument, document_id)
    if not document or document.verification_id != application_id:
        raise NotFound("Verification document not found")
    content, content_type = read_private_document(document.storage_key, document.seller_id)
    audit.record(db, admin, "admin.verification_document_accessed", "verification_document", document.id)
    db.commit()
    return Response(
        content=content,
        media_type=content_type,
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f'inline; filename="verification-document{content_type_suffix(content_type)}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@admin_router.post("/{application_id}/action")
def admin_action(
    application_id: str,
    payload: VerificationAdminActionIn,
    admin: CurrentAdmin,
    db: Session = Depends(get_db),
):
    row = db.get(VerificationRequest, application_id)
    if not row:
        raise NotFound("Verification application not found")
    seller = db.get(Seller, row.seller_id)
    if not seller:
        raise NotFound("Seller not found")
    reason = payload.reason.strip()
    if not reason:
        raise ValidationError("A reason is required for every verification decision")
    if payload.action == "restore":
        if row.onboarding_status != "suspended":
            raise ValidationError("Only suspended verification can be restored")
    elif payload.action == "suspend":
        if row.onboarding_status not in {
            "submitted_for_review", "under_admin_review", "more_information_required", "approved",
        }:
            raise ValidationError("This application cannot be suspended in its current state")
    elif payload.action != "rerun_gst" and row.onboarding_status not in {
        "submitted_for_review", "under_admin_review", "more_information_required",
    }:
        raise ValidationError("This application is not in a reviewable state")
    previous = row.onboarding_status
    if payload.action == "rerun_gst":
        result = _perform_lookup(db, row, admin, seller)
        _record_history(db, row, admin.id, "admin_gst_lookup_rerun", reason, {"result": result["status"]})
    elif payload.action == "approve":
        user = db.get(User, seller.user_id)
        docs = db.query(VerificationDocument).filter(VerificationDocument.verification_id == row.id).all()
        if (
            not user
            or not user.email_verified
            or not user.phone_verified
            or not row.business_email_verified
            or not row.business_phone_verified
        ):
            raise ValidationError("Account and business email/mobile verification are required before approval")
        if not (
            _consent_active(db, row, "ownership_contact")
            and _consent_active(db, row, "document_processing")
        ):
            raise ValidationError("Required verification and document-processing consent must remain active")
        if not docs or any(document.scan_status != "clean" for document in docs):
            raise ValidationError("At least one malware-scanned document is required before approval")
        if row.gst_match_status in {"mismatch", "inactive_registration"}:
            raise ValidationError("Resolve the GST mismatch or inactive status before approval")
        row.status = "approved"
        row.reviewed_at = utcnow()
        row.reviewer_id = admin.id
        seller.verification_status = "verified"
        if not seller.gstin:
            seller.gstin = row.gstin
        row.rejection_reason = ""
        _record_history(db, row, admin.id, "admin_approved", reason, new_status="approved")
        notify(db, user.id, "verification.approved", "Business verification approved", "Your business verification has been approved.", "/seller/verification")
    elif payload.action == "reject":
        row.status = "rejected"
        row.reviewed_at = utcnow()
        row.reviewer_id = admin.id
        row.rejection_reason = reason
        seller.verification_status = "rejected"
        _record_history(db, row, admin.id, "admin_rejected", reason, new_status="rejected")
        notify(db, seller.user_id, "verification.rejected", "Business verification needs updates", reason, "/seller/verification")
    elif payload.action == "request_information":
        row.status = "more_information_required"
        row.reviewed_at = utcnow()
        row.reviewer_id = admin.id
        row.rejection_reason = reason
        seller.verification_status = "pending"
        _record_history(db, row, admin.id, "admin_information_requested", reason, new_status="more_information_required")
        notify(db, seller.user_id, "verification.more_information", "More information required", reason, "/seller/verification")
    elif payload.action == "suspend":
        row.status = "suspended"
        row.reviewed_at = utcnow()
        row.reviewer_id = admin.id
        seller.verification_status = "suspended"
        _record_history(db, row, admin.id, "admin_suspended", reason, new_status="suspended")
        notify(db, seller.user_id, "verification.suspended", "Business verification suspended", reason, "/seller/verification")
    elif payload.action == "restore":
        if row.onboarding_status != "suspended":
            raise ValidationError("Only suspended verification can be restored")
        row.status = "pending"
        seller.verification_status = "pending"
        _record_history(db, row, admin.id, "admin_restored", reason, new_status="under_admin_review")
        notify(db, seller.user_id, "verification.restored", "Business verification restored", reason, "/seller/verification")
    audit.record(
        db,
        admin,
        f"admin.verification_{payload.action}",
        "verification",
        row.id,
        {"reason": reason, "from_status": previous, "to_status": row.onboarding_status},
    )
    db.commit()
    user = db.get(User, seller.user_id)
    return _serialize_application(db, row, seller, user)
