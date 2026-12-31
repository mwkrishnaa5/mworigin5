import httpx
from datetime import timedelta

from app.core.config import settings
from app.core.utils import utcnow
from app.models import (
    AuditLog,
    Seller,
    VerificationDocument,
    VerificationLookup,
    VerificationOTP,
    VerificationRequest,
)
from app.services.business_verification import valid_gstin
from tests.conftest import auth_headers, make_admin, register
from tests.test_seller_website import make_seller

GSTIN = "27AAPFU0939F1ZV"


def application_payload(**overrides):
    return {
        "business_type": "Private Limited Company",
        "business_name": "Acme Private Limited",
        "registration_status": "registered",
        "registration_identifier_type": "gstin",
        "registration_identifier": GSTIN,
        "store_name": "Acme Store",
        "contact_person": "Test Owner",
        "business_email": "",
        "mobile_number": "",
        "website": "",
        "operational_address": "",
        "use_registered_address": True,
        "representative_role": "Director",
        **overrides,
    }


def test_gstin_format_and_checksum():
    assert valid_gstin(GSTIN)
    assert not valid_gstin(GSTIN[:-1] + "W")
    assert not valid_gstin("99AAPFU0939F1ZV")
    assert not valid_gstin("27AAPFU0939F1ZW")


def test_application_persists_on_existing_seller_and_provider_unavailable(client, monkeypatch):
    user, headers, _ = make_seller(client, "Acme Private Limited")
    monkeypatch.setattr(settings, "gst_provider_name", "")
    monkeypatch.setattr(settings, "gst_provider_url", "")
    monkeypatch.setattr(settings, "gst_provider_api_key", "")

    created = client.get("/api/v1/seller/verification/application", headers=headers)
    assert created.status_code == 200, created.text
    application_id = created.json()["id"]
    seller_id = created.json()["seller_id"]

    saved = client.put(
        "/api/v1/seller/verification/application",
        headers=headers,
        json=application_payload(),
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["id"] == application_id
    assert saved.json()["seller_id"] == seller_id

    consent = client.post(
        "/api/v1/seller/verification/application/consent",
        headers=headers,
        json={"consent_type": "gst_lookup", "granted": True},
    )
    assert consent.status_code == 200
    lookup = client.post(
        "/api/v1/seller/verification/application/gst-lookup",
        headers=headers,
    )
    assert lookup.status_code == 200, lookup.text
    assert lookup.json()["status"] == "api_unavailable"
    assert lookup.json()["government_record"] == {}
    profile = client.get("/api/v1/seller/profile", headers=headers)
    assert profile.json()["verification_status"] != "verified"


def test_configured_provider_actual_payload_is_matched_and_encrypted(client, monkeypatch, db):
    _, headers, _ = make_seller(client, "Acme Private Limited")
    monkeypatch.setattr(settings, "gst_provider_name", "Authorized Provider")
    monkeypatch.setattr(settings, "gst_provider_url", "https://gsp.example.test/lookup")
    monkeypatch.setattr(settings, "gst_provider_api_key", "test-token")

    class ProviderResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "gstin": GSTIN,
                "legal_name": "Acme Private Limited",
                "trade_name": "Acme Store",
                "status": "Active",
                "constitution": "Private Limited Company",
                "taxpayer_type": "Regular",
                "registration_date": "2020-04-01",
                "principal_place_of_business": "12 Market Road, Jaipur",
                "pan": GSTIN[2:12],
                "provider_reference_id": "provider-reference",
                "provider_response_at": "2026-12-30T06:00:00Z",
            }

    monkeypatch.setattr("app.services.business_verification.httpx.post", lambda *args, **kwargs: ProviderResponse())
    saved = client.put(
        "/api/v1/seller/verification/application",
        headers=headers,
        json=application_payload(),
    )
    assert saved.status_code == 200, saved.text
    consent = client.post(
        "/api/v1/seller/verification/application/consent",
        headers=headers,
        json={"consent_type": "gst_lookup", "granted": True},
    )
    assert consent.status_code == 200
    lookup = client.post("/api/v1/seller/verification/application/gst-lookup", headers=headers)
    assert lookup.status_code == 200, lookup.text
    assert lookup.json()["status"] == "exact_match"
    assert lookup.json()["government_record"]["legal_name"] == "Acme Private Limited"
    assert lookup.json()["government_record"]["taxpayer_type"] == "Regular"
    assert lookup.json()["government_record"]["provider_reference_id"] == "provider-reference"
    assert lookup.json()["government_record"]["provider_response_at"] == "2026-12-30T06:00:00Z"
    assert "pan" not in lookup.json()["government_record"]
    db.expire_all()
    stored = db.query(VerificationRequest).filter_by(id=saved.json()["id"]).one()
    assert stored.gst_match_status == "exact_match"
    assert "provider-reference" not in db.query(VerificationLookup).one().response_ciphertext


