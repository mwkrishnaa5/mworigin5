import { FormEvent, useEffect, useState } from 'react'
import { api } from '../../lib/api'

type Rack = { id: string; name: string; description: string; status: string; item_count: number; qr_path?: string; qr_svg_data_uri?: string }
type ProductRow = { id: string; name: string; sku: string; status: string }
type RackItem = { id: string; product_id: string; product_name: string; product_variant_id: string | null; variant_name: string; sort_order: number }

export default function SellerQrShop() {
  const [racks, setRacks] = useState<Rack[]>([])
  const [products, setProducts] = useState<ProductRow[]>([])
  const [selectedRack, setSelectedRack] = useState('')
  const [rackItems, setRackItems] = useState<RackItem[]>([])
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [productId, setProductId] = useState('')
  const [rackId, setRackId] = useState('')
  const [qrProductId, setQrProductId] = useState('')
  const [lastQr, setLastQr] = useState('')
  const [lastQrSvg, setLastQrSvg] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function load() {
    try {
      const rows = await api.get<Rack[]>('/seller/qr-shop/racks')
      setRacks(rows)
      const productPage = await api.get<{ items: ProductRow[] }>('/seller/products?page=1&page_size=50')
      setProducts(productPage.items)
      if (!rackId && rows.length) setRackId(rows[0].id)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not load racks.')
    }
  }
  useEffect(() => { void load() }, [])

  async function openRack(id: string) {
    setSelectedRack(id); setError('')
    try {
      const rows = await api.get<RackItem[]>('/seller/qr-shop/racks/' + id + '/items')
      setRackItems(rows)
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not load rack products.') }
  }

  async function removeRackItem(itemId: string) {
    if (!selectedRack) return
    setBusy(true); setError('')
    try {
      await api.del('/seller/qr-shop/racks/' + selectedRack + '/items/' + itemId)
      await openRack(selectedRack); await load()
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not remove product.') }
    finally { setBusy(false) }
  }

  async function createRack(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError('')
    try {
      const row = await api.post<Rack>('/seller/qr-shop/racks', { name, description })
      setLastQr(row.qr_path ?? ''); setLastQrSvg(row.qr_svg_data_uri ?? ''); setName(''); setDescription(''); await load()
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not create rack.') }
    finally { setBusy(false) }
  }
  async function addProduct(event: FormEvent) {
    event.preventDefault(); if (!rackId) return
    setBusy(true); setError('')
    try {
      await api.post('/seller/qr-shop/racks/' + rackId + '/items', { product_id: productId })
      setProductId(''); await load()
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not add product.') }
    finally { setBusy(false) }
  }
  async function rotateRackQr(id: string) {
    setBusy(true); setError('')
    try {
      const result = await api.post<{ qr_path: string; qr_svg_data_uri: string }>('/seller/qr-shop/racks/' + id + '/rotate-qr', {})
      setLastQr(result.qr_path); setLastQrSvg(result.qr_svg_data_uri)
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not rotate rack QR.') }
    finally { setBusy(false) }
  }

  async function generateProductQr(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError('')
    try {
      const result = await api.post<{ qr_path: string; qr_svg_data_uri: string }>('/seller/qr-shop/products/' + qrProductId + '/qr', {})
      setLastQr(result.qr_path); setLastQrSvg(result.qr_svg_data_uri)
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not generate product QR.') }
    finally { setBusy(false) }
  }

  return <div className="page-wrap">
    <div className="page-heading"><div><div className="eyebrow">SELLER COMMERCE</div><h1>Smart QR Shop</h1><p>Turn every rack and product into a digital shop entry point.</p></div></div>
    {error ? <div className="notice notice-error" role="alert">{error}</div> : null}
    <div className="grid-two">
      <section className="panel"><h2>Create a rack</h2><p className="muted">Create a permanent QR identity for a physical rack or display.</p>
        <form onSubmit={createRack} className="form-stack">
          <label>Rack name<input value={name} onChange={e => setName(e.target.value)} required minLength={2} maxLength={100} placeholder="Men's shirts – Rack A" /></label>
          <label>Description<input value={description} onChange={e => setDescription(e.target.value)} maxLength={500} placeholder="Front wall, size M–XL" /></label>
          <button className="btn btn-primary" disabled={busy}>Create rack QR</button>
        </form>
      </section>
      <section className="panel"><h2>Assign an existing product</h2><p className="muted">Attach a canonical catalogue product. No duplicate product is created.</p>
        <form onSubmit={addProduct} className="form-stack">
          <label>Rack<select value={rackId} onChange={e => setRackId(e.target.value)} required><option value="">Select rack</option>{racks.map(r => <option key={r.id} value={r.id}>{r.name}</option>)}</select></label>
          <label>Product<select value={productId} onChange={e => setProductId(e.target.value)} required><option value="">Select existing product</option>{products.map(p => <option key={p.id} value={p.id}>{p.name} · {p.status}</option>)}</select></label>
          <button className="btn btn-primary" disabled={busy || !rackId}>Add to rack</button>
        </form>
      </section>
    </div>
    <section className="panel" style={{ marginTop: 20 }}><h2>Generate product QR</h2><p className="muted">The product QR remains linked to the canonical product when moved between racks.</p>
      <form onSubmit={generateProductQr} className="form-row"><label className="grow">Product<select value={qrProductId} onChange={e => setQrProductId(e.target.value)} required><option value="">Select existing product</option>{products.map(p => <option key={p.id} value={p.id}>{p.name} · {p.status}</option>)}</select></label><button className="btn btn-primary" disabled={busy}>Generate QR link</button></form>
    </section>
    {lastQr ? <section className="panel" style={{ marginTop: 20 }}><h2>Latest QR code</h2><p><a href={lastQr} target="_blank" rel="noreferrer">{window.location.origin + lastQr}</a></p>{lastQrSvg ? <img src={lastQrSvg} alt="Smart QR Shop code" style={{ width: 220, maxWidth: '100%' }} /> : null}<button className="btn btn-secondary" onClick={() => window.print()}>Print this page</button></section> : null}
    <section className="panel" style={{ marginTop: 20 }}><h2>Your racks</h2>
      {racks.length ? <div className="table-wrap"><table><thead><tr><th>Rack</th><th>Products</th><th>Status</th></tr></thead><tbody>{racks.map(r => <tr key={r.id}><td><strong>{r.name}</strong><div className="small muted">{r.description}</div></td><td>{r.item_count}</td><td>{r.status} <button className="btn btn-secondary btn-sm" onClick={() => void openRack(r.id)}>Manage products</button> <button className="btn btn-secondary btn-sm" disabled={busy} onClick={() => void rotateRackQr(r.id)}>Reprint / rotate QR</button></td></tr>)}</tbody></table></div> : <p className="muted">No racks yet. Create your first rack above.</p>}
    </section>
    {selectedRack ? <section className="panel" style={{ marginTop: 20 }}><h2>Rack products</h2>{rackItems.length ? <div className="table-wrap"><table><thead><tr><th>Product</th><th>Variant</th><th>Action</th></tr></thead><tbody>{rackItems.map(item => <tr key={item.id}><td>{item.product_name}</td><td>{item.variant_name || 'All variants'}</td><td><button className="btn btn-secondary btn-sm" disabled={busy} onClick={() => void removeRackItem(item.id)}>Remove</button></td></tr>)}</tbody></table></div> : <p className="muted">No products assigned to this rack.</p>}</section> : null}
  </div>
}
