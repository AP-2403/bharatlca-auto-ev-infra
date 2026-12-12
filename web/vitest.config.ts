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
    // stylesheets a screen imports stay empty in tests (the default); one read as text ("x.css?raw") keeps its
    // content, so styles/styles.test.ts can check the rules of the stylesheets themselves
    css: { include: [/\.css\?raw$/] },
    restoreMocks: true,
    unstubGlobals: true,
    unstubEnvs: true,
  },
}))
