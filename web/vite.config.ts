import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const backend = 'http://localhost:8000'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { '@': path.resolve(__dirname, './src') },
  },
  server: {
    port: 5173,
    // The backend runs separately; the browser only talks to this server, so
    // session and CSRF cookies stay same-origin. changeOrigin must stay false:
    // Django's CSRF check compares the Origin header with the Host header.
    proxy: Object.fromEntries(
      ['/api', '/admin', '/static'].map((prefix) => [prefix, { target: backend, changeOrigin: false }]),
    ),
  },
})
