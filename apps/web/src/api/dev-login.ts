import { apiFetch } from './http'
import { parseCsrfToken } from './session'

export async function devLogin(handle: string): Promise<void> {
  const challenge = await apiFetch('/auth/csrf')
  const csrfToken = parseCsrfToken(await challenge.json())
  await apiFetch('/auth/dev-login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ handle }),
  }, csrfToken)
}
