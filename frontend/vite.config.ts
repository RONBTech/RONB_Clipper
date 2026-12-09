import {defineConfig} from 'vite';
import react from '@vitejs/plugin-react';

// The Python app serves the built files from ../web, so the build goes straight there.
// Old files in ../web/brand stay; only the page and its assets are rewritten.
export default defineConfig({
  plugins: [react()],
  base: '/',
  build: {outDir: '../web', emptyOutDir: false, assetsDir: 'assets', chunkSizeWarningLimit: 2000},
  server: {
    port: 5173,
    proxy: {'/api': 'http://127.0.0.1:8765', '/media': 'http://127.0.0.1:8765', '/brand': 'http://127.0.0.1:8765', '/oauth': 'http://127.0.0.1:8765'},
  },
});
