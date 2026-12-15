import { isApiUnreachable } from '~/services/api/http'

/**
 * Pages load data with bare `await` in onMounted. When the backend is down
 * every one of those rejects unhandled, spamming the console (and, via
 * Vite's console relay, the dev terminal) with raw FetchErrors.
 *
 * Absorb those failures here (Vue error handler + rejection listener) and
 * announce the outage once; the layout turns the event into a single
 * banner. Real errors still surface normally.
 */
export default defineNuxtPlugin((nuxtApp) => {
  if (!import.meta.client) return

  let announced = false
  const announce = (message: string) => {
    if (announced) return
    announced = true
    window.dispatchEvent(new CustomEvent<string>('aa:api-unreachable', { detail: message }))
  }

  // Vue logs hook errors itself and (in prod) swallows them without an
  // unhandledrejection ever firing, so absorb ApiUnreachableError here.
  nuxtApp.vueApp.config.errorHandler = (error) => {
    if (isApiUnreachable(error)) {
      announce(error.message)
      return
    }
    console.error(error)
  }

  // Belt and braces for any rejection that escapes Vue's handler: keep the
  // browser console clean. (Nuxt's dev overlay may still echo one short
  // line per failing caller to the dev terminal — that is the dev tooling
  // reporting, in the error's own plain words, and prod never sees it.)
  window.addEventListener('unhandledrejection', (event) => {
    if (!isApiUnreachable(event.reason)) return
    event.preventDefault()
    announce(event.reason.message)
  })
})
