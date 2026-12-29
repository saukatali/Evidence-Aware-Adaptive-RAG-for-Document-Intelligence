import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The browser talks to one origin; Vite passes /api on to FastAPI, in development and in preview
const apiProxy = {
  '/api': {
    target: 'http://127.0.0.1:8000',
    changeOrigin: true,
  },
}

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': '/src',
    },
  },
  server: {
    host: '0.0.0.0',
    port: 5173,
    open: true,
    proxy: apiProxy,
  },
  preview: {
    proxy: apiProxy,
  },
})
