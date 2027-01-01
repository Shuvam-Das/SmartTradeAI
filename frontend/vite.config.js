import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'path'

export default defineConfig({
  plugins: [react()],
  base: process.env.VITE_BASE_PATH || '/',
  resolve: {
    alias: { '@': path.resolve(__dirname, './src') },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:55555',
        changeOrigin: false,
      },
      '/health': {
        target: 'http://127.0.0.1:55555',
        changeOrigin: false,
      },
      '/docs': {
        target: 'http://127.0.0.1:55555',
        changeOrigin: false,
      },
      '/openapi.json': {
        target: 'http://127.0.0.1:55555',
        changeOrigin: false,
      },
      '/ws': {
        target: 'ws://127.0.0.1:55555',
        ws: true,
      },
    },
  },
  build: { outDir: 'dist', sourcemap: false },
})
