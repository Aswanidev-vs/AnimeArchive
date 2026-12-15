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
  return clean(config.public.apiBase as string)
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
    const parts: string[] = []
    for (const value of Object.values(data as Record<string, unknown>)) {
      if (Array.isArray(value)) parts.push(value.join(' '))
      else if (typeof value === 'string') parts.push(value)
    }
    if (parts.length) return parts.join(' ')
  }
  return (error as Error | null)?.message || fallback
}

export async function request<T>(path: string, options: Record<string, unknown> = {}): Promise<T> {
  try {
    return await $fetch<T>(path, {
      baseURL: apiBase(),
      ...options,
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
