import { useEffect, useState } from 'react'
import { ErrorNote, PageLoader, StatusBadge } from '../../components/ui'
import { api } from '../../lib/api'
import { formatDate } from '../../lib/format'
import type { BusinessVerificationApplication } from '../../lib/types'
import { useApi } from '../../lib/useApi'

const businessTypes = [
  'Sole Proprietorship',
  'Partnership',
  'Private Limited Company',
  'Public Limited Company',
  'LLP',
  'Other / Trust / Institution',
]
const steps = ['Business', 'Registration', 'Government record', 'Ownership', 'Documents', 'Review']
const initialForm = {
  business_type: '',
  business_name: '',
  registration_status: 'registered',
  registration_identifier_type: 'gstin',
  registration_identifier: '',
  store_name: '',
  contact_person: '',
  business_email: '',
  mobile_number: '',
  website: '',
  operational_address: '',
  use_registered_address: true,
  representative_role: '',
}
const documentTypes = [
  ['gst_certificate', 'GST registration certificate'],
  ['business_registration', 'Business registration certificate'],
  ['pan', 'PAN document'],
  ['bank_statement', 'Business bank statement'],
  ['utility_bill', 'Utility bill'],
  ['representative_identity', 'Authorized representative identity proof'],
  ['other', 'Other government-issued document'],
]

type FormState = typeof initialForm

function displayStatus(status: string) {
  const labels: Record<string, string> = {
    api_unavailable: 'API unavailable — manual review',
    exact_match: 'Exact match',
    partial_match: 'Partial match — review required',
    mismatch: 'Mismatch — resolve before submission',
    inactive_registration: 'Inactive GST registration',
    manual_review_required: 'Manual ownership review required',
    contacts_verified: 'Account contacts verified; business control still requires review',
    contact_verification_pending: 'Verify both account contacts',
  }
  return labels[status] ?? status.replaceAll('_', ' ')
}

