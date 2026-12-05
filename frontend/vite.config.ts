import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

const apiTarget = process.env.INKFLOW_API_URL || 'http://127.0.0.1:8765';

export default defineConfig({
  plugins: [react()],
  base: '/',
  server: {
    host: '0.0.0.0',
    port: 5173,
    // Allow Arena / E2B preview hosts (https://{port}-{sandboxId}.e2b.app)
    allowedHosts: true,
    // Vite 6 answers preflight OPTIONS itself with a localhost-only default; permit preview origin too.
    cors: {
      origin: [/^https:\/\/[a-zA-Z0-9-]+\.e2b\.app$/, /^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$/],
    },
    proxy: {
      '/api': {
        target: apiTarget,
        changeOrigin: true,
      },
    },
  },
  preview: {
    host: '0.0.0.0',
    allowedHosts: true,
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    sourcemap: false,
    chunkSizeWarningLimit: 900,
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    css: true,
  },
});
