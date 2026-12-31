import { beforeEach, describe, expect, it, vi } from 'vitest'
import { clearAdClick, currentAdClickId, currentAdVisitorId, rememberAdClick } from './ads'

const sessionStorageData = new Map<string, string>()
const sessionStorageMock = {
  getItem: (key: string) => sessionStorageData.get(key) ?? null,
  setItem: (key: string, value: string) => sessionStorageData.set(key, value),
  removeItem: (key: string) => sessionStorageData.delete(key),
}

beforeEach(() => {
  sessionStorageData.clear()
  vi.stubGlobal('sessionStorage', sessionStorageMock)
})

describe('ad click attribution', () => {
  it('reuses an ephemeral visitor id for the browser session', () => {
    const first = currentAdVisitorId()
    expect(first).toMatch(/^[0-9a-f-]{36}$/i)
    expect(currentAdVisitorId()).toBe(first)
  })

  it('remembers the latest ad click and clears it after conversion submission', () => {
    rememberAdClick('click-1')
    expect(currentAdClickId()).toBe('click-1')
    rememberAdClick('click-2')
    expect(currentAdClickId()).toBe('click-2')
    clearAdClick()
    expect(currentAdClickId()).toBe('')
  })
})
