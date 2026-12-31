import { Link, useParams } from 'react-router-dom'
import { EmptyState, PageLoader, StatusBadge } from '../../components/ui'
import { useApi } from '../../lib/useApi'
import { formatINR } from '../../lib/format'

type PublicBrand = {
  id: string
  name: string
  slug: string
  seller_id: string | null
  category: string
  secondary_categories: string[]
  description: string
  city: string
  state: string
  country: string
  website_url: string
  logo_path: string
  service_areas: string[]
  products: { id: string; name: string; slug: string; price_paise: number; city: string }[]
  campaigns: { id: string; title: string; brief: string; target_city: string; target_category: string; compensation_type: string; application_deadline: string | null }[]
  approved_reels: { id: string; creator_id: string; campaign_id: string | null; product_id: string | null; media_url: string; caption: string; hashtags: string[] }[]
}

export default function BrandPage() {
  const { slug } = useParams()
  const brand = useApi<PublicBrand>(slug ? `/public/brands/${encodeURIComponent(slug)}` : null, [slug])

  if (brand.loading) return <div className="container section"><PageLoader /></div>
  if (brand.error) return <div className="container section"><EmptyState title="Brand Page unavailable" description={brand.error} /></div>
  if (!brand.data) return <div className="container section"><EmptyState title="Brand not found" /></div>

  const data = brand.data
  return (
    <div className="container section">
      <div className="brand-page-hero">
        <div className="avatar avatar-lg">{data.name.slice(0, 1).toUpperCase()}</div>
        <div className="grow">
          <div className="eyebrow">Verified Brand Page</div>
          <h1>{data.name}</h1>
          <p>{data.category || 'Verified business'} · {[data.city, data.state, data.country].filter(Boolean).join(', ')}</p>
          {data.description ? <p>{data.description}</p> : null}
        </div>
        {data.website_url ? <a className="btn btn-primary" href={data.website_url} target="_blank" rel="noreferrer">Visit website</a> : null}
      </div>
      <div className="grid-2 mt-2">
        <section>
          <div className="row-between"><h2>Products</h2>{data.seller_id ? <Link className="small" to={`/sellers/${data.slug}`}>Open store</Link> : null}</div>
          {data.products.length ? (
            <div className="grid-2">
              {data.products.map((product) => (
                <Link className="card card-hover" key={product.id} to={`/products/${product.id}`}>
                  <h3>{product.name}</h3>
                  <strong>{formatINR(product.price_paise)}</strong>
                  {product.city ? <p className="small muted">{product.city}</p> : null}
                </Link>
              ))}
            </div>
          ) : <EmptyState title="No active public products" />}
        </section>
        <section>
          <h2>Campaigns</h2>
          {data.campaigns.length ? (
            <div className="stack">
              {data.campaigns.map((campaign) => (
                <article className="card" key={campaign.id}>
                  <div className="row-between"><h3>{campaign.title}</h3><StatusBadge status={campaign.compensation_type} /></div>
                  <p>{campaign.brief}</p>
                  <p className="small muted">{campaign.target_city || 'Configured service areas'} · {campaign.target_category || 'Brand category'}</p>
                </article>
              ))}
            </div>
          ) : <EmptyState title="No active campaigns" />}
        </section>
      </div>
    </div>
  )
}
