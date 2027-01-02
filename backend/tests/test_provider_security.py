import hashlib
import hmac
import json

import pytest

from app.services.provider_security import (
    ProviderSignatureError,
    verify_meta_appsecret_proof,
    verify_razorpay_webhook,
    verify_shared_secret_token,
)


def test_razorpay_webhook_signature_accepts_exact_raw_body():
    raw = json.dumps({"event": "payment.captured"}).encode()
    signature = hmac.new(b"webhook-secret", raw, hashlib.sha256).hexdigest()
    assert verify_razorpay_webhook(raw, signature, "webhook-secret") == {
        "event": "payment.captured"
    }


@pytest.mark.parametrize(
    ("raw", "signature", "secret"),
    [
        (b'{"event":"payment.captured"}', "0" * 64, "webhook-secret"),
        (b'{"event":"payment.captured"}', "", "webhook-secret"),
        (b'{"event":"payment.captured"}', "a" * 64, ""),
        (b"not-json", hmac.new(b"webhook-secret", b"not-json", hashlib.sha256).hexdigest(), "webhook-secret"),
    ],
)
def test_razorpay_webhook_rejects_invalid_or_unconfigured_callbacks(raw, signature, secret):
    with pytest.raises(ProviderSignatureError):
        verify_razorpay_webhook(raw, signature, secret)


def test_meta_signature_verifies_raw_body():
    raw = b'{"object":"whatsapp_business_account"}'
    digest = hmac.new(b"meta-secret", raw, hashlib.sha256).hexdigest()
    assert verify_meta_appsecret_proof(raw, "sha256=" + digest, "meta-secret")
    assert not verify_meta_appsecret_proof(raw + b" ", "sha256=" + digest, "meta-secret")
    assert not verify_meta_appsecret_proof(raw, "sha256=" + digest, "")


def test_shared_secret_comparison_requires_both_values():
    assert verify_shared_secret_token("configured-token", "configured-token")
    assert not verify_shared_secret_token("wrong", "configured-token")
    assert not verify_shared_secret_token("", "configured-token")
