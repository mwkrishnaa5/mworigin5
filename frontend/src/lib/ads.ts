const adClickStorageKey = 'mw:ad-click-id'
const adVisitorStorageKey = 'mw:ad-visitor-id'

export function currentAdVisitorId(): string {
  let visitorId = sessionStorage.getItem(adVisitorStorageKey)
  if (!visitorId) {
    visitorId = crypto.randomUUID()
    sessionStorage.setItem(adVisitorStorageKey, visitorId)
  }
  return visitorId
}

export function rememberAdClick(eventId: string) {
  sessionStorage.setItem(adClickStorageKey, eventId)
}

export function currentAdClickId(): string {
  return sessionStorage.getItem(adClickStorageKey) ?? ''
}

export function clearAdClick() {
  sessionStorage.removeItem(adClickStorageKey)
}
