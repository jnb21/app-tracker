import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// `npm run dev` serves the app on http://localhost:5173 and sends /api to the API on :8000.
// The browser sees one address, so the session cookie is first-party and the API's Origin
// check (APPTRACKER_PUBLIC_ORIGIN, http://localhost:5173 by default) passes.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
})
