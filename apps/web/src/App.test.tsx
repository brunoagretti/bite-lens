import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { CSRF_HEADER } from './api/http'
import { copy } from './strings'

const session = { user: { id: 'demo-account' }, csrf_token: 'demo-csrf' }
const challenge = { csrf_token: 'login-csrf' }
const profile = { timezone: 'America/Argentina/Buenos_Aires', locale: 'es-AR', units: 'metric' }

function renderAt(path: string) {
  render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
}

async function openSignIn() {
  renderAt('/plan/equivalencias')
  return screen.findByRole('textbox', { name: copy.session.handle })
}

function submitHandle(input: HTMLElement, handle: string) {
  fireEvent.change(input, { target: { value: handle } })
  fireEvent.click(screen.getByRole('button', { name: copy.session.submit }))
}

afterEach(cleanup)

describe('router and session', () => {
  it('checks the session before rendering a protected screen', async () => {
    let respond!: (response: Response) => void
    vi.spyOn(globalThis, 'fetch').mockReturnValue(new Promise((resolve) => { respond = resolve }))

    renderAt('/hoy')
    expect(screen.getByRole('status').textContent).toBe(copy.session.checking)
    expect(screen.queryByRole('navigation')).toBeNull()
    expect(screen.queryByRole('heading', { name: copy.today.title })).toBeNull()

    respond(Response.json(session))
    const heading = await screen.findByRole('heading', { name: copy.today.title })
    expect(document.activeElement).toBe(heading)
    expect(screen.getByRole('link', { name: copy.today.title }).getAttribute('aria-current')).toBe('page')
  })

  it('redirects a signed-out user without rendering private navigation', async () => {
    const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(null, { status: 401 }))

    renderAt('/mas/historial')
    expect(await screen.findByRole('heading', { name: copy.session.signIn })).toBeDefined()
    expect(screen.queryByRole('navigation')).toBeNull()
    expect(screen.queryByRole('heading', { name: copy.history.title })).toBeNull()
    expect(fetch).toHaveBeenCalledWith('/auth/session', expect.objectContaining({ credentials: 'same-origin' }))
  })

  it('retries an unavailable session at the original route', async () => {
    vi.spyOn(globalThis, 'fetch')
      .mockRejectedValueOnce(new TypeError('Connection failed'))
      .mockResolvedValueOnce(Response.json(session))

    renderAt('/plan')
    expect((await screen.findByRole('alert')).textContent).toBe(copy.session.failed)
    fireEvent.click(screen.getByRole('button', { name: copy.retry }))
    expect(await screen.findByRole('heading', { name: copy.plan.title })).toBeDefined()
  })

  it('shows a recovery link for an unknown route', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(Response.json(session))

    renderAt('/no-existe')
    expect(await screen.findByRole('heading', { name: copy.notFound.title })).toBeDefined()
    fireEvent.click(screen.getByRole('link', { name: copy.notFound.return }))
    expect(await screen.findByRole('heading', { name: copy.today.title })).toBeDefined()
  })

  it.each([204, 401])('clears the authenticated UI after logout returns %i', async (status) => {
    const fetch = vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(Response.json(session))
      .mockResolvedValueOnce(Response.json(profile))
      .mockResolvedValueOnce(new Response(null, { status }))

    renderAt('/mas/configuracion')
    fireEvent.click(await screen.findByRole('button', { name: copy.session.signOut }))

    expect(await screen.findByRole('heading', { name: copy.session.signIn })).toBeDefined()
    expect(screen.queryByRole('navigation')).toBeNull()
    const [url, request] = fetch.mock.calls[2]
    expect(url).toBe('/auth/logout')
    expect(request?.method).toBe('POST')
    expect(new Headers(request?.headers).get(CSRF_HEADER)).toBe(session.csrf_token)
  })

  it('keeps the authenticated UI available if logout fails', async () => {
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(Response.json(session))
      .mockResolvedValueOnce(Response.json(profile))
      .mockResolvedValueOnce(new Response(null, { status: 503 }))

    renderAt('/mas/configuracion')
    fireEvent.click(await screen.findByRole('button', { name: copy.session.signOut }))

    expect((await screen.findByRole('alert')).textContent).toBe(copy.session.signOutFailed)
    expect(screen.getByRole('navigation')).toBeDefined()
    expect((screen.getByRole('button', { name: copy.session.signOut }) as HTMLButtonElement).disabled).toBe(false)
  })
})

describe('development sign-in', () => {
  it('opens the original route after verifying the session cookie', async () => {
    const fetch = vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(new Response(null, { status: 401 }))
      .mockResolvedValueOnce(Response.json(challenge))
      .mockResolvedValueOnce(Response.json(session))
      .mockResolvedValueOnce(Response.json(session))

    submitHandle(await openSignIn(), '  demo  ')

    expect(await screen.findByRole('heading', { name: copy.equivalences.title })).toBeDefined()
    expect(fetch).toHaveBeenNthCalledWith(2, '/auth/csrf', expect.anything())
    expect(fetch).toHaveBeenNthCalledWith(3, '/auth/dev-login', expect.objectContaining({
      method: 'POST',
      body: JSON.stringify({ handle: 'demo' }),
    }))
    expect(new Headers(fetch.mock.calls[2][1]?.headers).get(CSRF_HEADER)).toBe(challenge.csrf_token)
    expect(fetch).toHaveBeenNthCalledWith(4, '/auth/session', expect.anything())
  })

  it('keeps the form available when the browser has no session after login', async () => {
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(new Response(null, { status: 401 }))
      .mockResolvedValueOnce(Response.json(challenge))
      .mockResolvedValueOnce(Response.json(session))
      .mockResolvedValueOnce(new Response(null, { status: 401 }))
    const input = await openSignIn()

    submitHandle(input, 'demo')

    expect((await screen.findByRole('alert')).textContent).toBe(copy.session.genericError)
    expect(screen.queryByRole('navigation')).toBeNull()
    expect((input as HTMLInputElement).value).toBe('demo')
  })

  it.each([
    ['', copy.session.handleRequired],
    ['Demo!', copy.session.handleInvalid],
  ])('validates the handle %j before submitting', async (handle, message) => {
    const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(null, { status: 401 }))
    const input = await openSignIn()

    submitHandle(input, handle)

    expect((await screen.findByRole('alert')).textContent).toBe(message)
    expect(fetch).toHaveBeenCalledTimes(1)
    expect(input.getAttribute('aria-invalid')).toBe('true')
  })

  it.each([
    [422, copy.session.handleRejected],
    [403, copy.session.genericError],
    [503, copy.session.genericError],
  ])('preserves the handle and localizes an HTTP %i failure', async (status, message) => {
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(new Response(null, { status: 401 }))
      .mockResolvedValueOnce(Response.json(challenge))
      .mockResolvedValueOnce(Response.json({
        code: 'rejected',
        message: 'Server text',
        fields: {},
        request_id: 'request-1',
      }, { status }))
    const input = await openSignIn()

    submitHandle(input, 'demo')

    expect((await screen.findByRole('alert')).textContent).toBe(message)
    expect((input as HTMLInputElement).value).toBe('demo')
  })
})
