import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { api } from '../../lib/api'

type Product = { id: string; name: string; description: string; price_paise: number; unit: string; stock_status: string; variant: { id: string; name: string; sku: string; price_paise: number } | null; variants: { id: string; name: string; sku: string; price_paise: number; stock_status: string }[] }
type RackResponse = { rack: { name: string; description: string }; products: Product[] }

export default function QrLanding() {
  const { token = '' } = useParams()
  const [kind, setKind] = useState<'rack' | 'product'>('rack')
  const [rack, setRack] = useState<RackResponse['rack'] | null>(null)
  const [products, setProducts] = useState<Product[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    async function load() {
      setLoading(true); setError('')
      try {
        const isProduct = window.location.pathname.startsWith('/qr/products/')
        setKind(isProduct ? 'product' : 'rack')
        if (isProduct) {
          const result = await api.get<{ product: Product }>('/public/qr/products/' + encodeURIComponent(token))
          if (!cancelled) setProducts([result.product])
        } else {
          const result = await api.get<RackResponse>('/public/qr/racks/' + encodeURIComponent(token))
          if (!cancelled) { setRack(result.rack); setProducts(result.products) }
        }
      } catch (reason) { if (!cancelled) setError(reason instanceof Error ? reason.message : 'This QR code is unavailable.') }
      finally { if (!cancelled) setLoading(false) }
    }
    void load()
    return () => { cancelled = true }
  }, [token])

  return <main className="container" style={{ paddingTop: 32, paddingBottom: 48, maxWidth: 980 }}>
    <div className="eyebrow">MWORIGIN SMART QR SHOP</div>
    <h1>{kind === 'product' ? 'Product details' : rack?.name ?? 'Shop rack'}</h1>
    {rack?.description ? <p className="muted">{rack.description}</p> : null}
    {loading ? <p>Loading shop products…</p> : error ? <div className="notice notice-error" role="alert">{error}</div> : products.length ?
      <div className="grid-two">{products.map(product => <article className="panel" key={product.variant?.id ?? product.id}><h2>{product.name}</h2><p>{product.description}</p><strong>₹{(product.price_paise / 100).toFixed(2)}</strong>{product.variant ? <p className="small">Variant: {product.variant.name}</p> : product.variants.length ? <div className="small"><strong>Available variants</strong><ul>{product.variants.map(variant => <li key={variant.id}>{variant.name} — ₹{(variant.price_paise / 100).toFixed(2)} — {variant.stock_status.replaceAll('_', ' ')}</li>)}</ul></div> : null}<p className="small muted">{product.stock_status.replaceAll('_', ' ')}</p><p className="small muted">Continue through the seller's existing checkout.</p></article>)}</div>
      : <p>No products are currently available in this rack.</p>}
  </main>
}
