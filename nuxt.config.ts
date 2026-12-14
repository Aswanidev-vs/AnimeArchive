import { defineNuxtConfig } from 'nuxt/config'

export default defineNuxtConfig({
  compatibilityDate: '2025-07-15',
  devtools: { enabled: false },

  ignore: ['**/.mimocode', '**/.mimocode/**', '**/dist', '**/dist/**'],

  experimental: {
    watcher: 'builder',
    buildCache: true,
  },

  modules: ['@nuxtjs/tailwindcss'],

  css: ['~/assets/css/tokens.css', '~/assets/css/tailwind.css', '~/assets/css/base.css'],

  tailwindcss: {
    cssPath: '~/assets/css/tailwind.css',
    configPath: 'tailwind.config.ts',
  },

  app: {
    head: {
      htmlAttrs: { lang: 'en' },
      title: 'AnimeArchive — Anime Screenshot Cut Vault',
      meta: [
        { charset: 'utf-8' },
        { name: 'description', content: 'A private vault for anime screenshots: upload cuts by series and episode, then screen them again.' },
        { name: 'viewport', content: 'width=device-width, initial-scale=1, viewport-fit=cover' },
      ],
      script: [
        {
          // Apply the saved theme before first paint so light mode does not flash dark
          textContent:
            "(function(){try{var t=localStorage.getItem('aa-theme');if(t==='light'||t==='dark')document.documentElement.setAttribute('data-theme',t)}catch(e){}})()",
        },
      ],
      link: [
        { rel: 'preconnect', href: 'https://fonts.googleapis.com' },
        { rel: 'preconnect', href: 'https://fonts.gstatic.com', crossorigin: '' },
        {
          rel: 'stylesheet',
          href: 'https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&family=Plus+Jakarta+Sans:wght@500;600;700;800&display=swap',
        },
        { rel: 'icon', type: 'image/png', href: '/logo.png' },
        { rel: 'shortcut icon', href: '/favicon.ico' },
      ],
    },
    pageTransition: { name: 'page', mode: 'out-in' },
  },

  runtimeConfig: {
    // Server-only: where Nitro reaches the API (a compose service name).
    // Set via NUXT_API_BASE; empty means "fall back to the public base".
    apiBase: '',
    public: {
      // Browser-visible: where client JS reaches the API.
      // Override with NUXT_PUBLIC_API_BASE when the API is not on localhost.
      apiBase: 'http://127.0.0.1:8000/api',
    },
  },

  components: [
    { path: '~/components', pathPrefix: false },
  ],
  typescript: {
    strict: true,
  },
})
