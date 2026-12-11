export const CSRF_HEADER = 'X-CSRF-Token'

export type ApiErrorEnvelope = {
  code: string
  message: string
  fields: Record<string, string>
  request_id: string | null
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly fields: Record<string, string>
  readonly requestId: string | null

  constructor(status: number, envelope: ApiErrorEnvelope) {
    super(envelope.message)
    this.name = 'ApiError'
    this.status = status
    this.code = envelope.code
    this.fields = envelope.fields
    this.requestId = envelope.request_id
  }

  get isUnauthorized(): boolean {
    return this.status === 401
  }
}

export async function apiFetch(
  path: `/${string}`,
  init: RequestInit = {},
  csrfToken?: string,
): Promise<Response> {
  const url = new URL(path, window.location.origin)
  if (url.origin !== window.location.origin) {
    throw new TypeError('API requests must use the same origin')
  }

  const headers = new Headers(init.headers)
  headers.set('Accept', 'application/json')
  headers.delete(CSRF_HEADER)
  const method = (init.method ?? 'GET').toUpperCase()
  if (csrfToken && !['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    headers.set(CSRF_HEADER, csrfToken)
  }

  const response = await fetch(url.pathname + url.search, {
    ...init,
    headers,
    credentials: 'same-origin',
    cache: 'no-store',
    redirect: 'error',
  })
  if (response.ok) return response

  const body: unknown = await response.json().catch(() => undefined)
  const envelope: Partial<ApiErrorEnvelope> = body && typeof body === 'object' ? body : {}
  const fields = envelope.fields
  const validFields = fields && typeof fields === 'object' && !Array.isArray(fields)
    && Object.values(fields).every((value) => typeof value === 'string')
  throw new ApiError(response.status, {
    code: typeof envelope.code === 'string' ? envelope.code : 'http_error',
    message: typeof envelope.message === 'string' ? envelope.message : response.statusText,
    fields: validFields ? fields : {},
    request_id: typeof envelope.request_id === 'string' ? envelope.request_id : null,
  })
}
