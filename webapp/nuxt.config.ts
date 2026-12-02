// https://nuxt.com/docs/api/configuration/nuxt-config
import tailwindcss from '@tailwindcss/vite'

// A Telegram Mini App: a static client-only SPA served by the FastAPI backend
// under /app/ (see backend/webapp_static.py), talking to /api/app/*.
export default defineNuxtConfig({
  compatibilityDate: '2025-07-15',
  devtools: { enabled: false },
  ssr: false,
  app: {
    baseURL: '/app/',
    head: {
      title: 'Finance',
      meta: [
        { name: 'viewport', content: 'width=device-width, initial-scale=1, maximum-scale=1, viewport-fit=cover' },
      ],
      link: [
        { rel: 'preconnect', href: 'https://fonts.googleapis.com' },
        { rel: 'preconnect', href: 'https://fonts.gstatic.com', crossorigin: '' },
        { rel: 'stylesheet', href: 'https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600;700&display=swap' },
      ],
      // Must load before the app: it reads initData and the theme from Telegram.
      script: [{ src: 'https://telegram.org/js/telegram-web-app.js' }],
    },
  },
  css: ['~/assets/css/main.css'],
  vite: { plugins: [tailwindcss()] },
  // `npm run dev` only: send API calls to a local backend.
  nitro: { devProxy: { '/api': { target: 'http://127.0.0.1:8000/api', changeOrigin: true } } },
})
