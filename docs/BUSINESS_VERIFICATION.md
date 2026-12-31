# Business verification and seller onboarding

## Existing system and compatibility

Seller verification reuses the canonical `users`, `sellers`, and `verification_requests` rows.
The existing seller ID and one-seller-per-user relationship are unchanged. The application is an
extension of `VerificationRequest`; lookup, OTP, consent, ownership-attempt, document, and history
records reference that existing application. Existing manual proof endpoints remain private.

The additive Alembic revision `bizverify001` follows `checkout001`. It adds account email/phone
verification state and extends the application record with onboarding state, encrypted application
and registration-identifier fields, matching/ownership state, and provider metadata. Child records
are append-oriented except OTP consumption and consent revocation. No unique GSTIN constraint is
used: the same seller may hold multiple registrations, while a registration associated with another
seller is flagged for human ownership review.

Existing verification request IDs and proof paths are retained. The migration maps legacy pending,
approved, and rejected states into the corresponding onboarding states; the admin detail view
previews legacy proofs only through the existing admin-authenticated endpoint. Legacy, unscanned
proofs do not satisfy the new clean-scan approval requirement. The migration has one Alembic head.
Its downgrade drops newly added verification data, so it is not a safe production rollback after
applications or evidence have been collected.

## GST provider boundary

No GST/GSP credentials or vendor-specific contract were present during the repository audit. The
backend therefore does not scrape the GST Portal and does not create simulated taxpayer data. With
`GST_PROVIDER_NAME`, `GST_PROVIDER_URL`, and `GST_PROVIDER_API_KEY` unset, GST lookup returns
`api_unavailable` and the seller may use the manual document-review path.

The `GSTProvider` interface returns a normalized result from an operator-configured HTTPS endpoint
that accepts `POST {"gstin":"<GSTIN>"}` with a Bearer API key. Its canonical response fields are
`gstin`, `legal_name`, optional `trade_name`, `status`, optional `constitution`, `taxpayer_type`,
`registration_date`, `principal_place_of_business`, optional `pan`, `provider_reference_id`, and
`provider_response_at`. MWOrigin records its own retrieval time independently. A production
GSP-specific adapter must be validated against its authorized API contract before configuration.
Responses are encrypted before persistence; only non-sensitive government fields and match results
are returned to the seller/admin view. PAN values from the provider are not returned.

The GSTIN validator checks structure, an allowed state-code range, and the base-36 checksum. Lookup
requires explicit per-application consent. Provider timeout, invalid response, or HTTP error is
reported as unavailable, never as verified. Exact/partial/mismatch/inactive/manual-review outcomes
are recorded field-by-field. A valid GSTIN alone never changes seller verification status.

## Ownership and documents

The authenticated user's existing account email and mobile are challenged independently from the
seller-provided business email/mobile. Email OTP uses configured SMTP; phone OTP uses the configured
SMS adapter endpoint, which accepts `{"to":"...","message":"..."}` with Bearer authentication.
Only HMAC hashes of OTPs and destination hashes are stored. Codes expire after ten minutes, have a
five-attempt limit, a 60-second resend cooldown, and additional per-user/IP rate limits. Contact OTP
proves access to a contact, not legal ownership or authority; final approval remains a reasoned
human decision with evidence review.

Verification files are PDF/JPEG/PNG, limited by `MAX_UPLOAD_BYTES`, checked against file signatures,
scanned with ClamAV, then Fernet-encrypted at rest in a seller-specific private directory. Production
document writes fail closed if ClamAV is unavailable. The static uploads mount denies the private
directory. Owner/admin document routes require authentication and ownership/admin authorization on
every request, set `private, no-store` and `nosniff`, and write an audit event on access. No
anonymous or transferable signed URLs are issued. Sellers may remove and replace documents while
the application is editable; removal deletes the encrypted file and records an audit/history event.
Admin document review does not provide a scanner bypass.

Application data, PAN/CIN/LLPIN/Udyam identifiers, and complete raw GST provider responses are
encrypted with Fernet. Production must set a dedicated `BUSINESS_DATA_ENCRYPTION_KEY`; do not derive
or rotate it casually because existing encrypted records require the original key. OTP plaintext,
provider credentials, PAN values, and document content are not written to application logs.

Verification/document consent is explicit and checked before upload, submission, and approval.
Revoking required consent on an approved application suspends its verified badge. The repository
does not yet define an automated legal retention period or scheduled purge; production launch
requires a privacy/legal-approved retention schedule and operational deletion procedure. Do not
silently choose a retention period or purge evidence without that policy.

## API and screens

- Seller routes: `/seller/verification/application`, `/application/consent`,
  `/application/gst-lookup`, `/application/otp`, `/application/otp/verify`,
  `/application/documents`, and `/application/submit`.
- Admin routes: `/admin/business-verifications`, its application detail/document routes, and
  `/{application_id}/action`.
- Admin actions are reasoned and audited: approve, reject, request information, suspend, restore,
  and re-run GST lookup.
- The seller wizard separates the government record from seller-entered business/contact/address
  data and supports draft resume and multiple approved GST registrations.
- The existing `/seller/verification` navigation and `/admin/verifications` queue are retained;
  legacy approvals now require verified account/business contacts and malware-scanned evidence.

The existing public trust badge is still driven by `Seller.verification_status`. New-flow approval
requires verified account and business contacts plus clean-scanned evidence and is performed only
by an admin. Unverified sellers may continue to maintain their profile and catalogue.

## Production environment and launch checklist

Required production settings are shown in `deploy/.env.example`:

- Generate `BUSINESS_DATA_ENCRYPTION_KEY` with
  `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'`.
- Configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, and `SMTP_FROM`.
- Configure `SMS_PROVIDER_URL` and `SMS_PROVIDER_TOKEN` for a provider adapter that supports the
  documented request shape over HTTPS.
- Keep `RATE_LIMIT_ENABLED=true` and `REDIS_URL` configured in production so OTP resend limits are
  shared across backend instances.
- Run the provided ClamAV service and keep `CLAMAV_HOST=clamav`, `CLAMAV_PORT=3310`.
- Optionally configure GST provider credentials only after contracting/configuring an authorized
  GSP endpoint and validating its response mapping.
- Apply Alembic migrations before traffic; verify `alembic current` reports `bizverify001`.
- Before any production migration, take and restore-test a database backup plus an uploads backup
  and preserve the matching `BUSINESS_DATA_ENCRYPTION_KEY`. A DB-only backup cannot restore private
  evidence. The migration downgrade is destructive to newly collected verification data; do not
  use it as the rollback plan.
- Verify `/ready`, delivery of both OTP channels, malware scanner readiness, private document
  access denial through `/uploads/verification-private/...`, owner/admin document access, and
  admin audit events.
- In a controlled production change window, perform a real lookup using an authorized test/consented
  GSTIN; inspect provider source, timestamp, match classifications, and encryption-backed retrieval.
- Do not display or advertise live government synchronization until an authorized provider is
  configured and a real production lookup has succeeded. MinuteWay is not endorsed by GSTN or any
  government authority.
- Verify seller onboarding, products, catalogue, CRM, orders, Brand Studio, and existing admin
  routes after deployment.

The deployment file does not configure a GSP by default; manual review is the expected honest
fallback until a provider is approved and configured.
