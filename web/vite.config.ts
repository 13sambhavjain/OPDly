import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Another pair of servers (say, a second checkout) can run beside the usual
// one: OPDLY_WEB_PORT=5174 OPDLY_BACKEND=http://localhost:8001 npm run dev
const backend = process.env.OPDLY_BACKEND ?? 'http://localhost:8000'
const port = Number(process.env.OPDLY_WEB_PORT ?? 5173)
// moto, which stands in for S3 in development (scripts/services.sh).
const s3 = process.env.OPDLY_S3 ?? 'http://localhost:4566'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { '@': path.resolve(__dirname, './src') },
  },
  server: {
    port,
    strictPort: true,
    // The backend runs separately; the browser only talks to this server, so
    // session and CSRF cookies stay same-origin. changeOrigin must stay false:
    // Django's CSRF check compares the Origin header with the Host header.
    proxy: {
      ...Object.fromEntries(
        ['/api', '/admin', '/static'].map((prefix) => [
          prefix,
          { target: backend, changeOrigin: false },
        ]),
      ),
      // Scans go straight to S3 by a signed link. In development that link points
      // here (S3_BROWSER_URL=/s3), so a phone on the Wi-Fi reaches moto too.
      '/s3': { target: s3, changeOrigin: true, rewrite: (path) => path.replace(/^\/s3/, '') },
    },
  },
})
