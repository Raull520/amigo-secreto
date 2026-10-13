import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [vue(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      // El front llama a /api/* y Vite lo redirige al backend FastAPI.
      '/api': 'http://127.0.0.1:8000',
    },
  },
})
