import { defineConfig, loadEnv } from 'vite'
import type { ProxyOptions } from 'vite'
import react from '@vitejs/plugin-react'
import license from 'rollup-plugin-license'

// Seitenaufrufe im Browser (Accept: text/html) gehen an die App, nicht an die API.
// So kollidieren Seitenpfade wie /finanzierung nicht mit gleichnamigen API-Pfaden.
const nurApi = (ziel: string): ProxyOptions => ({
  target: ziel,
  bypass: (req) => (req.headers.accept?.includes('text/html') ? '/index.html' : undefined),
})

// https://vite.dev/config/
export default defineConfig(({ isPreview, mode }) => {
  const env = isPreview ? loadEnv(mode, '.', 'VERMETRIS_E2E_') : {}
  const api = `http://localhost:${env.VERMETRIS_E2E_BACKEND_PORT ?? '8000'}`

  return {
    plugins: [
      react(),
      // Lizenzhinweise der Frontend-Abhängigkeiten beim Build erzeugen und
      // unter /lizenzen ausliefern (dist/lizenzen/THIRD_PARTY_NOTICES.md).
      license({
        thirdParty: {
          includePrivate: false,
          output: 'dist/lizenzen/THIRD_PARTY_NOTICES.md',
        },
      }),
    ],
    // Keine data:-URLs im Build: Die Content-Security-Policy erlaubt Schriften und Bilder nur von 'self'.
    build: { assetsInlineLimit: 0 },
    server: {
      proxy: {
        // Neue Oberfläche: alle API-Aufrufe unter /api
        '/api': { target: api, rewrite: (pfad) => pfad.replace(/^\/api/, '') },
        // Bisherige Seiten rufen die API noch direkt auf; entfällt, wenn sie ersetzt sind.
        '/miete': nurApi(api),
        '/immobilien': nurApi(api),
        '/einheiten': nurApi(api),
        '/eigentum': nurApi(api),
        '/reports': nurApi(api),
        '/finanzierung': nurApi(api),
      },
    },
  }
})
