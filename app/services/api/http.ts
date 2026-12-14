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
  return await $fetch<T>(path, {
    baseURL: apiBase(),
    ...options,
  }) as T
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