def test_provider_timeout_is_unavailable_not_success(client, monkeypatch):
    _, headers, _ = make_seller(client, "Acme Private Limited")
    monkeypatch.setattr(settings, "gst_provider_name", "Authorized Provider")
    monkeypatch.setattr(settings, "gst_provider_url", "https://gsp.example.test/lookup")
    monkeypatch.setattr(settings, "gst_provider_api_key", "test-token")
    monkeypatch.setattr(
        "app.services.business_verification.httpx.post",
        lambda *args, **kwargs: (_ for _ in ()).throw(httpx.ReadTimeout("timeout")),
    )
    client.put(
        "/api/v1/seller/verification/application",
        headers=headers,
        json=application_payload(),
    )
    client.post(
        "/api/v1/seller/verification/application/consent",
        headers=headers,
        json={"consent_type": "gst_lookup", "granted": True},
    )
    result = client.post("/api/v1/seller/verification/application/gst-lookup", headers=headers)
    assert result.status_code == 200
    assert result.json()["status"] == "api_unavailable"
    assert not result.json()["government_record"]


def test_duplicate_gstin_requires_manual_review_and_multiple_applications_are_supported(client):
    _, first_headers, _ = make_seller(client, "First Seller")
    other_user, other_headers, _ = make_seller(client, "Second Seller")
    first_profile = client.patch(
        "/api/v1/seller/profile",
        headers=first_headers,
        json={"gstin": GSTIN},
    )
    assert first_profile.status_code == 200, first_profile.text

    response = client.put(
        "/api/v1/seller/verification/application",
        headers=other_headers,
        json=application_payload(),
    )
    assert response.status_code == 200, response.text
    assert response.json()["gst_lookup_status"] == "manual_review_required"
    assert response.json()["duplicate_registration_requires_review"] is True
    assert other_user["id"]


def test_account_and_business_contact_otp_success_failure_and_expiry(client, monkeypatch, db):
    captured = {}
    monkeypatch.setattr(
        "app.api.v1.business_verification.send_otp",
        lambda destination, channel, code: captured.update({channel: code}),
    )
    user, headers, _ = make_seller(client, "OTP Shop")
    saved = client.put(
        "/api/v1/seller/verification/application",
        headers=headers,
        json=application_payload(registration_status="not_registered", registration_identifier_type="none", registration_identifier=""),
    )
    assert saved.status_code == 200, saved.text
    client.post(
        "/api/v1/seller/verification/application/consent",
        headers=headers,
        json={"consent_type": "ownership_contact", "granted": True},
    )

    for channel in ("account_email", "account_phone"):
        issued = client.post(
            "/api/v1/seller/verification/application/otp",
            headers=headers,
            json={"channel": channel},
        )
        assert issued.status_code == 200, issued.text
        otp_id = issued.json()["otp_id"]
        bad = client.post(
            "/api/v1/seller/verification/application/otp/verify",
            headers=headers,
            json={"otp_id": otp_id, "code": "000000" if captured[channel] != "000000" else "000001"},
        )
        assert bad.status_code == 422
        good = client.post(
            "/api/v1/seller/verification/application/otp/verify",
            headers=headers,
            json={"otp_id": otp_id, "code": captured[channel]},
        )
        assert good.status_code == 200, good.text
        replay = client.post(
            "/api/v1/seller/verification/application/otp/verify",
            headers=headers,
            json={"otp_id": otp_id, "code": captured[channel]},
        )
        assert replay.status_code == 422

    application = client.get("/api/v1/seller/verification/application", headers=headers).json()
    assert application["account_contacts"]["email_verified"] is True
    assert application["account_contacts"]["phone_verified"] is True
    assert application["business_email_verified"] is True
    assert application["business_phone_verified"] is True

    expired = client.post(
        "/api/v1/seller/verification/application/otp",
        headers=headers,
        json={"channel": "business_email"},
    ).json()
    db.query(VerificationOTP).filter_by(id=expired["otp_id"]).update(
        {"expires_at": utcnow() - timedelta(seconds=1)}
    )
    db.commit()
    rejected = client.post(
        "/api/v1/seller/verification/application/otp/verify",
        headers=headers,
        json={"otp_id": expired["otp_id"], "code": captured["business_email"]},
    )
    assert rejected.status_code == 422
    assert user["id"]


