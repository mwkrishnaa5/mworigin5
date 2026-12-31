import { Link } from 'react-router-dom'
import { EmptyState, PageLoader } from '../../components/ui'
import { useApi } from '../../lib/useApi'

type PublicBrand = {
  id: string
  name: string
  slug: string
  category: string
  secondary_categories: string[]
  city: string
  state: string
  description: string
  logo_path: string
}

export default function BrandDiscovery() {
  const brands = useApi<PublicBrand[]>('/public/brands')

  return (
    <div className="container section">
      <div className="breadcrumbs"><Link to="/">MWOrigin</Link> / Brand discovery</div>
      <div className="page-head">
        <div><div className="eyebrow">Creator discovery</div><h1>Discover verified Brands</h1><p>Explore approved Brand pages, stores and active campaigns.</p></div>
      </div>
      {brands.loading ? <PageLoader /> : brands.error ? <EmptyState title="Could not load Brands" description={brands.error} /> : (
        brands.data?.length ? (
          <div className="grid-3">
            {brands.data.map((brand) => (
              <article className="card card-hover" key={brand.id}>
                <div className="row">
                  <div className="avatar">{brand.name.slice(0, 1).toUpperCase()}</div>
                  <div><h3>{brand.name}</h3><p className="small muted mb-0">{brand.category || 'Verified brand'} · {[brand.city, brand.state].filter(Boolean).join(', ')}</p></div>
                </div>
                {brand.description ? <p className="mt-2">{brand.description}</p> : null}
                <Link className="btn btn-ghost mt-1" to={`/brands/${encodeURIComponent(brand.slug)}`}>Open Brand Page</Link>
              </article>
            ))}
          </div>
        ) : <EmptyState title="No verified Brand Pages yet" />
      )}
    </div>
  )
}
