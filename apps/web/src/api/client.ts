import createClient from 'openapi-fetch'
import { ApiError, apiFetch, CSRF_HEADER } from './http'
import type { paths } from './schema.generated'
import type { Session } from './session'

export type Schema = import('./schema.generated').components['schemas']

export function createSetupClient(getSession: () => Session | null, expireSession: (session: Session) => void) {
  const client = createClient<paths>({
    baseUrl: window.location.origin,
    fetch: async (request) => {
      const session = getSession()
      if (!session) throw new ApiError(401, { code: 'session_expired', message: '', fields: {}, request_id: null })
      const url = new URL(request.url)
      if (url.origin !== window.location.origin) throw new TypeError('API requests must use the same origin')

      try {
        const body = request.body ? await request.text() : undefined
        if (session !== getSession()) throw new DOMException('Session changed', 'AbortError')
        const response = await apiFetch(`/${url.pathname.slice(1)}${url.search}`, {
          method: request.method,
          headers: request.headers,
          signal: request.signal,
          body,
        }, session.csrfToken)
        if (session !== getSession()) throw new DOMException('Session changed', 'AbortError')
        return response
      } catch (error) {
        if (error instanceof ApiError && error.isUnauthorized) expireSession(session)
        throw error
      }
    },
  })

  // The adapter injects the actual token from the current session just before fetch.
  const write = () => ({
    params: { header: { [CSRF_HEADER]: getSession()?.csrfToken ?? '' } },
  })
  return { client, write }
}

export type SetupClient = ReturnType<typeof createSetupClient>

export function responseData<T>(result: { data?: T }): T {
  if (result.data === undefined) throw new TypeError('Missing API response')
  return result.data
}
