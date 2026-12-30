import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'

const proxy = {
  '/api': { target: process.env.API_PROXY_URL ?? 'http://127.0.0.1:8000', changeOrigin: true },
}

export default defineConfig({
  plugins: [react(), tailwind()],
  server: { proxy },
  preview: { proxy },
  test: { include: ['src/**/*.test.ts'] },
})