def test_private_document_validation_and_owner_admin_authorization(client, monkeypatch, tmp_path, db):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    monkeypatch.setattr("app.services.business_verification._scan_with_clamav", lambda data: "clean")
    user, headers, _ = make_seller(client, "Document Shop")
    app = client.get("/api/v1/seller/verification/application", headers=headers).json()
    no_consent = client.post(
        "/api/v1/seller/verification/application/documents?document_type=gst_certificate",
        headers=headers,
        files={"file": ("certificate.pdf", b"%PDF-1.7\nprivate business proof", "application/pdf")},
    )
    assert no_consent.status_code == 403
    consent = client.post(
        "/api/v1/seller/verification/application/consent",
        headers=headers,
        json={"consent_type": "document_processing", "granted": True},
    )
    assert consent.status_code == 200
    invalid = client.post(
        "/api/v1/seller/verification/application/documents?document_type=gst_certificate",
        headers=headers,
        files={"file": ("certificate.pdf", b"not a pdf", "application/pdf")},
    )
    assert invalid.status_code == 422

    upload = client.post(
        "/api/v1/seller/verification/application/documents?document_type=gst_certificate",
        headers=headers,
        files={"file": ("certificate.pdf", b"%PDF-1.7\nprivate business proof", "application/pdf")},
    )
    assert upload.status_code == 201, upload.text
    document = upload.json()
    persisted = db.query(VerificationDocument).filter_by(id=document["id"]).one()
    assert persisted.scan_status == "clean"
    disk = tmp_path / persisted.storage_key
    assert disk.read_bytes() != b"%PDF-1.7\nprivate business proof"
    assert client.get(f"/uploads/{persisted.storage_key}").status_code == 404

    owner_preview = client.get(document_url(app["id"], document["id"]), headers=headers)
    assert owner_preview.status_code == 200
    assert owner_preview.content.startswith(b"%PDF-1.7")
    _, other_headers, _ = make_seller(client, "Not Document Owner")
    assert client.get(document_url(app["id"], document["id"]), headers=other_headers).status_code == 404
    admin = make_admin(db)
    admin_headers = auth_headers(admin.id, "admin")
    admin_preview = client.get(
        f"/api/v1/admin/business-verifications/{app['id']}/documents/{document['id']}",
        headers=admin_headers,
    )
    assert admin_preview.status_code == 200
    assert admin_preview.headers["cache-control"] == "private, no-store"
    customer = register(client)
    assert client.get(
        f"/api/v1/admin/business-verifications/{app['id']}/documents/{document['id']}",
        headers=auth_headers(customer["id"]),
    ).status_code == 403
    assert db.query(AuditLog).filter(AuditLog.action == "admin.verification_document_accessed").count() == 1
    client.cookies.clear()
    assert client.get(document_url(app["id"], document["id"])).status_code == 401
    removed = client.delete(
        f"/api/v1/seller/verification/application/documents/{document['id']}",
        headers=headers,
    )
    assert removed.status_code == 200, removed.text
    assert not disk.exists()
    assert db.query(VerificationDocument).filter_by(id=document["id"]).first() is None
    assert db.query(AuditLog).filter(AuditLog.action == "verification.document_removed").count() == 1


def document_url(application_id, document_id):
    return f"/api/v1/seller/verification/applications/{application_id}/documents/{document_id}"


