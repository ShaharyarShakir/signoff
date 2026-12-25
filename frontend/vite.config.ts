import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Fail if the port is taken: the backend's CORS rule names this exact port.
  server: { port: 5173, strictPort: true },
})
