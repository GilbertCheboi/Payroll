// frontend/vite.config.js
import { defineConfig } from 'vite'

export default defineConfig({
  build: {
    rollupOptions: {
      input: { main: 'index.html', 'firebase-messaging-sw': 'src/firebase-worker.js' },
      output: { entryFileNames: chunk => chunk.name === 'firebase-messaging-sw' ? 'firebase-messaging-sw.js' : 'assets/[name]-[hash].js' },
    },
  },
  server: {
    host: true,
    headers: { "Service-Worker-Allowed": "/" },
  }
})
