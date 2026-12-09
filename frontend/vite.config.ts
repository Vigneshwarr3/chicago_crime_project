import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    // The browser only talks to Vite; Vite forwards /api to the FastAPI
    // container, so the backend needs no CORS entry for the dev server.
    // The chat service has no host port in production; for local work run a
    // copy published on 127.0.0.1:9540.
    proxy: {
      '/api': 'http://localhost:8000',
      '/rag-api': 'http://localhost:9540',
    },
  },
})
