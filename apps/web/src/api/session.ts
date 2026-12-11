import { ApiError, apiFetch } from './http'

export type Session = {
  user: { id: string }
  csrfToken: string
}

export function parseCsrfToken(body: unknown): string {
  if (!body || typeof body !== 'object' || !('csrf_token' in body)
    || typeof body.csrf_token !== 'string' || !body.csrf_token) {
    throw new TypeError('Invalid CSRF response')
  }
  return body.csrf_token
}

export async function readSession(signal?: AbortSignal): Promise<Session | null> {
  try {
    const response = await apiFetch('/auth/session', { signal })
    const body = await response.json()
    if (typeof body?.user?.id !== 'string') {
      throw new TypeError('Invalid session response')
    }
    return { user: { id: body.user.id }, csrfToken: parseCsrfToken(body) }
  } catch (error) {
    if (error instanceof ApiError && error.isUnauthorized) return null
    throw error
  }
}

export async function endSession(csrfToken: string): Promise<void> {
  try {
    await apiFetch('/auth/logout', { method: 'POST' }, csrfToken)
  } catch (error) {
    if (!(error instanceof ApiError && error.isUnauthorized)) throw error
  }
}