export default function SellerVerification() {
  const { data, loading, error, reload } = useApi<BusinessVerificationApplication>('/seller/verification/application')
  const [form, setForm] = useState<FormState>(initialForm)
  const [step, setStep] = useState(0)
  const [message, setMessage] = useState('')
  const [submitError, setSubmitError] = useState('')
  const [busy, setBusy] = useState(false)
  const [gstConsent, setGstConsent] = useState(false)
  const [ownershipConsent, setOwnershipConsent] = useState(false)
  const [documentConsent, setDocumentConsent] = useState(false)
  const [otpId, setOtpId] = useState('')
  const [otpChannel, setOtpChannel] = useState<'account_email' | 'account_phone' | 'business_email' | 'business_phone' | ''>('')
  const [otpCode, setOtpCode] = useState('')

  useEffect(() => {
    if (!data) return
    const saved = data.seller_data
    setForm({
      business_type: data.business_type || '',
      business_name: String(saved.business_name || data.seller_name || ''),
      registration_status: data.registration_status || 'registered',
      registration_identifier_type: data.registration_identifier_type || 'gstin',
      registration_identifier: data.registration_identifier || data.gstin || '',
      store_name: String(saved.store_name || ''),
      contact_person: String(saved.contact_person || ''),
      business_email: String(saved.business_email || data.account_contacts.email || ''),
      mobile_number: String(saved.mobile_number || data.account_contacts.phone || ''),
      website: String(saved.website || ''),
      operational_address: String(saved.operational_address || ''),
      use_registered_address: Boolean(saved.use_registered_address ?? true),
      representative_role: String(saved.representative_role || ''),
    })
    setGstConsent(data.consents.some((item) => item.consent_type === 'gst_lookup' && !item.revoked_at))
    setOwnershipConsent(data.consents.some((item) => item.consent_type === 'ownership_contact' && !item.revoked_at))
    setDocumentConsent(data.consents.some((item) => item.consent_type === 'document_processing' && !item.revoked_at))
  }, [data])

  function update<K extends keyof FormState>(field: K, value: FormState[K]) {
    setForm((current) => ({ ...current, [field]: value }))
  }

  async function saveDraft() {
    await api.put('/seller/verification/application', form)
    await reload()
  }

  async function saveConsent(consent_type: 'gst_lookup' | 'ownership_contact' | 'document_processing', granted: boolean) {
    await api.post('/seller/verification/application/consent', { consent_type, granted })
    if (consent_type === 'gst_lookup') setGstConsent(granted)
    else if (consent_type === 'ownership_contact') setOwnershipConsent(granted)
    else setDocumentConsent(granted)
  }

  async function changeConsent(consent_type: 'gst_lookup' | 'ownership_contact' | 'document_processing', granted: boolean) {
    setSubmitError('')
    try {
      await saveConsent(consent_type, granted)
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Could not update consent')
    }
  }

  async function lookupGst() {
    setBusy(true)
    setSubmitError('')
    setMessage('')
    try {
      await saveDraft()
      if (!gstConsent) await saveConsent('gst_lookup', true)
      const result = await api.post<{ status: string; provider: string; government_record: Record<string, string> }>(
        '/seller/verification/application/gst-lookup',
      )
      await reload()
      setMessage(result.status === 'api_unavailable'
        ? 'No authorized GST provider is configured. No government response was retrieved; you can continue with manual document review.'
        : `Government lookup returned ${displayStatus(result.status)}${result.provider ? ` from ${result.provider}` : ''}. Review the record below.`)
      setStep(2)
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'GST lookup could not be completed')
    } finally {
      setBusy(false)
    }
  }

  async function sendOtp(channel: 'account_email' | 'account_phone' | 'business_email' | 'business_phone') {
    setBusy(true)
    setSubmitError('')
    try {
      if (!ownershipConsent) await saveConsent('ownership_contact', true)
      const result = await api.post<{ otp_id: string; channel: 'account_email' | 'account_phone' | 'business_email' | 'business_phone' }>(
        '/seller/verification/application/otp',
        { channel },
      )
      setOtpId(result.otp_id)
      setOtpChannel(result.channel)
      setOtpCode('')
      setMessage(`A one-time code was sent to the selected ${channel.replaceAll('_', ' ')} contact.`)
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Could not send verification code')
    } finally {
      setBusy(false)
    }
  }

  async function verifyOtp() {
    setBusy(true)
    setSubmitError('')
    try {
      await api.post('/seller/verification/application/otp/verify', { otp_id: otpId, code: otpCode })
      setOtpId('')
      setOtpChannel('')
      setOtpCode('')
      await reload()
      setMessage('Account contact verified. This confirms your MWOrigin account contact, not business ownership by itself.')
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Could not verify the code')
    } finally {
      setBusy(false)
    }
  }

  async function uploadDocument(document_type: string, file: File) {
    setBusy(true)
    setSubmitError('')
    const body = new FormData()
    body.append('file', file)
    try {
      await api.upload(
        `/seller/verification/application/documents?document_type=${encodeURIComponent(document_type)}`,
        body,
      )
      await reload()
      setMessage('Document uploaded to private verification storage.')
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Could not upload document')
    } finally {
      setBusy(false)
    }
  }

  async function removeDocument(documentId: string) {
    setBusy(true)
    setSubmitError('')
    try {
      await api.del(`/seller/verification/application/documents/${documentId}`)
      await reload()
      setMessage('The private document was removed. You can upload a replacement.')
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Could not remove the document')
    } finally {
      setBusy(false)
    }
  }

  async function submitApplication() {
    setBusy(true)
    setSubmitError('')
    setMessage('')
    try {
      await saveDraft()
      await api.post('/seller/verification/application/submit')
      await reload()
      setMessage('Application submitted for review. You can continue adding products while the review is in progress.')
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Could not submit the application')
    } finally {
      setBusy(false)
    }
  }

  if (loading) return <PageLoader />
  if (!data) return <ErrorNote message={error || 'Verification application could not be loaded'} />

  const editable = ['draft', 'gst_verified', 'ownership_verification_pending', 'documents_required', 'more_information_required', 'rejected'].includes(data.status)
  const gov = data.government_record
  const sellerFields = [
    ['Legal name', gov.legal_name, form.business_name],
    ['Trade name', gov.trade_name, form.store_name],
    ['GSTIN', gov.gstin, form.registration_identifier_type === 'gstin' ? form.registration_identifier : ''],
    ['Business type', gov.constitution, form.business_type],
    ['Registered address', gov.principal_place_of_business, form.use_registered_address ? 'Using GST-registered address' : form.operational_address],
  ] as const

  async function nextStep() {
    setSubmitError('')
    try {
      if (editable) await saveDraft()
      setStep((current) => Math.min(current + 1, steps.length - 1))
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Could not save your progress')
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Business verification</h1>
          <p>Verify business registration and control. A GSTIN alone does not establish account ownership.</p>
        </div>
        <StatusBadge status={data.status} />
      </div>
      <ErrorNote message={error || submitError} />
      {message ? <div className="alert alert-success mb-2">{message}</div> : null}
      {data.rejection_reason ? <div className="alert alert-amber mb-2">{data.rejection_reason}</div> : null}

      <div className="verify-progress card mb-2" aria-label="Onboarding progress">
        {steps.map((label, index) => (
          <button
            type="button"
            className={`verify-step ${index === step ? 'active' : ''} ${index < step ? 'complete' : ''}`}
            key={label}
            onClick={() => setStep(index)}
          >
            <span>{index + 1}</span>{label}
          </button>
        ))}
      </div>

      <section className="card stack">
        {step === 0 ? (
          <>
            <div><h2>Tell us about your business</h2><p>These details stay separate from the government record and do not overwrite your seller profile.</p></div>
            <div className="form-grid">
              <div className="field"><label>Business type</label><select value={form.business_type} onChange={(event) => update('business_type', event.target.value)}><option value="">Select a business type</option>{businessTypes.map((type) => <option key={type} value={type}>{type}</option>)}</select></div>
              <div className="field"><label>Business name</label><input value={form.business_name} onChange={(event) => update('business_name', event.target.value)} /></div>
              <div className="field"><label>Store name</label><input value={form.store_name} onChange={(event) => update('store_name', event.target.value)} /></div>
              <div className="field"><label>Contact person</label><input value={form.contact_person} onChange={(event) => update('contact_person', event.target.value)} /></div>
              <div className="field"><label>Business email</label><input type="email" value={form.business_email} onChange={(event) => update('business_email', event.target.value)} /></div>
              <div className="field"><label>Business mobile</label><input type="tel" value={form.mobile_number} onChange={(event) => update('mobile_number', event.target.value)} /></div>
              <div className="field"><label>Website</label><input type="url" placeholder="https://" value={form.website} onChange={(event) => update('website', event.target.value)} /></div>
              <label className="verify-consent full"><input type="checkbox" checked={form.use_registered_address} onChange={(event) => update('use_registered_address', event.target.checked)} />Use the GST-registered address as the operational address.</label>
              {!form.use_registered_address ? <div className="field full"><label>Operational address</label><textarea value={form.operational_address} onChange={(event) => update('operational_address', event.target.value)} /></div> : null}
              {form.business_type !== 'Sole Proprietorship' ? <div className="field"><label>Representative role / authority</label><input value={form.representative_role} onChange={(event) => update('representative_role', event.target.value)} placeholder="Director, partner, authorized signatory…" /></div> : null}
            </div>
          </>
        ) : null}

        {step === 1 ? (
          <>
            <div><h2>Registration details</h2><p>Government lookup is available only through a configured authorized provider.</p></div>
            <div className="form-grid">
              <div className="field"><label>Registration status</label><select value={form.registration_status} onChange={(event) => update('registration_status', event.target.value)}><option value="registered">Registered business</option><option value="not_registered">Not yet registered</option></select></div>
              <div className="field"><label>Registration identifier</label><select value={form.registration_identifier_type} onChange={(event) => update('registration_identifier_type', event.target.value)}><option value="gstin">GSTIN</option><option value="cin">CIN</option><option value="llpin">LLPIN</option><option value="udyam">Udyam Registration Number</option><option value="pan">PAN</option><option value="none">No registration number</option></select></div>
              {form.registration_identifier_type !== 'none' ? <div className="field full"><label>{form.registration_identifier_type.toUpperCase()} number</label><input autoComplete="off" value={form.registration_identifier} onChange={(event) => update('registration_identifier', event.target.value.toUpperCase())} /></div> : null}
            </div>
            {form.registration_identifier_type === 'gstin' && form.registration_status === 'registered' ? (
              <label className="verify-consent"><input type="checkbox" checked={gstConsent} onChange={(event) => void changeConsent('gst_lookup', event.target.checked)} /> I consent to a GST taxpayer lookup through MinuteWay’s configured authorized provider. I understand the provider response will be recorded securely with its source and retrieval time.</label>
            ) : null}
            {form.registration_identifier_type === 'gstin' && form.registration_status === 'registered' ? <button className="btn btn-primary" type="button" disabled={busy || !form.registration_identifier} onClick={() => void lookupGst()}>{busy ? 'Checking…' : 'Save and check GSTIN'}</button> : <div className="alert alert-info">No government lookup is configured for this identifier. Supporting documents will be reviewed manually.</div>}
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => void saveConsent('gst_lookup', false)} disabled={!gstConsent}>Revoke GST lookup consent</button>
          </>
        ) : null}

        {step === 2 ? (
          <>
            <div><h2>Government record and your details</h2><p>Only a real provider response appears here. No response is represented as unavailable, never as a successful match.</p></div>
            <div className="row-between"><strong>Government record</strong><StatusBadge status={data.gst_lookup_status} /></div>
            {Object.keys(gov).length ? (
              <div className="grid-3">{[
                ['Legal business name', gov.legal_name],
                ['Trade name', gov.trade_name],
                ['GSTIN', gov.gstin],
                ['Registration status', gov.status],
                ['Constitution', gov.constitution],
                ['Registration date', gov.registration_date],
                ['Principal place of business', gov.principal_place_of_business],
              ].map(([label, value]) => <div className="card card-flat" key={label}><div className="small muted">{label}</div><strong>{value || 'Not returned by provider'}</strong></div>)}</div>
            ) : <div className="alert alert-amber">Government record unavailable. Continue using the manual document review path; no government data was retrieved.</div>}
            <div><h3>Seller-provided information</h3></div>
            <div className="stack">
              {sellerFields.map(([label, government, sellerValue]) => {
                const hasBoth = Boolean(government && sellerValue)
                const equal = String(government ?? '').trim().toLowerCase() === String(sellerValue ?? '').trim().toLowerCase()
                return <div className={`verify-compare ${hasBoth && !equal ? 'mismatch' : ''}`} key={label}>
                  <strong>{label}</strong><span>Government: {government || 'Not available'}</span><span>Seller: {sellerValue || 'Not supplied'}</span>
                  {hasBoth && !equal ? <em>Values differ; an administrator will review rather than silently overwrite either value.</em> : null}
                </div>
              })}
            </div>
            {data.gst_lookup_at ? <small>Source: {data.gst_provider} · retrieved {formatDate(data.gst_lookup_at)}</small> : null}
            <button type="button" className="btn btn-ghost" disabled={busy || form.registration_identifier_type !== 'gstin'} onClick={() => void lookupGst()}>Run GST lookup again</button>
          </>
        ) : null}

        {step === 3 ? (
          <>
            <div><h2>Confirm control of this MWOrigin account</h2><p>Codes confirm access to your existing account contacts only. They do not prove ownership of the business; an administrator reviews the supporting evidence.</p></div>
            <div className="verify-contact">
              <div><strong>MWOrigin account email</strong><div>{data.account_contacts.email}</div><StatusBadge status={data.account_contacts.email_verified ? 'verified' : 'pending'} /><button className="btn btn-ghost btn-sm mt-1" disabled={busy || data.account_contacts.email_verified} onClick={() => void sendOtp('account_email')}>Send account email code</button></div>
              <div><strong>MWOrigin account mobile</strong><div>{data.account_contacts.phone || 'No mobile on account'}</div><StatusBadge status={data.account_contacts.phone_verified ? 'verified' : 'pending'} /><button className="btn btn-ghost btn-sm mt-1" disabled={busy || data.account_contacts.phone_verified || !data.account_contacts.phone} onClick={() => void sendOtp('account_phone')}>Send account mobile code</button></div>
              <div><strong>Business email</strong><div>{form.business_email || 'Same as account email'}</div><StatusBadge status={data.business_email_verified ? 'verified' : 'pending'} /><button className="btn btn-ghost btn-sm mt-1" disabled={busy || data.business_email_verified} onClick={() => void sendOtp('business_email')}>Send business email code</button></div>
              <div><strong>Business mobile</strong><div>{form.mobile_number || 'Same as account mobile'}</div><StatusBadge status={data.business_phone_verified ? 'verified' : 'pending'} /><button className="btn btn-ghost btn-sm mt-1" disabled={busy || data.business_phone_verified || !form.mobile_number} onClick={() => void sendOtp('business_phone')}>Send business mobile code</button></div>
            </div>
            <label className="verify-consent"><input type="checkbox" checked={ownershipConsent} onChange={(event) => void changeConsent('ownership_contact', event.target.checked)} /> I consent to confirming the email and mobile already saved on my MWOrigin account for this application.</label>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => void saveConsent('ownership_contact', false)} disabled={!ownershipConsent}>Revoke contact verification consent</button>
            {otpId ? <div className="row"><label className="field"><span>Code sent to {otpChannel.replaceAll('_', ' ')}</span><input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={otpCode} onChange={(event) => setOtpCode(event.target.value.replace(/\D/g, '').slice(0, 6))} /></label><button className="btn btn-primary" type="button" disabled={busy || otpCode.length !== 6} onClick={() => void verifyOtp()}>Verify code</button></div> : null}
            {data.ownership_status ? <div className="alert alert-info">{displayStatus(data.ownership_status)}</div> : null}
          </>
        ) : null}

        {step === 4 ? (
          <>
            <div><h2>Supporting documents</h2><p>Files are encrypted in private storage and are not served from public upload URLs. PDF, JPEG and PNG are accepted, up to 5 MB.</p></div>
            <label className="verify-consent"><input type="checkbox" checked={documentConsent} onChange={(event) => void changeConsent('document_processing', event.target.checked)} /> I consent to MinuteWay processing and securely storing these private verification documents for this application. I understand access is restricted to me and authorized reviewers.</label>
            <div className="form-grid">{documentTypes.map(([kind, label]) => <div className="field" key={kind}><label>{label}</label><input type="file" accept="application/pdf,image/jpeg,image/png,.pdf,.jpg,.jpeg,.png" disabled={busy || !editable || !documentConsent} onChange={(event) => { const file = event.target.files?.[0]; if (file) void uploadDocument(kind, file); event.currentTarget.value = '' }} /></div>)}</div>
            {data.documents.length ? <div className="stack">{data.documents.map((document) => <div className="row-between card card-flat" key={document.id}><span><strong>{document.filename}</strong><small className="block">{document.document_type.replaceAll('_', ' ')} · uploaded {formatDate(document.uploaded_at)} · scan {document.scan_status}</small></span><div className="row"><button className="btn btn-ghost btn-sm" onClick={() => void api.preview(document.url)}>Preview / download</button>{editable ? <button className="btn btn-danger btn-sm" disabled={busy} onClick={() => void removeDocument(document.id)}>Remove</button> : null}</div></div>)}</div> : <div className="alert alert-amber">At least one supporting document is required to submit.</div>}
          </>
        ) : null}

        {step === 5 ? (
          <>
            <div><h2>Review and submit</h2><p>Check the information before sending it for review.</p></div>
            <div className="grid-3">
              <div><small>Business</small><strong className="block">{form.business_name || data.seller_name}</strong><span>{form.business_type}</span></div>
              <div><small>Identifier</small><strong className="block">{form.registration_identifier_type.toUpperCase()} · {form.registration_identifier_type === 'pan' ? 'Saved securely' : form.registration_identifier || 'Not provided'}</strong><span>{form.registration_status === 'registered' ? 'Registered' : 'Not registered'}</span></div>
              <div><small>Government match</small><strong className="block">{displayStatus(data.gst_lookup_status)}</strong><span>{data.gst_provider || 'Manual review path'}</span></div>
              <div><small>Account email</small><strong className="block">{data.account_contacts.email}</strong><span>{data.account_contacts.email_verified ? 'Verified' : 'Not verified'}</span></div>
              <div><small>Account mobile</small><strong className="block">{data.account_contacts.phone || 'Not set'}</strong><span>{data.account_contacts.phone_verified ? 'Verified' : 'Not verified'}</span></div>
              <div><small>Documents</small><strong className="block">{data.documents.length} uploaded</strong><span>Every decision requires human review.</span></div>
            </div>
            {data.history.length ? <div><h3>Application history</h3>{data.history.map((event, index) => <div className="small muted" key={`${event.event_type}-${index}`}>{formatDate(event.created_at)} · {event.event_type.replaceAll('_', ' ')}{event.reason ? ` · ${event.reason}` : ''}</div>)}</div> : null}
            {editable ? <button className="btn btn-primary" type="button" disabled={busy} onClick={() => void submitApplication()}>{busy ? 'Submitting…' : 'Submit for verification'}</button> : <div className="alert alert-info">Your application is {data.status.replaceAll('_', ' ')}. You can keep updating your seller profile and catalogue while it is reviewed.</div>}
            {data.status === 'approved' ? <button className="btn btn-ghost" type="button" disabled={busy} onClick={async () => { try { await api.post('/seller/verification/application/new'); setStep(0); await reload() } catch (err) { setSubmitError(err instanceof Error ? err.message : 'Could not start another registration') } }}>Add another GST registration</button> : null}
          </>
        ) : null}

        <div className="row-between mt-2">
          <button type="button" className="btn btn-ghost" disabled={step === 0} onClick={() => setStep((current) => Math.max(0, current - 1))}>Back</button>
          <div className="row">
            {editable ? <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => void saveDraft()}>Save draft</button> : null}
            {step < steps.length - 1 ? <button type="button" className="btn btn-primary" onClick={() => void nextStep()}>Save and continue</button> : null}
          </div>
        </div>
      </section>
    </>
  )
}
