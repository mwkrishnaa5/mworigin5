import { useEffect } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import { api } from '../../lib/api'
import { WebsiteView } from '../../components/WebsiteView'
import { ErrorNote, PageLoader } from '../../components/ui'
import type { PublicWebsite } from '../../lib/types'
import { useApi } from '../../lib/useApi'

export default function PublicSite() {
  const { slug } = useParams()
  const [searchParams] = useSearchParams()
  const { data, loading, error } = useApi<PublicWebsite>(slug ? `/public/sites/${slug}` : null)

  useEffect(() => {
    if (!data || !slug) return
    const source = searchParams.get('source') || ''
    const rack = (searchParams.get('rack') || '').trim().toUpperCase()
    const productId = searchParams.get('product') || ''
    const event = source === 'rack_qr' && rack
      ? 'rack_scan'
      : source === 'product_qr' && productId
        ? 'product_scan'
        : 'view'
    let visitorId = ''
    try {
      const key = 'mw_site_visitor_id'
      visitorId = localStorage.getItem(key) || ''
      if (!visitorId) {
        visitorId = typeof crypto !== 'undefined' && 'randomUUID' in crypto
          ? crypto.randomUUID()
          : `mw-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`
        localStorage.setItem(key, visitorId)
      }
    } catch {
      visitorId = `mw-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`
    }
    void api.post(`/public/sites/${slug}/visits`, {
      visitor_id: visitorId,
      event,
      path: event === 'rack_scan' ? `rack:${rack}` : window.location.pathname + window.location.search,
      product_id: event === 'product_scan' ? productId : null,
      referrer: document.referrer,
    }).catch(() => undefined)
  }, [data, slug, searchParams])

  useEffect(() => {
    if (!data) return
    document.title = data.website.seo?.title || `${data.website.name} · Mworigin`
    const description = data.website.seo?.description || data.website.description
    if (description) {
      let meta = document.querySelector('meta[name="description"]')
      if (!meta) {
        meta = document.createElement('meta')
        meta.setAttribute('name', 'description')
        document.head.appendChild(meta)
      }
      meta.setAttribute('content', description)
    }
  }, [data])

  if (loading) return <div className="container section"><PageLoader /></div>
  if (error || !data) return <div className="container section"><ErrorNote message={error ?? 'Website not found'} /></div>
  return <WebsiteView data={data} />
}
