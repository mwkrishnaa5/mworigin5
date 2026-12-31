import { useState } from 'react'
import { EmptyState, ErrorNote, PageLoader, StatusBadge } from '../../components/ui'
import { api } from '../../lib/api'
import { formatDate } from '../../lib/format'
import type { Page } from '../../lib/types'
import { useApi } from '../../lib/useApi'

interface VerificationQueueItem {
  id: string
  seller_id: string
  seller_name: string
  seller_slug: string
  seller_status: string
  business_type: string
  gstin: string
  gst_status: string
  legal_name: string
  trade_name: string
  account_email: string
  email_verified: boolean
  phone: string
  phone_verified: boolean
  status: string
  submitted_at: string
  updated_at: string
}

interface VerificationDetails {
  id: string
  seller_name: string
  status: string
  business_type: string
  gstin: string
  gst_lookup_status: string
  gst_provider: string
  gst_lookup_at: string | null
  government_record: Record<string, string>
  match_results: Record<string, boolean | null>
  seller_data: Record<string, string | boolean>
  ownership_status: string
  business_email_verified: boolean
  business_phone_verified: boolean
  ownership_attempts: { method: string; status: string; attempted_at: string }[]
  account_contacts: { email: string; email_verified: boolean; phone: string; phone_verified: boolean }
  documents: { id: string; document_type: string; filename: string; scan_status: string; uploaded_at: string; url: string }[]
  history: { event_type: string; from_status: string; to_status: string; reason: string; created_at: string; actor_name: string }[]
  lookup_history: { provider: string; status: string; matches: Record<string, boolean | null>; retrieved_at: string }[]
  reviewer: { name: string; reviewed_at: string | null }
}

const reviewStatuses = [
  'submitted_for_review',
  'under_admin_review',
  'more_information_required',
  'approved',
  'rejected',
  'suspended',
]
const actions = [
  ['approve', 'Approve'],
  ['reject', 'Reject'],
  ['request_information', 'Request information'],
  ['suspend', 'Suspend'],
  ['restore', 'Restore'],
  ['rerun_gst', 'Re-run GST lookup'],
] as const

