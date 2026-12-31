import { describe, expect, it } from 'vitest'
import { safeInternalPath } from './navigation'

describe('safeInternalPath', () => {
  it('preserves local paths with query strings and fragments', () => {
    expect(safeInternalPath('/site/shop/checkout?product=p1#details', '/')).toBe(
      '/site/shop/checkout?product=p1#details',
    )
  })

  it.each([
    'https://outside.example',
    '//outside.example/path',
    '/\\outside.example',
    '/\toutside.example',
    '',
    null,
  ])('uses the fallback for unsafe path %s', (candidate) => {
    expect(safeInternalPath(candidate, '/safe')).toBe('/safe')
  })
})
