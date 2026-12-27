import { describe, expect, it } from 'vitest'
import { customerOf, tokenFromMessage } from './widgetMessages'

const parent = {}
const self = {}
const allowed = ['https://shop.example', 'http://localhost:8001']
const good = {
  source: parent,
  origin: 'https://shop.example',
  data: { type: 'signoff:token', token: 'a.b.c' },
}
const read = (changes: object, domains = allowed) =>
  tokenFromMessage({ ...good, ...changes }, parent, self, domains)

describe('tokenFromMessage', () => {
  it('takes the token from the parent window on an allowed domain', () => {
    expect(read({})).toEqual({ token: 'a.b.c' })
    expect(read({ origin: 'http://localhost:8001' })).toEqual({ token: 'a.b.c' })
  })

  it('takes a sign-out', () => {
    expect(read({ data: { type: 'signoff:token', token: null } })).toEqual({ token: null })
  })

  it.each([
    'https://evil.example',
    'https://shop.example.evil.example',
    'http://shop.example',
    'https://shop.example:8443',
    'http://localhost:8002',
    'null',
  ])('ignores the origin %s', (origin) => {
    expect(read({ origin })).toBeNull()
  })

  it('ignores every origin when the shop has no domains', () => {
    expect(read({}, [])).toBeNull()
  })

  it('knows a domain with its default port', () => {
    expect(read({}, ['https://shop.example:443'])).toEqual({ token: 'a.b.c' })
  })

  it('skips a domain that is not a URL', () => {
    expect(read({}, ['https://a.example:99999', ...allowed])).toEqual({ token: 'a.b.c' })
    expect(read({}, ['https://a.example:99999'])).toBeNull()
  })

  it('ignores another window, also on an allowed domain', () => {
    expect(read({ source: {} })).toBeNull()
    expect(read({ source: null })).toBeNull()
  })

  it('ignores messages when the page is not in an iframe', () => {
    expect(tokenFromMessage({ ...good, source: self }, self, self, allowed)).toBeNull()
  })

  it.each([null, 'text', {}, { type: 'other', token: 'a' }, { type: 'signoff:token', token: 1 }, { type: 'signoff:token' }])(
    'ignores the data %j',
    (data) => {
      expect(read({ data })).toBeNull()
    },
  )
})

describe('customerOf', () => {
  const token = (claims: object) => `x.${btoa(JSON.stringify(claims)).replace(/=+$/, '')}.y`

  it('reads the customer', () => {
    expect(customerOf(token({ sub: 'ana@example.com' }))).toBe('ana@example.com')
  })

  it.each([null, '', 'nonsense', 'a.b.c', token({ sub: 1 })])('gives null for %j', (value) => {
    expect(customerOf(value)).toBeNull()
  })
})