export default function AdminVerifications() {
  const [status, setStatus] = useState('submitted_for_review')
  const [selectedId, setSelectedId] = useState('')
  const [reason, setReason] = useState('')
  const [actionError, setActionError] = useState('')
  const [busy, setBusy] = useState(false)
  const { data, loading, error, reload } = useApi<Page<VerificationQueueItem>>(
    `/admin/business-verifications?status=${status}`,
    [status],
  )
  const detailPath = selectedId ? `/admin/business-verifications/${selectedId}` : null
  const detail = useApi<VerificationDetails>(detailPath, [selectedId])

  async function act(action: (typeof actions)[number][0]) {
    if (!selectedId || !reason.trim()) {
      setActionError('Enter a reason for this review action.')
      return
    }
    setBusy(true)
    setActionError('')
    try {
      await api.post(`/admin/business-verifications/${selectedId}/action`, { action, reason: reason.trim() })
      setReason('')
      await Promise.all([reload(), detail.reload()])
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not update verification')
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <div className="page-head">
        <div><h1>Business verification</h1><p>Review government lookup evidence, account-contact verification and private supporting documents. Approval is not based on GST registration alone.</p></div>
      </div>
      <div className="pill-row mb-2">
        {reviewStatuses.map((value) => <button key={value} className={`pill ${status === value ? 'active' : ''}`} onClick={() => { setStatus(value); setSelectedId('') }}>{value.replaceAll('_', ' ')}</button>)}
      </div>
      <ErrorNote message={error || detail.error || actionError} />
      {loading ? <PageLoader /> : data?.items.length ? (
        <div className="verify-admin-grid">
          <div className="stack">
            {data.items.map((item) => (
              <button type="button" className={`card verify-queue-item ${selectedId === item.id ? 'selected' : ''}`} key={item.id} onClick={() => setSelectedId(item.id)}>
                <div className="row-between"><strong>{item.seller_name}</strong><StatusBadge status={item.status} /></div>
                <div className="small muted">{item.business_type} · {item.gstin || 'No GSTIN'} · updated {formatDate(item.updated_at)}</div>
                <div className="small">{item.legal_name || 'Government name unavailable'} · {item.account_email}</div>
              </button>
            ))}
          </div>

          {selectedId && detail.loading ? <PageLoader /> : selectedId && detail.data ? (
            <section className="card stack">
              <div className="row-between"><div><h2>{detail.data.seller_name}</h2><span className="small muted">Application {detail.data.id}</span></div><StatusBadge status={detail.data.status} /></div>
              {detail.data.reviewer.reviewed_at ? <div className="small muted">Last decision by {detail.data.reviewer.name || 'an inactive reviewer'} · {formatDate(detail.data.reviewer.reviewed_at)}</div> : null}

              <div className="verify-admin-section">
                <h3>Government record</h3>
                <div className="grid-3">{[
                  ['Legal name', detail.data.government_record.legal_name],
                  ['Trade name', detail.data.government_record.trade_name],
                  ['GSTIN', detail.data.government_record.gstin || detail.data.gstin],
                  ['Registration status', detail.data.government_record.status],
                  ['Constitution', detail.data.government_record.constitution],
                  ['Taxpayer type', detail.data.government_record.taxpayer_type],
                  ['Registration date', detail.data.government_record.registration_date],
                  ['Principal address', detail.data.government_record.principal_place_of_business],
                  ['Provider reference', detail.data.government_record.provider_reference_id],
                  ['Provider response time', detail.data.government_record.provider_response_at],
                ].map(([label, value]) => <div key={label}><small>{label}</small><strong className="block">{value || 'Unavailable'}</strong></div>)}</div>
                <div className="row mt-1"><StatusBadge status={detail.data.gst_lookup_status} /><small>{detail.data.gst_provider || 'No provider response'} {detail.data.gst_lookup_at ? `· ${formatDate(detail.data.gst_lookup_at)}` : ''}</small></div>
                <div className="verify-match-grid mt-1">{Object.entries(detail.data.match_results).map(([field, matched]) => <div key={field}><span>{field.replaceAll('_', ' ')}</span><StatusBadge status={matched === true ? 'verified' : matched === false ? 'rejected' : 'pending'} /></div>)}</div>
              </div>

              <div className="verify-admin-section">
                <h3>Seller-provided information</h3>
                <div className="grid-3">{[
                  ['Business name', detail.data.seller_data.business_name],
                  ['Store name', detail.data.seller_data.store_name],
                  ['Contact person', detail.data.seller_data.contact_person],
                  ['Business email', detail.data.seller_data.business_email],
                  ['Website', detail.data.seller_data.website],
                  ['Operational address', detail.data.seller_data.operational_address],
                  ['Representative role', detail.data.seller_data.representative_role],
                ].map(([label, value]) => <div key={String(label)}><small>{String(label)}</small><strong className="block">{String(value || '—')}</strong></div>)}</div>
              </div>

              <div className="verify-admin-section">
                <h3>MWOrigin account ownership evidence</h3>
                <div className="grid-3"><div>Account email <strong className="block">{detail.data.account_contacts.email}</strong><StatusBadge status={detail.data.account_contacts.email_verified ? 'verified' : 'pending'} /></div><div>Account mobile <strong className="block">{detail.data.account_contacts.phone || '—'}</strong><StatusBadge status={detail.data.account_contacts.phone_verified ? 'verified' : 'pending'} /></div><div>Business email / mobile <strong className="block">{detail.data.business_email_verified && detail.data.business_phone_verified ? 'Both confirmed' : 'Confirmation pending'}</strong><StatusBadge status={detail.data.ownership_status} /></div></div>
                {detail.data.ownership_attempts.map((attempt, index) => <div className="small muted" key={`${attempt.method}-${index}`}>{attempt.method.replaceAll('_', ' ')} · {attempt.status} · {formatDate(attempt.attempted_at)}</div>)}
                <p className="small muted mt-1">Account-contact OTP confirms access to this MWOrigin account, not business control. Assess representative documents and company/partnership authority separately.</p>
              </div>

              <div className="verify-admin-section">
                <h3>Supporting documents</h3>
                {detail.data.documents.length ? detail.data.documents.map((document) => <div className="row-between card card-flat mb-1" key={document.id}><span><strong>{document.document_type.replaceAll('_', ' ')}</strong><small className="block">{document.filename} · {document.scan_status} · uploaded {formatDate(document.uploaded_at)}</small></span><button className="btn btn-ghost btn-sm" onClick={() => void api.preview(document.url)}>Preview / download</button></div>) : <div className="small muted">No supporting documents.</div>}
              </div>

              <div className="verify-admin-section">
                <h3>GST lookup history</h3>
                {detail.data.lookup_history.length ? detail.data.lookup_history.map((lookup, index) => <div className="row-between small" key={`${lookup.retrieved_at}-${index}`}><span>{lookup.provider || 'Unavailable'} · {formatDate(lookup.retrieved_at)}</span><StatusBadge status={lookup.status} /></div>) : <div className="small muted">No government lookup performed.</div>}
              </div>

              <div className="verify-admin-section">
                <h3>Application history</h3>
                {detail.data.history.map((event, index) => <div className="small muted" key={`${event.event_type}-${index}`}>{formatDate(event.created_at)} · {event.event_type.replaceAll('_', ' ')} · {event.actor_name} · {event.reason || event.from_status || '—'}</div>)}
              </div>

              <div className="verify-admin-actions">
                <label className="field"><span>Decision / action reason (required)</span><textarea value={reason} onChange={(event) => setReason(event.target.value)} maxLength={2000} /></label>
                <div className="row">{actions.map(([action, label]) => <button key={action} type="button" className={action === 'approve' ? 'btn btn-primary btn-sm' : action === 'reject' || action === 'suspend' ? 'btn btn-danger btn-sm' : 'btn btn-ghost btn-sm'} disabled={busy} onClick={() => void act(action)}>{label}</button>)}</div>
              </div>
            </section>
          ) : <EmptyState title="Select an application" description="Choose a seller application to review its evidence and history." />}
        </div>
      ) : <EmptyState title={`No ${status.replaceAll('_', ' ')} applications`} />}
    </>
  )
}
