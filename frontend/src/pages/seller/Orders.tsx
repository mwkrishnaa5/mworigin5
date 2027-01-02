import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ErrorNote, PageLoader, StatusBadge } from '../../components/ui'
import { api, queryString } from '../../lib/api'
import { formatDate, formatINR, titleCase } from '../../lib/format'
import type { Order, OrderComplaint, Page, SellerWebsite } from '../../lib/types'
import { useApi } from '../../lib/useApi'

const STATUSES = ['pending', 'confirmed', 'packed', 'shipped', 'delivered', 'cancelled', 'returned']
function whatsappNumber(phone: string): string {
  const digits = phone.replace(/\D/g, '')
  return digits.length === 10 ? `91${digits}` : digits
}

export default function SellerOrders() {
  const [params] = useSearchParams()
  const [status, setStatus] = useState('')
  const [source, setSource] = useState(params.get('source') || '')
  const [q, setQ] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [selectedId, setSelectedId] = useState('')
  const filters = { status, source, q, date_from: dateFrom, date_to: dateTo, page_size: 50 }
  const path = `/seller/orders${queryString(filters)}`
  const exportPath = `/api/v1/seller/website/orders/export${queryString({ status, source, q, date_from: dateFrom, date_to: dateTo })}`
  const { data, loading, error, reload } = useApi<Page<Order>>(path, [status, source, q, dateFrom, dateTo])
  const { data: selected, reload: reloadSelected } = useApi<Order>(selectedId ? `/seller/orders/${selectedId}` : null)
  const { data: website } = useApi<SellerWebsite | null>('/seller/website')
  const [form, setForm] = useState({ status: '', courier: '', tracking_number: '', tracking_url: '', internal_notes: '' })
  const [complaintNotes, setComplaintNotes] = useState<Record<string, string>>({})
  const [message, setMessage] = useState('')
  const [actionError, setActionError] = useState('')
  const [busy, setBusy] = useState(false)
  const [photoBusy, setPhotoBusy] = useState(false)
  const [paymentShareUrl, setPaymentShareUrl] = useState('')
  const [returnReason, setReturnReason] = useState('')

  useEffect(() => {
    if (!selected) return
    setForm({
      status: selected.status,
      courier: selected.courier,
      tracking_number: selected.tracking_number,
      tracking_url: selected.tracking_url,
      internal_notes: selected.internal_notes,
    })
  }, [selected])

  useEffect(() => {
    setPaymentShareUrl('')
  }, [selectedId])

  async function save() {
    if (!selected) return
    setBusy(true)
    setActionError('')
    setMessage('')
    try {
      await api.patch(`/seller/orders/${selected.id}`, form)
      await Promise.all([reload(), reloadSelected()])
      setMessage('Order updated. The customer tracking page shows the new status.')
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not update order')
    } finally {
      setBusy(false)
    }
  }

  async function quick(next: string) {
    if (!selected) return
    setBusy(true)
    setActionError('')
    try {
      await api.patch(`/seller/orders/${selected.id}`, {
        status: next,
        ...(next === 'shipped' ? {
          courier: form.courier,
          tracking_number: form.tracking_number,
          tracking_url: form.tracking_url,
        } : {}),
      })
      await Promise.all([reload(), reloadSelected()])
      setMessage(`Order marked ${next}.`)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not update order')
    } finally {
      setBusy(false)
    }
  }

  async function confirmPayment() {
    if (!selected) return
    setBusy(true)
    setActionError('')
    try {
      await api.post(`/seller/orders/${selected.id}/payment-confirm`)
      await Promise.all([reload(), reloadSelected()])
      setMessage('Payment confirmed after seller reconciliation.')
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not confirm payment')
    } finally {
      setBusy(false)
    }
  }

  async function requestRazorpayRefund() {
    if (!selected) return
    setBusy(true)
    setActionError('')
    try {
      const result = await api.post<{ status: string; refund_id: string }>(`/seller/orders/${selected.id}/refund`)
      await Promise.all([reload(), reloadSelected()])
      setMessage(result.status === 'refund_pending'
        ? 'Refund request accepted by Razorpay. The order will show refunded only after the signed settlement webhook arrives.'
        : 'Refund request updated.')
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not request Razorpay refund')
    } finally {
      setBusy(false)
    }
  }

  async function generatePaymentLink() {
    if (!selected) return
    setBusy(true)
    setActionError('')
    setPaymentShareUrl('')
    try {
      const result = await api.post<{ url: string; order_number: string; total_paise: number }>(`/seller/orders/${selected.id}/payment-link`)
      const customerUrl = new URL(result.url, window.location.origin).toString()
      const phone = whatsappNumber(selected.customer_phone)
      const message = `Hello ${selected.customer_name}, please pay ₹${(result.total_paise / 100).toFixed(2)} for MWOrigin order ${result.order_number} using PhonePe or any UPI app: ${customerUrl}. After payment, submit your UPI transaction reference on that page so we can reconcile it.`
      setPaymentShareUrl(`https://wa.me/${phone}?text=${encodeURIComponent(message)}`)
      await Promise.all([reload(), reloadSelected()])
      setMessage('UPI payment link is ready. Open WhatsApp to send it to the customer.')
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not create payment link')
    } finally {
      setBusy(false)
    }
  }

  async function updateComplaint(complaint: OrderComplaint, status: string) {
    if (!selected) return
    setBusy(true)
    setActionError('')
    try {
      await api.patch(`/seller/orders/${selected.id}/complaints/${complaint.id}`, {
        status,
        resolution_note: complaintNotes[complaint.id] ?? complaint.resolution_note,
      })
      await reloadSelected()
      setMessage('Complaint updated. The customer can see the response on the order page.')
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not update complaint')
    } finally {
      setBusy(false)
    }
  }

  async function uploadPhoto(file: File | undefined) {
    if (!selected || !file) return
    setPhotoBusy(true)
    setActionError('')
    try {
      const body = new FormData()
      body.append('file', file)
      await api.upload<Order>(`/seller/orders/${selected.id}/package-photos`, body)
      await Promise.all([reload(), reloadSelected()])
      setMessage('Package photo added. The customer can see it on the tracking page.')
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not upload package photo')
    } finally {
      setPhotoBusy(false)
    }
  }

  async function bookDelhivery() {
    if (!selected) return
    setBusy(true)
    setActionError('')
    try {
      const result = await api.post<{ waybill: string }>(`/seller/orders/${selected.id}/delhivery/book`)
      await Promise.all([reload(), reloadSelected()])
      setMessage(`Delhivery shipment booked. Waybill: ${result.waybill}`)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not book Delhivery shipment')
    } finally {
      setBusy(false)
    }
  }

  async function refreshDelhivery() {
    if (!selected) return
    setBusy(true)
    setActionError('')
    try {
      const result = await api.post<{ provider_status: string; order_status: string }>(`/seller/orders/${selected.id}/delhivery/refresh-tracking`)
      await Promise.all([reload(), reloadSelected()])
      setMessage(`Delhivery status: ${result.provider_status || result.order_status}`)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not refresh Delhivery tracking')
    } finally {
      setBusy(false)
    }
  }

  async function createDelhiveryReturn() {
    if (!selected || returnReason.trim().length < 3) return
    setBusy(true)
    setActionError('')
    try {
      const result = await api.post<{ return_waybill: string }>(
        `/seller/orders/${selected.id}/delhivery/return?reason=${encodeURIComponent(returnReason.trim())}`,
      )
      await Promise.all([reload(), reloadSelected()])
      setMessage(`Delhivery reverse pickup created. Return waybill: ${result.return_waybill}`)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not create Delhivery return pickup')
    } finally {
      setBusy(false)
    }
  }

  async function removePhoto(index: number) {
    if (!selected) return
    setPhotoBusy(true)
    setActionError('')
    try {
      await api.del<Order>(`/seller/orders/${selected.id}/package-photos/${index}`)
      await Promise.all([reload(), reloadSelected()])
      setMessage('Package photo removed.')
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not remove package photo')
    } finally {
      setPhotoBusy(false)
    }
  }

  return (
    <div>
      <div className="row-between mb-2">
        <div>
          <h1 style={{ marginBottom: 4 }}>Orders</h1>
          <p className="muted">Orders placed on your Mworigin website or handed off from an enquiry. The website admin page shows the same website orders.</p>
        </div>
        {website?.status === 'published' ? (
          <a className="btn btn-ghost" href={`/site/${website.slug}/admin`} target="_blank" rel="noreferrer">Website admin</a>
        ) : null}
      </div>

      <div className="card mb-2">
        <div className="row" style={{ gap: '0.6rem', flexWrap: 'wrap' }}>
          <input className="grow" placeholder="Search order, customer, email, phone or tracking" value={q} onChange={(event) => setQ(event.target.value)} />
          <select value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="">All statuses</option>
            {STATUSES.map((value) => <option key={value} value={value}>{titleCase(value)}</option>)}
          </select>
          <select value={source} onChange={(event) => setSource(event.target.value)}>
            <option value="">All sources</option>
            <option value="website">Website orders</option>
            <option value="handoff">Enquiry handoff</option>
            <option value="external">External checkout</option>
          </select>
          <label className="small">From<input type="date" value={dateFrom} onChange={(event) => setDateFrom(event.target.value)} /></label>
          <label className="small">To<input type="date" value={dateTo} onChange={(event) => setDateTo(event.target.value)} /></label>
          <a className="btn btn-ghost btn-sm" href={exportPath}>Export CSV</a>
        </div>
      </div>

      <ErrorNote message={error ?? ''} />

      <div className="split" style={{ alignItems: 'start' }}>
        <div className="card">
          {loading ? <PageLoader /> : null}
          {!loading && !data?.items.length ? (
            <div className="empty-state">
              <h3>No orders yet</h3>
              <p>Enable orders on your website. Customers can then checkout there, and enquiry items can be handed off into the same cart.</p>
            </div>
          ) : null}
          <div className="table-wrap">
            <table>
              <thead><tr><th>Order</th><th>Customer</th><th>Total</th><th>Status</th><th>Placed</th></tr></thead>
              <tbody>
                {(data?.items ?? []).map((order) => (
                  <tr key={order.id} onClick={() => setSelectedId(order.id)} style={{ cursor: 'pointer' }}>
                    <td><strong>{order.number}</strong><div className="small muted">{order.items.length} item(s) · {order.source}{order.website_name ? ` · ${order.website_name}` : ''}</div></td>
                    <td>{order.customer_name}<div className="small muted">{order.customer_phone}</div></td>
                    <td>{formatINR(order.total_paise)}</td>
                    <td><StatusBadge status={order.status} /><div className="small muted">{titleCase(order.payment_status)}</div></td>
                    <td className="small">{formatDate(order.placed_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <aside className="card sticky order-panel" style={{ minWidth: 330 }}>
          {!selected ? (
            <div className="empty-state"><h3>Select an order</h3><p>Open an order to update fulfilment, payment and tracking.</p></div>
          ) : (
            <div className="stack">
              <div className="row-between">
                <div>
                  <h2 style={{ margin: 0 }}>{selected.number}</h2>
                  <div className="small muted">{formatDate(selected.placed_at)} · {selected.source}</div>
                </div>
                <StatusBadge status={selected.status} />
              </div>
              <ErrorNote message={actionError} />
              {message ? <div className="alert alert-success">{message}</div> : null}

              <div className="stack" style={{ gap: '0.35rem' }}>
                {selected.items.map((item) => (
                  <div key={item.id} className="row-between small">
                    <span>{item.product_name} × {item.quantity}</span>
                    <strong>{formatINR(item.line_total_paise)}</strong>
                  </div>
                ))}
                <div className="divider" />
                <div className="row-between"><strong>Total</strong><strong>{formatINR(selected.total_paise)}</strong></div>
              </div>

              <div className="card" style={{ boxShadow: 'none', background: '#f8fafc' }}>
                <div className="small"><strong>{selected.customer_name}</strong></div>
                <div className="small muted">{selected.customer_phone} · {selected.customer_email}</div>
                <div className="small muted">{selected.shipping_address}, {selected.shipping_city} {selected.shipping_pincode}</div>
              </div>

              <div className="row" style={{ gap: '0.4rem', flexWrap: 'wrap' }}>
                {selected.status === 'pending' ? <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => void quick('confirmed')}>Confirm</button> : null}
                {selected.status === 'confirmed' ? <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => void quick('packed')}>Mark packed</button> : null}
                {selected.status === 'packed' ? <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => void quick('shipped')}>Mark shipped</button> : null}
                {selected.status === 'shipped' ? <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => void quick('delivered')}>Mark delivered</button> : null}
              </div>

              <label className="small">Order status
                <select value={form.status} onChange={(event) => setForm({ ...form, status: event.target.value })}>
                  {STATUSES.map((value) => <option key={value} value={value}>{titleCase(value)}</option>)}
                </select>
              </label>
              <label className="small">Courier<input value={form.courier} onChange={(event) => setForm({ ...form, courier: event.target.value })} placeholder="Delhivery, India Post..." /></label>
              <label className="small">Tracking number<input value={form.tracking_number} onChange={(event) => setForm({ ...form, tracking_number: event.target.value })} /></label>
              <label className="small">Tracking URL<input value={form.tracking_url} onChange={(event) => setForm({ ...form, tracking_url: event.target.value })} placeholder="https://..." /></label>
              {selected.courier === 'Delhivery' ? (
                <div className="card" style={{ boxShadow: 'none', background: '#f8fafc' }}>
                  <strong className="small">Delhivery shipment</strong>
                  {selected.tracking_number ? (
                    <div className="row" style={{ gap: '0.4rem', flexWrap: 'wrap' }}>
                      <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => void refreshDelhivery()}>Refresh tracking</button>
                      <a className="btn btn-ghost btn-sm" href={`/api/v1/seller/orders/${selected.id}/delhivery/label`} target="_blank" rel="noreferrer">Download label</a>
                    </div>
                  ) : (
                    <button className="btn btn-primary btn-sm" disabled={busy || selected.status !== 'packed'} onClick={() => void bookDelhivery()}>
                      Book Delhivery shipment
                    </button>
                  )}
                  {selected.status === 'delivered' ? (
                    <div className="stack mt-1" style={{ gap: '0.35rem' }}>
                      <label className="small">Return reason
                        <input value={returnReason} maxLength={250} onChange={(event) => setReturnReason(event.target.value)} placeholder="Reason for customer return" />
                      </label>
                      <button className="btn btn-ghost btn-sm" disabled={busy || returnReason.trim().length < 3} onClick={() => void createDelhiveryReturn()}>
                        Create reverse pickup
                      </button>
                    </div>
                  ) : null}
                </div>
              ) : null}
              <label className="small">Internal notes<textarea rows={3} value={form.internal_notes} onChange={(event) => setForm({ ...form, internal_notes: event.target.value })} /></label>
              <button className="btn btn-primary" disabled={busy} onClick={() => void save()}>Save order</button>

              <div className="card" style={{ boxShadow: 'none', background: '#f8fafc' }}>
                <div className="row-between">
                  <strong className="small">Payment</strong>
                  <StatusBadge status={selected.payment_status} />
                </div>
                <div className="small muted">Method: {titleCase(selected.payment_method)}</div>
                {selected.payment_reference ? (
                  <div className="small mt-1">Buyer reference: <strong>{selected.payment_reference}</strong></div>
                ) : null}
                <p className="small muted">Confirm only after checking your own UPI/bank account or receiving COD. Mworigin does not verify or collect payment.</p>
                {selected.payment_method === 'razorpay' && selected.payment_status === 'refund_pending' ? (
                  <p className="small muted">Razorpay refund requested. Waiting for authenticated settlement confirmation.</p>
                ) : null}
                {selected.payment_method === 'razorpay' && selected.payment_status === 'paid' ? (
                  <button className="btn btn-ghost btn-sm mt-1" disabled={busy} onClick={() => void requestRazorpayRefund()}>
                    Request full Razorpay refund
                  </button>
                ) : null}
                {selected.payment_method !== 'razorpay' && !['paid', 'refunded', 'refund_pending'].includes(selected.payment_status) ? (
                  <button
                    className="btn btn-ghost btn-sm"
                    disabled={busy || (selected.payment_method === 'cod' ? selected.status !== 'delivered' : !selected.payment_reference)}
                    onClick={() => void confirmPayment()}
                  >
                    Confirm reconciled payment
                  </button>
                ) : null}
                { !['paid', 'refunded', 'refund_pending'].includes(selected.payment_status) && !['cancelled', 'returned'].includes(selected.status) && website?.upi_id ? (
                  <button className="btn btn-primary btn-sm mt-1" disabled={busy} onClick={() => void generatePaymentLink()}>
                    Generate UPI payment link
                  </button>
                ) : null}
                {paymentShareUrl ? (
                  <a className="btn btn-ghost btn-sm mt-1" href={paymentShareUrl} target="_blank" rel="noreferrer">
                    Send payment link on WhatsApp
                  </a>
                ) : null}
                {selected.payment_status === 'paid' && selected.website_slug ? (
                  <a
                    className="btn btn-primary btn-sm mt-1"
                    href={`https://wa.me/${whatsappNumber(selected.customer_phone)}?text=${encodeURIComponent(`Payment is confirmed for MWOrigin order ${selected.number}. Your invoice and live order tracking are available here: ${window.location.origin}/site/${selected.website_slug}/order/${selected.public_token}`)}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Send invoice + tracking on WhatsApp
                  </a>
                ) : null}
              </div>

              {selected.complaints?.length ? (
                <div className="card" style={{ boxShadow: 'none', background: '#fffaf5' }}>
                  <strong className="small">Customer complaints and evidence</strong>
                  {selected.complaints.map((complaint) => (
                    <div className="stack mt-1" key={complaint.id} style={{ gap: '0.35rem' }}>
                      <div className="row-between small">
                        <strong>{titleCase(complaint.category.replaceAll('_', ' '))}</strong>
                        <StatusBadge status={complaint.status} />
                      </div>
                      <div className="small">{complaint.description}</div>
                      {complaint.evidence_urls.map((url) => (
                        <a className="link small" href={url} target="_blank" rel="noreferrer" key={url}>View private evidence</a>
                      ))}
                      {complaint.resolution_note ? <div className="small muted">Response: {complaint.resolution_note}</div> : null}
                      <textarea
                        rows={2}
                        maxLength={2000}
                        aria-label="Complaint response"
                        placeholder="Response for the customer"
                        value={complaintNotes[complaint.id] ?? complaint.resolution_note}
                        onChange={(event) => setComplaintNotes({ ...complaintNotes, [complaint.id]: event.target.value })}
                      />
                      <select
                        aria-label="Complaint status"
                        value={complaint.status}
                        onChange={(event) => void updateComplaint(complaint, event.target.value)}
                        disabled={busy || complaint.status === 'resolved' || complaint.status === 'rejected'}
                      >
                        <option value="open">Open</option>
                        <option value="under_review">Under review</option>
                        <option value="resolved">Resolved</option>
                        <option value="rejected">Rejected</option>
                      </select>
                    </div>
                  ))}
                </div>
              ) : null}

              <div className="card" style={{ boxShadow: 'none', background: '#f8fafc' }}>
                <div className="row-between">
                  <strong className="small">Package ready photos</strong>
                  <span className="small muted">{selected.package_photos?.length ?? 0}/8</span>
                </div>
                <p className="small muted">Customers see these photos on the tracking page, so they know what was packed.</p>
                {(selected.package_photos?.length ?? 0) > 0 ? (
                  <div className="row" style={{ gap: '0.4rem', flexWrap: 'wrap' }}>
                    {selected.package_photos.map((photo, index) => (
                      <div key={photo} style={{ position: 'relative' }}>
                        <img src={photo} alt={`Package ready ${index + 1}`} style={{ width: 74, height: 74, objectFit: 'cover', borderRadius: 8, border: '1px solid #e2e8f0' }} />
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          disabled={photoBusy}
                          onClick={() => void removePhoto(index)}
                          style={{ position: 'absolute', top: -8, right: -8, padding: '0 6px', minWidth: 0 }}
                          title="Remove photo"
                        >
                          ×
                        </button>
                      </div>
                    ))}
                  </div>
                ) : null}
                <label className="btn btn-ghost btn-sm" style={{ display: 'inline-block', marginTop: 6 }}>
                  {photoBusy ? 'Uploading…' : 'Add package photo'}
                  <input
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    disabled={photoBusy}
                    style={{ display: 'none' }}
                    onChange={(event) => {
                      void uploadPhoto(event.target.files?.[0])
                      event.target.value = ''
                    }}
                  />
                </label>
              </div>

              <div className="row" style={{ gap: '0.6rem', flexWrap: 'wrap' }}>
                <a className="link small" href={`/api/v1/seller/orders/${selected.id}/invoice`} target="_blank" rel="noreferrer">Invoice →</a>
                <a className="link small" href={`/site/${selected.website_slug}/order/${selected.public_token}`} target="_blank" rel="noreferrer">Customer tracking →</a>
              </div>

              <div>
                <div className="small muted">Timeline</div>
                <div className="timeline">
                  {selected.events.map((event) => (
                    <div className="timeline-item" key={event.id}>
                      <div className="small">{titleCase(event.event_type)}</div>
                      <div className="small muted">{event.note} · {formatDate(event.created_at)}</div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
        </aside>
      </div>
    </div>
  )
}