def test_submission_and_admin_approval_require_contacts_and_clean_evidence(client, monkeypatch, db):
    captured = {}
    monkeypatch.setattr(
        "app.api.v1.business_verification.send_otp",
        lambda destination, channel, code: captured.update({channel: code}),
    )
    monkeypatch.setattr("app.services.business_verification._scan_with_clamav", lambda data: "clean")
    _, headers, _ = make_seller(client, "Approval Shop")
    app = client.put(
        "/api/v1/seller/verification/application",
        headers=headers,
        json=application_payload(registration_status="not_registered", registration_identifier_type="none", registration_identifier=""),
    ).json()
    client.post(
        "/api/v1/seller/verification/application/consent",
        headers=headers,
        json={"consent_type": "ownership_contact", "granted": True},
    )
    client.post(
        "/api/v1/seller/verification/application/consent",
        headers=headers,
        json={"consent_type": "document_processing", "granted": True},
    )
    document = client.post(
        "/api/v1/seller/verification/application/documents?document_type=representative_identity",
        headers=headers,
        files={"file": ("id.pdf", b"%PDF-1.7\nrepresentative proof", "application/pdf")},
    )
    assert document.status_code == 201, document.text

    submit_before_contacts = client.post("/api/v1/seller/verification/application/submit", headers=headers)
    assert submit_before_contacts.status_code == 422

    for channel in ("account_email", "account_phone"):
        issued = client.post(
            "/api/v1/seller/verification/application/otp",
            headers=headers,
            json={"channel": channel},
        ).json()
        verified = client.post(
            "/api/v1/seller/verification/application/otp/verify",
            headers=headers,
            json={"otp_id": issued["otp_id"], "code": captured[channel]},
        )
        assert verified.status_code == 200, verified.text

    submitted = client.post("/api/v1/seller/verification/application/submit", headers=headers)
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["status"] == "submitted_for_review"
    admin = make_admin(db)
    admin_headers = auth_headers(admin.id, "admin")
    detail = client.get(f"/api/v1/admin/business-verifications/{app['id']}", headers=admin_headers)
    assert detail.status_code == 200, detail.text
    decision = client.post(
        f"/api/v1/admin/business-verifications/{app['id']}/action",
        headers=admin_headers,
        json={"action": "approve", "reason": "Identity and representative evidence reviewed"},
    )
    assert decision.status_code == 200, decision.text
    assert decision.json()["reviewer"]["name"]
    assert decision.json()["reviewer"]["reviewed_at"]
    profile = client.get("/api/v1/seller/profile", headers=headers)
    assert profile.json()["verification_status"] == "verified"
    assert db.query(AuditLog).filter(AuditLog.action == "admin.verification_approve").count() == 1
    revoked = client.post(
        "/api/v1/seller/verification/application/consent",
        headers=headers,
        json={"consent_type": "document_processing", "granted": False},
    )
    assert revoked.status_code == 200
    profile = client.get("/api/v1/seller/profile", headers=headers)
    assert profile.json()["verification_status"] == "suspended"
    public_verified_sellers = client.get("/api/v1/sellers", params={"verified": "true"})
    assert public_verified_sellers.json()["total"] == 0


def test_otp_resend_cooldown_and_revoked_consent_block_submission(client, monkeypatch):
    captured = {}
    monkeypatch.setattr(
        "app.api.v1.business_verification.send_otp",
        lambda destination, channel, code: captured.update({channel: code}),
    )
    _, headers, _ = make_seller(client, "Consent Shop")
    client.put(
        "/api/v1/seller/verification/application",
        headers=headers,
        json=application_payload(
            registration_status="not_registered",
            registration_identifier_type="none",
            registration_identifier="",
        ),
    )
    client.post(
        "/api/v1/seller/verification/application/consent",
        headers=headers,
        json={"consent_type": "ownership_contact", "granted": True},
    )
    first = client.post(
        "/api/v1/seller/verification/application/otp",
        headers=headers,
        json={"channel": "account_email"},
    )
    assert first.status_code == 200, first.text
    resend = client.post(
        "/api/v1/seller/verification/application/otp",
        headers=headers,
        json={"channel": "account_email"},
    )
    assert resend.status_code == 429
    assert int(resend.headers["retry-after"]) > 0

    revoked = client.post(
        "/api/v1/seller/verification/application/consent",
        headers=headers,
        json={"consent_type": "ownership_contact", "granted": False},
    )
    assert revoked.status_code == 200
    submit = client.post("/api/v1/seller/verification/application/submit", headers=headers)
    assert submit.status_code == 403
