import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// Separate build, no disposable API proxy. The future deployment serves
// modern.html and these assets on the authenticated dedicated origin.
export default defineConfig(({ mode }) => ({
  plugins: [vue()],
  base: './',
  build: {
    outDir: 'dist-local',
    rollupOptions: { input: mode === 'measured-preview' ? 'measured.html' : 'modern.html' },
  },
}))
