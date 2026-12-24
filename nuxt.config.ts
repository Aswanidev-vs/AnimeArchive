import { defineNuxtConfig } from 'nuxt/config'

export default defineNuxtConfig({
  compatibilityDate: '2025-07-15',
  devtools: { enabled: false },

  // Every page loads its data client-side (onMounted + the api client), so
  // SSR only paints empty shells while costing a server bundle and a
  // first-hit compile of the whole module graph. SPA mode boots and
  // first-loads like the plain Vue build did.
  ssr: false,

  // Deny cross-origin framing (clickjacking) on every route, including
  // SPA fallbacks. CSP carries only frame-ancestors, so scripts/styles
  // are unrestricted.
  routeRules: {
    '/**': {
      headers: {
        'Content-Security-Policy': "frame-ancestors 'none'",
        'X-Frame-Options': 'DENY',
        'X-Content-Type-Options': 'nosniff',
      },
    },
  },

  ignore: ['**/.mimocode', '**/.mimocode/**', '**/dist', '**/dist/**'],

  experimental: {
    // No custom watcher: the 'builder' watcher crawls the whole tree
    // (backend/, dist/, .output/) on startup, which on Windows costs
    // tens of seconds before the server accepts requests.
    buildCache: true,
  },

  modules: ['@nuxtjs/tailwindcss'],

  css: ['~/assets/css/tokens.css', '~/assets/css/tailwind.css', '~/assets/css/base.css'],

  tailwindcss: {
    cssPath: '~/assets/css/tailwind.css',
    configPath: 'tailwind.config.ts',
    // The /_tailwind viewer route is a dev-only extra we never use;
    // generating it costs seconds of module setup on every boot.
    viewer: false,
  },

  vite: {
    server: {
      watch: {
        // Keep the dev watcher out of the server-side trees; crawling
        // backend/ and dist/ on Windows slows startup and HMR alike.
        ignored: ['**/backend/**', '**/dist/**', '**/.output/**', '**/.nuxt/**'],
      },
    },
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
          // Apply the saved theme before first paint so light/system/custom
          // modes do not flash wrong. Custom paints the raw accent fill +
          // soft tint/ink here; the app refines the text accent on init.
          textContent:
            "(function(){try{var m=localStorage.getItem('aa-theme');var t='dark';if(m==='light'||m==='dark'){t=m}else if(m==='system'){t=window.matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'}else if(m==='custom'){try{var c=JSON.parse(localStorage.getItem('aa-theme-custom')||'{}');if(c.base==='light')t='light';if(typeof c.accent==='string'&&/^#[0-9a-f]{6}$/i.test(c.accent)){var r=parseInt(c.accent.slice(1,3),16),g=parseInt(c.accent.slice(3,5),16),b=parseInt(c.accent.slice(5,7),16);var s=document.documentElement.style;s.setProperty('--accent-fill',c.accent);s.setProperty('--accent-soft','rgba('+r+', '+g+', '+b+', '+(t==='dark'?'0.2':'0.12')+')');s.setProperty('--accent-ink',((0.299*r+0.587*g+0.114*b)/255>0.6?'#10131b':'#ffffff'))}}catch(e){}}}document.documentElement.setAttribute('data-theme',t)}catch(e){}})()",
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
      apiBase: 'http://localhost:8000/api',
      maxUploadSizeMb: 50,
    },
  },

  components: [
    { path: '~/components', pathPrefix: false },
  ],
  typescript: {
    strict: true,
  },
})
