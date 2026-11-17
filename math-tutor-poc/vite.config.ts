import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { OCR_DETECT_PATH, OCR_SERVICE_PORT } from './src/features/ocr-paused/ocr-contract.ts'

/*
 * Der OCR-Pfad ist pausiert (Auftrag 19). Sein Dev-Proxy geht nur mit gesetztem
 * Flag an — sonst gibt es im Entwicklungsserver keinen OCR-Endpunkt, an den
 * ueberhaupt etwas gehen koennte.
 *
 * Gelesen wird `process.env` und nicht `import.meta.env`: das hier ist die
 * Konfiguration, sie laeuft in Node, bevor es einen Client-Bau gibt. Derselbe
 * Aufruf `VITE_OCR_ENABLED=1 npm run dev` schaltet beides.
 */
const OCR_ENABLED = process.env.VITE_OCR_ENABLED === '1'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  resolve: {
    // Stolperstein 6.1: Excalidraw buendelt React-Interna. Nur EINE React-Kopie
    // im Graphen zulassen, sonst gibt es "invalid hook call"-Fehler.
    dedupe: ['react', 'react-dom'],
  },
  build: {
    rollupOptions: {
      /*
       * Zwei Einstiege: die Canvas-App und die eigenstaendige Chat-Demo.
       * Ohne diesen Eintrag baut Rollup nur index.html, und chat-demo.html
       * existierte allein im Dev-Server. Die Demo ist damit auch im
       * Production-Build pruefbar.
       */
      input: {
        index: 'index.html',
        'chat-demo': 'chat-demo.html',
      },
    },
  },
  server: {
    /*
     * Der Fake-OCR-Dienst laeuft als EIGENER Prozess (dev-server/ocr-fake-service.ts).
     * Der Proxy macht daraus fuer den Client eine gleichnamige Herkunft — kein CORS,
     * keine absolute URL im Code, und der Wechsel auf einen echten Dienst ist eine
     * Zeile hier statt einer Aenderung im Client.
     *
     * Der eigene Prozess ist Absicht und nicht Bequemlichkeit: nur so ist die
     * Datenschutzgrenze aus dem Auftrag (§3.4) wirklich eine Prozessgrenze, die man
     * beobachten kann — im Log des Dienstes steht genau, was sie ueberquert hat.
     */
    proxy: OCR_ENABLED
      ? {
          [OCR_DETECT_PATH]: {
            target: `http://127.0.0.1:${OCR_SERVICE_PORT}`,
            changeOrigin: false,
          },
        }
      : undefined,
  },
})
