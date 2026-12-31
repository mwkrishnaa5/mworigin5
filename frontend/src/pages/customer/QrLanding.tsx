import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { api } from '../../lib/api'

type Product = { id: string; name: string; description: string; price_paise: number; unit: string; stock_status: string; variant: { id: string; name: string; sku: string; price_paise: number } | null; variants: { id: string; name: string; sku: string; price_paise: number; stock_status: string }[] }
type CheckoutWebsite = { slug: string; mode: string; accept_orders: boolean; checkout_enabled: boolean }
type RackResponse = { rack: { name: string; description: string }; website: CheckoutWebsite | null; products: Product[] }

export default function QrLanding() {
  const { token = '' } = useParams()
  const [kind, setKind] = useState<'rack' | 'product'>('rack')
  const [rack, setRack] = useState<RackResponse['rack'] | null>(null)
  const [products, setProducts] = useState<Product[]>([])
  const [website, setWebsite] = useState<CheckoutWebsite | null>(null)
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
          const result = await api.get<{ product: Product; website: CheckoutWebsite | null }>('/public/qr/products/' + encodeURIComponent(token))
          if (!cancelled) { setProducts([result.product]); setWebsite(result.website) }
        } else {
          const result = await api.get<RackResponse>('/public/qr/racks/' + encodeURIComponent(token))
          if (!cancelled) { setRack(result.rack); setProducts(result.products); setWebsite(result.website) }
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
      <div className="grid-two">{products.map(product => <article className="panel" key={product.variant?.id ?? product.id}><h2>{product.name}</h2><p>{product.description}</p><strong>₹{(product.price_paise / 100).toFixed(2)}</strong>{product.variant ? <p className="small">Variant: {product.variant.name}</p> : product.variants.length ? <div className="small"><strong>Available variants</strong><ul>{product.variants.map(variant => <li key={variant.id}>{variant.name} — ₹{(variant.price_paise / 100).toFixed(2)} — {variant.stock_status.replaceAll('_', ' ')}</li>)}</ul></div> : null}<p className="small muted">{product.stock_status.replaceAll('_', ' ')}</p>{website?.checkout_enabled && product.variants.length === 0 && !product.variant ? <a className="btn btn-primary mt-1" href={`/site/${website.slug}/checkout?product=${encodeURIComponent(product.id)}&quantity=1`}>Buy now · Continue to checkout</a> : website?.mode === 'minuteway' && website.accept_orders && product.variants.length ? <p className="small muted">Checkout for size/variant selection is being prepared. Ask the seller to confirm the exact variant and price.</p> : website?.mode === 'external' ? <p className="small muted">This seller completes purchases on their external website.</p> : <p className="small muted">Seller checkout is not currently enabled for this product.</p>}</article>)}</div>
      : <p>No products are currently available in this rack.</p>}
  </main>
}
