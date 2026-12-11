import { describe, expect, it, vi } from 'vitest'
import { ApiError, CSRF_HEADER, apiFetch } from './http'

describe('apiFetch', () => {
  it('adds the CSRF header to a mutation and uses the same-origin session', async () => {
    const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(null, { status: 204 }))

    await apiFetch('/auth/logout', { method: 'POST', credentials: 'include' }, 'csrf-value')

    expect(fetch).toHaveBeenCalledWith('/auth/logout', expect.objectContaining({
      cache: 'no-store',
      credentials: 'same-origin',
      redirect: 'error',
    }))
    expect(new Headers(fetch.mock.calls[0][1]?.headers).get(CSRF_HEADER)).toBe('csrf-value')
  })

  it('omits caller-supplied and session CSRF headers on reads', async () => {
    const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(null, { status: 204 }))

    await apiFetch('/auth/session', { headers: { [CSRF_HEADER]: 'caller-value' } }, 'csrf-value')
    await apiFetch('/auth/csrf')

    for (const [, request] of fetch.mock.calls) {
      expect(new Headers(request?.headers).has(CSRF_HEADER)).toBe(false)
    }
  })

  it('rejects other origins before forwarding credentials or CSRF', async () => {
    const fetch = vi.spyOn(globalThis, 'fetch')

    await expect(apiFetch('//example.org/auth/logout', { method: 'POST' }, 'csrf-value'))
      .rejects.toThrow(TypeError)

    expect(fetch).not.toHaveBeenCalled()
  })

  it('maps the API error envelope into a typed exception', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(Response.json({
      code: 'validation_error',
      message: 'Invalid handle',
      fields: { 'body.handle': 'string_pattern_mismatch' },
      request_id: 'request-42',
    }, { status: 422 }))

    const result = apiFetch('/auth/dev-login', { method: 'POST' })
    await expect(result).rejects.toBeInstanceOf(ApiError)
    await expect(result).rejects.toMatchObject({
      status: 422,
      code: 'validation_error',
      message: 'Invalid handle',
      fields: { 'body.handle': 'string_pattern_mismatch' },
      requestId: 'request-42',
      isUnauthorized: false,
    })
  })

  it('recognizes HTTP 401 even when there is no parseable envelope', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('Unauthorized', { status: 401 }))

    await expect(apiFetch('/auth/session')).rejects.toMatchObject({
      status: 401,
      code: 'http_error',
      isUnauthorized: true,
    })
  })
})
