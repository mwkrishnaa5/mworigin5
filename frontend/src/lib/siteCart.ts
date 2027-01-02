import { useCallback, useEffect, useState } from 'react'
import { api, queryString } from './api'
import { useAuth } from './auth'

export interface SiteCartLine {
  product_id: string
  quantity: number
}

function key(slug: string) {
  return `mw_site_cart_${slug}`
}

function identityKey(slug: string) {
  return `mw_site_cart_key_${slug}`
}

function read(slug: string): SiteCartLine[] {
  try {
    const raw = localStorage.getItem(key(slug))
    if (!raw) return []
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed)
      ? parsed.filter((line) => typeof line?.product_id === 'string' && Number.isSafeInteger(line.quantity) && line.quantity > 0)
      : []
  } catch {
    return []
  }
}

function getCartKey(slug: string) {
  const storageKey = identityKey(slug)
  let value = localStorage.getItem(storageKey)
  if (!value) {
    value = typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID()
      : `mw-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`
    localStorage.setItem(storageKey, value)
  }
  return value
}

function write(slug: string, lines: SiteCartLine[]) {
  localStorage.setItem(key(slug), JSON.stringify(lines))
  window.dispatchEvent(new CustomEvent('mw-site-cart', { detail: { slug } }))
}

function mergeLines(...sets: SiteCartLine[][]): SiteCartLine[] {
  const quantities = new Map<string, number>()
  for (const lines of sets) {
    for (const line of lines) {
      if (!line.product_id || !Number.isSafeInteger(line.quantity) || line.quantity <= 0) continue
      quantities.set(line.product_id, Math.min(100_000, (quantities.get(line.product_id) ?? 0) + line.quantity))
    }
  }
  return [...quantities.entries()].map(([product_id, quantity]) => ({ product_id, quantity }))
}

export function useSiteCart(slug: string) {
  const { user, loading: authLoading } = useAuth()
  const [lines, setLines] = useState<SiteCartLine[]>(() => read(slug))
  const [hydrated, setHydrated] = useState(false)

  useEffect(() => {
    setLines(read(slug))
    setHydrated(false)
    function onChange(event: Event) {
      const detail = (event as CustomEvent<{ slug?: string }>).detail
      if (!detail?.slug || detail.slug === slug) setLines(read(slug))
    }
    window.addEventListener('mw-site-cart', onChange)
    window.addEventListener('storage', onChange)
    return () => {
      window.removeEventListener('mw-site-cart', onChange)
      window.removeEventListener('storage', onChange)
    }
  }, [slug])

  useEffect(() => {
    if (!slug || authLoading) return
    let active = true
    const cartKey = getCartKey(slug)
    void api.get<{ items: SiteCartLine[] }>(`/public/sites/${slug}/cart${queryString({ cart_key: cartKey })}`)
      .then((remote) => {
        if (!active) return
        const merged = mergeLines(remote.items ?? [], read(slug))
        localStorage.setItem(key(slug), JSON.stringify(merged))
        setLines(merged)
      })
      .catch(() => {
        // The browser cart remains usable if the storefront is offline or server cart sync is unavailable.
      })
      .finally(() => {
        if (active) setHydrated(true)
      })
    return () => { active = false }
  }, [slug, user?.id, authLoading])

  useEffect(() => {
    if (!slug || !hydrated || authLoading) return
    const cartKey = getCartKey(slug)
    const snapshot = lines.map((line) => ({ product_id: line.product_id, quantity: line.quantity }))
    try { localStorage.setItem(key(slug), JSON.stringify(snapshot)) } catch { /* API sync still proceeds. */ }
    const timer = window.setTimeout(() => {
      void api.put(`/public/sites/${slug}/cart`, { cart_key: cartKey, items: snapshot }).catch(() => {
        // Local storage remains the offline fallback; the next change/reload retries the sync.
      })
    }, 250)
    return () => window.clearTimeout(timer)
  }, [slug, lines, hydrated, authLoading])

  const add = useCallback((productId: string, quantity = 1) => {
    const current = read(slug)
    const existing = current.find((line) => line.product_id === productId)
    if (existing) existing.quantity = Math.min(100_000, existing.quantity + quantity)
    else current.push({ product_id: productId, quantity })
    write(slug, current)
    setLines(current)
  }, [slug])

  const update = useCallback((productId: string, quantity: number) => {
    const current = read(slug)
      .map((line) => (line.product_id === productId ? { ...line, quantity } : line))
      .filter((line) => line.quantity > 0)
    write(slug, current)
    setLines(current)
  }, [slug])

  const remove = useCallback((productId: string) => {
    const current = read(slug).filter((line) => line.product_id !== productId)
    write(slug, current)
    setLines(current)
  }, [slug])

  const clear = useCallback(() => {
    write(slug, [])
    setLines([])
  }, [slug])

  return { lines, count: lines.reduce((sum, line) => sum + line.quantity, 0), add, update, remove, clear, synced: hydrated }
}
