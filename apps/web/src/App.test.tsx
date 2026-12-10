import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'

afterEach(cleanup)

describe('App', () => {
  it('shows the server as available when the readiness probe succeeds', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('{"status":"ok"}'))

    render(<App />)

    expect(await screen.findByText('Servidor disponible.')).toBeDefined()
  })

  it('shows the server as unavailable when the readiness probe fails', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(null, { status: 503 }))

    render(<App />)

    expect(await screen.findByText('El servidor no está disponible.')).toBeDefined()
  })

  it('shows the server as unavailable when the network fails', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('Failed to fetch'))

    render(<App />)

    expect(await screen.findByText('El servidor no está disponible.')).toBeDefined()
  })
})
