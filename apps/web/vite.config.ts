import { defineConfig } from 'vitest/config'
import vue from '@vitejs/plugin-vue'

// The development identity stub is deliberately bound to loopback by the API.
// Vite also listens only on loopback; neither service should be LAN-exposed.
export default defineConfig({
  plugins: [vue()],
  server: {
    host: '127.0.0.1',
    proxy: { '/api/v1': 'http://127.0.0.1:5051' },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['src/test/setup.ts'],
    include: ['src/**/*.test.ts'],
    clearMocks: true,
    // Node 25 and later define their own localStorage, which hides the one from jsdom.
    poolOptions: { forks: { execArgv: ['--no-experimental-webstorage'] } },
  },
})
