import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

const API = process.env['GRIDCAST_API'] ?? 'http://127.0.0.1:8410';

export default defineConfig({
  plugins: [react()],
  server: { port: 5184, strictPort: true, proxy: { '/api': API } },
  preview: { port: 5185, strictPort: true, proxy: { '/api': API } },
  build: { target: 'es2023', chunkSizeWarningLimit: 700 },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.{ts,tsx}'],
    setupFiles: ['src/test-setup.ts'],
  },
});
