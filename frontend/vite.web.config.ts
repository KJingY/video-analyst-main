import { resolve } from 'path'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Vite config for browser-only development (no Tauri window).
// Usage:  npm run dev:web  →  http://localhost:5173
// Also used by Tauri as the dev server: tauri.conf.json beforeDevCommand.
// Requires the Python backend running: cd backend && python main.py
export default defineConfig({
  root: '.',
  plugins: [react()],
  resolve: {
    alias: { '@': resolve(__dirname, 'src') }
  },
  // Expose both VITE_ and TAURI_ env vars to the frontend bundle.
  envPrefix: ['VITE_', 'TAURI_'],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8080', changeOrigin: true },
      '/health': { target: 'http://127.0.0.1:8080', changeOrigin: true },
    },
    // Exclude the Rust build output from Vite's file watcher.
    // On Windows, Cargo-compiled .exe files are locked while running and
    // chokidar throws EBUSY if it tries to watch them.
    watch: {
      ignored: ['**/src-tauri/**'],
    },
  },
  build: {
    // Output dir matches frontendDist in tauri.conf.json ("../dist" from src-tauri/).
    outDir: 'dist',
    // Target WebView2 (Edge Chromium) baseline shipped with Windows 10/11.
    target: 'chrome105',
    rollupOptions: {
      input: { index: resolve(__dirname, 'index.html') }
    }
  }
})
