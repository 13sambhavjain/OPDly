import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Another pair of servers (say, a second checkout) can run beside the usual
// one: OPDLY_WEB_PORT=5174 OPDLY_BACKEND=http://localhost:8001 npm run dev
const backend = process.env.OPDLY_BACKEND ?? 'http://localhost:8000'
const port = Number(process.env.OPDLY_WEB_PORT ?? 5173)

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
    proxy: Object.fromEntries(
      ['/api', '/admin', '/static'].map((prefix) => [prefix, { target: backend, changeOrigin: false }]),
    ),
  },
})
