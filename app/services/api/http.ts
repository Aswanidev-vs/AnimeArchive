/**
 * Thin HTTP layer for the archive API.
 *
 * `$fetch` and `useRuntimeConfig` are Nuxt auto-imports. On the server the
 * request goes to the API's private address (`NUXT_API_BASE`, e.g. a compose
 * service name); in the browser it goes to the address the user can reach
 * (`NUXT_PUBLIC_API_BASE`). One code path, two dialects of the same origin.
 */

function clean(value: string): string {
  return value.replace(/\/+$/, '')
}

export function apiBase(): string {
  const config = useRuntimeConfig()
  if (import.meta.server) {
    const serverBase = (config.apiBase as string | undefined) || ''
    if (serverBase) return clean(serverBase)
  }
  const base = clean(config.public.apiBase as string)
  // localhost and 127.0.0.1 are different sites to the browser: with the
  // frontend on one and the API on the other, SameSite=Lax session cookies
  // are withheld from fetch calls and every authed request looks anonymous.
  // Point loopback API bases at the hostname the page was actually loaded
  // from so the two stay same-site either way.
  if (import.meta.client) {
    try {
      const url = new URL(base)
      if ((url.hostname === '127.0.0.1' || url.hostname === 'localhost')
        && window.location.hostname
        && window.location.hostname !== url.hostname) {
        url.hostname = window.location.hostname
        return clean(url.toString())
      }
    } catch {
      /* not an absolute URL — relative bases need no alignment */
    }
  }
  return base
}

/** The API could not be reached at all (backend down, wrong port, offline). */
export class ApiUnreachableError extends Error {
  readonly base: string

  constructor(base: string) {
    super(`Can't reach the archive API at ${base}. Start the backend (docker compose up) or check NUXT_PUBLIC_API_BASE, then reload.`)
    this.name = 'ApiUnreachableError'
    this.base = base
  }
}

export function isApiUnreachable(error: unknown): error is ApiUnreachableError {
  return error instanceof ApiUnreachableError
}

/**
 * HTTP errors carry a status and a response; a request that never got an
 * answer has neither. That absence is the network-failure signal.
 */
function isNetworkError(error: unknown): boolean {
  const e = error as {
    statusCode?: number
    status?: number
    response?: unknown
    cause?: { code?: string }
  } | null
  if (!e || e.response || e.statusCode || e.status) return false
  const code = e.cause?.code
  if (code && ['ECONNREFUSED', 'ENOTFOUND', 'EAI_AGAIN', 'ECONNRESET', 'ETIMEDOUT'].includes(code)) return true
  const message = (error as Error | null)?.message ?? ''
  return /failed to fetch|networkerror|fetch failed|load failed/i.test(message)
}

export function isNotFound(error: unknown): boolean {
  const status = (error as { statusCode?: number; status?: number } | null)?.statusCode
    ?? (error as { status?: number } | null)?.status
  return status === 404
}

/** Pull a human-readable message out of a DRF error body. */
export function errorMessage(error: unknown, fallback = 'The archive request failed'): string {
  const data = (error as { data?: unknown } | null)?.data
  if (typeof data === 'string' && data.trim()) return data
  if (data && typeof data === 'object') {
    const body = data as Record<string, unknown>
    // Structured errors carry a code next to the prose; the prose is the message.
    for (const key of ['message', 'detail']) {
      const value = body[key]
      if (typeof value === 'string' && value.trim()) return value
    }
    const parts: string[] = []
    for (const value of Object.values(body)) {
      if (Array.isArray(value)) parts.push(value.join(' '))
      else if (typeof value === 'string') parts.push(value)
    }
    if (parts.length) return parts.join(' ')
  }
  return (error as Error | null)?.message || fallback
}

/** Django's CSRF cookie, echoed back as a header on unsafe methods. */
export function csrfToken(): string | null {
  if (!import.meta.client) return null
  const value = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]*)/)?.[1]
  return value ? decodeURIComponent(value) : null
}

export async function request<T>(path: string, options: Record<string, unknown> = {}): Promise<T> {
  const method = String(options.method ?? 'GET').toUpperCase()
  const headers: Record<string, string> = { ...((options.headers as Record<string, string>) || {}) }
  if (method !== 'GET' && method !== 'HEAD') {
    const token = csrfToken()
    if (token) headers['X-CSRFToken'] = token
  }
  try {
    return await $fetch<T>(path, {
      baseURL: apiBase(),
      ...options,
      // Session cookie rides along so Drive/OAuth endpoints know which
      // app user is signed in; harmless for the open archive endpoints.
      credentials: 'include',
      headers,
    }) as T
  } catch (error) {
    if (isNetworkError(error)) throw new ApiUnreachableError(apiBase())
    throw error
  }
}

/** Reads that the `ApiClient` contract types as `T | null`. */
export async function requestOrNull<T>(path: string): Promise<T | null> {
  try {
    return await request<T>(path)
  } catch (error) {
    if (isNotFound(error)) return null
    throw error
  }
}
