// Frontend tests: npm test (vitest run). Reuses the app's Vite config (plugins, fs allow-list) and adds the test
// settings. Files run in plain Node unless they start with "// @vitest-environment jsdom" (screens, DOM helpers).
import { defineConfig, mergeConfig } from 'vitest/config'
import viteConfig from './vite.config.ts'

export default mergeConfig(viteConfig, defineConfig({
  test: {
    include: ['src/**/*.test.{ts,tsx}'],
    setupFiles: ['src/test/setup.ts'],
    environment: 'node',
    // a fixed API base, so tests can assert the exact address a request goes to
    env: { VITE_API_BASE: 'http://api.test' },
    restoreMocks: true,
    unstubGlobals: true,
    unstubEnvs: true,
  },
}))
