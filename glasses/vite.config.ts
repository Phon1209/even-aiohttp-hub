import { defineConfig } from 'vite'
import glassesMirror from 'glasses-mirror/vite'

export default defineConfig({
  // Mirrors the glasses display to the glasses-mirror relay when VITE_MIRROR_URL is set.
  plugins: [glassesMirror()],
  server: { host: true, port: 5175, strictPort: true },
  build: { target: 'esnext' },
})
