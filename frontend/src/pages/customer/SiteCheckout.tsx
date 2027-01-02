import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ErrorNote, PageLoader } from '../../components/ui'
import { api, queryString } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { formatINR } from '../../lib/format'
import { clearAdClick, currentAdClickId } from '../../lib/ads'
import { useSiteCart } from '../../lib/siteCart'
import { getVisitorId, trackSiteVisit } from '../../lib/siteVisits'
import type { PublicCheckout, PublicOrder, PublicWebsite } from '../../lib/types'
import { useApi } from '../../lib/useApi'

interface CheckoutLine {
  product_id: string
  name: string
  sku: string
  quantity: number
  unit_price_paise: number
}

export default function SiteCheckout() {
  const { slug = '' } = useParams()
  const [params] = useSearchParams()
  const handoff = params.get('handoff') || ''
  const directProductId = params.get('product') || ''
  const parsedQuantity = Number(params.get('quantity'))
  const requestedQuantity = Number.isSafeInteger(parsedQuantity) && parsedQuantity > 0 ? parsedQuantity : 1
  const navigate = useNavigate()
  const location = useLocation()
  const { user, logout, loading: authLoading } = useAuth()
  const cart = useSiteCart(slug)
  const { data: website, loading: siteLoading, error: siteError } = useApi<PublicWebsite>(slug ? `/public/sites/${slug}` : null)
  const checkoutQuery = queryString({
    handoff: handoff || null,
    product_id: !handoff ? directProductId || null : null,
    quantity: !handoff && directProductId ? requestedQuantity : null,
  })
  const checkoutPath = slug && (handoff || directProductId)
    ? `/public/sites/${slug}/checkout${checkoutQuery}`
    : null
  const { data: checkoutData, loading: checkoutLoading, error: checkoutError } = useApi<PublicCheckout>(checkoutPath)
  const [form, setForm] = useState({
    customer_name: '',
    customer_email: '',
    customer_phone: '',
    shipping_address: '',
    shipping_city: '',
    shipping_state: '',
    shipping_pincode: '',
    payment_method: 'cod' as 'cod' | 'upi' | 'manual',
    notes: '',
  })
  const [directQuantity, setDirectQuantity] = useState(requestedQuantity)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (slug) trackSiteVisit(slug, 'checkout_start')
  }, [slug])

  useEffect(() => {
    if (!user) return
    setForm((current) => ({
      ...current,
      customer_name: current.customer_name || user.name,
      customer_email: current.customer_email || user.email,
      customer_phone: current.customer_phone || user.phone,
    }))
  }, [user])

  useEffect(() => {
    setDirectQuantity(requestedQuantity)
  }, [directProductId, requestedQuantity])

  const availablePaymentMethods = [
    ...(website?.website.accept_cod ? ['cod' as const] : []),
    ...(website?.website.upi_id ? ['upi' as const] : []),
    ...(website?.website.manual_payment_instructions ? ['manual' as const] : []),
  ]

  useEffect(() => {
    if (!availablePaymentMethods.length || availablePaymentMethods.includes(form.payment_method)) return
    setForm((current) => ({ ...current, payment_method: availablePaymentMethods[0] }))
  }, [availablePaymentMethods.join(','), form.payment_method])

  const lines = useMemo<CheckoutLine[]>(() => {
    if (checkoutData) {
      return checkoutData.items.map((item) => ({
        product_id: item.product_id,
        name: item.name,
        sku: item.sku,
        quantity: directProductId ? Math.max(item.moq, directQuantity) : item.quantity,
        unit_price_paise: item.unit_price_paise,
      }))
    }
    if (!website) return []
    const products = new Map(website.products.map((product) => [product.id, product]))
    return cart.lines.flatMap((line) => {
      const product = products.get(line.product_id)
      if (!product) return []
      return [{
        product_id: product.id,
        name: product.name,
        sku: product.sku,
        quantity: line.quantity,
        unit_price_paise: product.price_paise,
      }]
    })
  }, [cart.lines, checkoutData, directProductId, directQuantity, website])

  const total = lines.reduce((sum, line) => sum + line.unit_price_paise * line.quantity, 0)
  const subtotal = checkoutData?.quotation_subtotal_paise ?? total
  const quotationTax = checkoutData?.quotation_tax_paise ?? 0
  const quotationShipping = checkoutData?.quotation_shipping_paise ?? 0
  const quotedTotal = checkoutData?.quotation_total_paise ?? (total + quotationTax + quotationShipping)
  const checkoutExtensions = (website?.extensions ?? []).filter((item) => item.slot === 'checkout')
  const codFeeExt = checkoutExtensions.find((item) => item.kind === 'cod_fee')
  const codFeePaise = form.payment_method === 'cod' ? Number(codFeeExt?.config?.fee_paise || 0) : 0
  const appFeePaise = codFeePaise
  const estimatedTotal = quotedTotal + appFeePaise
  const loading = siteLoading || checkoutLoading
  const loadError = siteError || checkoutError

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (!lines.length) {
      setError('Your cart is empty')
      return
    }
    setBusy(true)
    setError('')
    try {
      const result = await api.post<PublicOrder>(`/public/sites/${slug}/orders`, {
        ...form,
        items: lines.map((line) => ({
          product_id: line.product_id,
          quantity: line.quantity,
          expected_unit_price_paise: line.unit_price_paise,
        })),
        handoff_token: handoff || null,
        visitor_id: getVisitorId(),
        ad_click_id: currentAdClickId(),
      })
      clearAdClick()
      cart.clear()
      window.localStorage.setItem(`mw_order_${slug}`, result.order.public_token)
      navigate(`/site/${slug}/order/${result.order.public_token}`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not place order')
    } finally {
      setBusy(false)
    }
  }

  if (loading || authLoading) return <div className="container section"><PageLoader /></div>
  if (loadError || !website) return <div className="container section"><ErrorNote message={loadError ?? 'Website not found'} /></div>

  if (user && (user.role !== 'customer' || user.account_type !== 'customer')) {
    return (
      <div className="container section">
        <div className="breadcrumbs"><Link to={`/site/${slug}`}>{website.website.name}</Link> / Checkout</div>
        <div className="card card-lg" style={{ maxWidth: 620, margin: '2rem auto', textAlign: 'center' }}>
          <div className="eyebrow">Customer checkout</div>
          <h1>Use a customer account to buy</h1>
          <p className="muted">
            You are signed in as {user.email} ({user.role}). Seller accounts cannot place buyer orders on this website.
            Sign out and use a customer account to continue.
          </p>
          <div className="row center" style={{ justifyContent: 'center', gap: '0.6rem', flexWrap: 'wrap' }}>
            <button className="btn btn-primary" type="button" onClick={() => void logout()}>Sign out</button>
            {user.role === 'seller' ? <Link className="btn btn-ghost" to={`/site/${slug}/admin`}>Website admin</Link> : null}
            <Link className="btn btn-ghost" to={`/site/${slug}`}>Back to website</Link>
          </div>
        </div>
      </div>
    )
  }

  if (website.website.require_login && !user) {
    const next = `${location.pathname}${location.search}`
    return (
      <div className="container section">
        <div className="breadcrumbs"><Link to={`/site/${slug}`}>{website.website.name}</Link> / Checkout</div>
        <div className="card card-lg" style={{ maxWidth: 620, margin: '2rem auto', textAlign: 'center' }}>
          <div className="eyebrow">Secure checkout</div>
          <h1>Sign in to buy</h1>
          <p className="muted">
            {website.seller.business_name} asks buyers to sign in before placing an order, so the order,
            tracking updates and support history stay in one account.
          </p>
          <div className="row center" style={{ justifyContent: 'center', gap: '0.6rem', flexWrap: 'wrap' }}>
            <Link className="btn btn-primary" to={`/site/${slug}/login?next=${encodeURIComponent(next)}`}>Sign in or create account</Link>
            <Link className="btn btn-ghost" to={`/site/${slug}`}>Back to website</Link>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="container section">
      <div className="breadcrumbs"><Link to={`/site/${slug}`}>{website.website.name}</Link> / Checkout</div>
      <div className="row-between mb-2">
        <div>
          <h1 style={{ marginBottom: 4 }}>Checkout</h1>
          <p className="muted">This order is placed directly with {website.seller.business_name}. Payment and fulfilment are handled by the seller.</p>
        </div>
        <Link className="btn btn-ghost" to={`/site/${slug}`}>Back to website</Link>
      </div>

      {!website.website.accept_orders ? (
        <div className="alert alert-warning mb-2">This seller has not enabled orders on this website yet.</div>
      ) : null}
      {checkoutData?.quotation_id ? (
        <div className="alert alert-info mb-2">Fixed quotation checkout · line prices, GST and freight are locked to quotation {checkoutData.quotation_id} until the link expires.</div>
      ) : handoff ? <div className="alert alert-info mb-2">Items from your Mworigin enquiry are pre-filled below. Catalogue prices apply unless a fixed quotation link was sent.</div> : null}
      {!user ? (
        <div className="alert alert-info mb-2">
          You are checking out as a guest. <Link to={`/site/${slug}/login?next=${encodeURIComponent(`${location.pathname}${location.search}`)}`}>Sign in</Link> to keep this order in your account.
        </div>
      ) : null}
      {directProductId && lines.length ? (
        <div className="alert alert-info mb-2">Product checkout link · quantity is adjustable; minimum order quantity applies.</div>
      ) : null}
      <ErrorNote message={error} />
      {checkoutExtensions.length ? (
        <div className="site-checkout-apps">
          {checkoutExtensions.map((item) => (
            <div key={`${item.app_slug}-${item.kind}`}>
              <strong>{item.title}</strong>
              <span>{item.body}</span>
            </div>
          ))}
        </div>
      ) : null}

      <form className="split checkout-form" onSubmit={submit}>
        <div className="stack">
          <div className="card">
            <h3>Contact and delivery</h3>
            <div className="grid-2">
              <label className="small">Full name<input required value={form.customer_name} onChange={(event) => setForm({ ...form, customer_name: event.target.value })} /></label>
              <label className="small">Email<input required type="email" value={form.customer_email} onChange={(event) => setForm({ ...form, customer_email: event.target.value })} /></label>
              <label className="small">Phone<input required value={form.customer_phone} onChange={(event) => setForm({ ...form, customer_phone: event.target.value })} /></label>
              <label className="small">PIN code<input required value={form.shipping_pincode} onChange={(event) => setForm({ ...form, shipping_pincode: event.target.value })} /></label>
            </div>
            <label className="small">Delivery address<textarea required rows={3} value={form.shipping_address} onChange={(event) => setForm({ ...form, shipping_address: event.target.value })} /></label>
            <div className="grid-2">
              <label className="small">City<input required value={form.shipping_city} onChange={(event) => setForm({ ...form, shipping_city: event.target.value })} /></label>
              <label className="small">State<input value={form.shipping_state} onChange={(event) => setForm({ ...form, shipping_state: event.target.value })} /></label>
            </div>
            <label className="small">Order note<textarea rows={2} value={form.notes} onChange={(event) => setForm({ ...form, notes: event.target.value })} placeholder="Delivery instructions, GST details..." /></label>
          </div>

          <div className="card">
            <h3>Payment</h3>
            {availablePaymentMethods.map((method) => (
              <label className="row small mt-1" style={{ gap: '0.5rem' }} key={method}>
                <input
                  type="radio"
                  checked={form.payment_method === method}
                  onChange={() => setForm({ ...form, payment_method: method })}
                />
                {method === 'cod' ? 'Cash on delivery — pay the seller on delivery' : null}
                {method === 'upi' ? `UPI / PhonePe — pay directly to ${website.website.upi_id}` : null}
                {method === 'manual' ? 'Seller-configured manual payment' : null}
              </label>
            ))}
            {form.payment_method === 'manual' ? (
              <div className="disclaimer mt-2">{website.website.manual_payment_instructions}</div>
            ) : null}
            {form.payment_method === 'upi' ? (
              <div className="disclaimer mt-2">After placing the order, open your UPI app from the secure order page and submit the transaction reference. The seller confirms payment after checking their own account; Mworigin does not collect UPI payments.</div>
            ) : null}
            {!availablePaymentMethods.length ? (
              <div className="alert alert-warning">The seller has not configured a payment option. Contact the seller before placing an order.</div>
            ) : null}
          </div>
        </div>

        <aside className="card sticky">
          <h3>Order summary</h3>
          {!lines.length ? <div className="empty-state"><p>Your cart is empty.</p><Link className="btn btn-primary" to={`/site/${slug}`}>Browse products</Link></div> : null}
          <div className="stack" style={{ gap: '0.5rem' }}>
            {lines.map((line) => (
              <div key={line.product_id} className="row-between small">
                <span>{line.name}<div className="small muted">SKU {line.sku || '—'}</div></span>
                {directProductId === line.product_id ? (
                  <label className="small">Qty
                    <input
                      type="number"
                      min={checkoutData?.items.find((item) => item.product_id === line.product_id)?.moq ?? 1}
                      max={100000}
                      step={1}
                      value={line.quantity}
                      onChange={(event) => {
                        const minimum = checkoutData?.items.find((item) => item.product_id === line.product_id)?.moq ?? 1
                        setDirectQuantity(Math.min(100000, Math.max(minimum, Number(event.target.value) || minimum)))
                      }}
                      style={{ width: 88 }}
                    />
                  </label>
                ) : <span>{line.quantity} × {formatINR(line.unit_price_paise)}</span>}
                {directProductId === line.product_id ? <span>{line.quantity} × {formatINR(line.unit_price_paise)}</span> : null}
              </div>
            ))}
          </div>
          <div className="divider" />
          <div className="row-between"><span>Subtotal</span><span>{formatINR(subtotal)}</span></div>
          {checkoutData?.quotation_id ? <div className="row-between"><span>GST / tax</span><span>{formatINR(quotationTax)}</span></div> : null}
          <div className="row-between"><span>Shipping / freight</span><span>{checkoutData?.quotation_id ? formatINR(quotationShipping) : 'Seller will confirm'}</span></div>
          {appFeePaise ? (
            <div className="row-between"><span>{codFeeExt?.config?.label || 'App fee'}</span><span>{formatINR(appFeePaise)}</span></div>
          ) : null}
          <div className="row-between" style={{ fontSize: '1.1rem', fontWeight: 800 }}><span>Total</span><span>{formatINR(estimatedTotal)}</span></div>
          <p className="small muted">{checkoutData?.quotation_id ? 'Quoted product prices, GST and freight are fixed for this checkout. Any applicable platform/app fee is shown separately.' : 'Final fees are confirmed by the seller when the order is placed.'}</p>
          <button className="btn btn-primary mt-2" disabled={busy || !lines.length || !website.website.accept_orders || !availablePaymentMethods.length} style={{ width: '100%' }}>
            {busy ? 'Placing order…' : 'Place order'}
          </button>
          <p className="small muted mt-1">You will get an order number and tracking link. No Mworigin marketplace checkout is involved.</p>
        </aside>
      </form>
    </div>
  )
}
