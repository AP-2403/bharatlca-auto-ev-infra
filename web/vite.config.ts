import react from '@vitejs/plugin-react'
import { defineConfig, searchForWorkspaceRoot } from 'vite'

// The big libraries get their own files, so each is downloaded once, only by the screens that use it, and stays
// cached when the app's own code changes. The entry file holds the landing page, sign-in and the shared kit.
// Highest priority first: React must be claimed by its own group before the chart group can pull it in as a
// dependency of echarts-for-react (which would make every page download the chart library).
const VENDOR = [
  { name: 'react', test: /node_modules[\\/](react|react-dom|react-router|react-router-dom|scheduler|cookie|set-cookie-parser)[\\/]/, priority: 30 },
  { name: 'echarts', test: /node_modules[\\/](echarts|zrender|echarts-for-react|size-sensor|fast-deep-equal|tslib)[\\/]/, priority: 20 },
  { name: 'markdown', test: /node_modules[\\/](marked|dompurify)[\\/]/, priority: 10 },
]

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // The docs pages bundle ../docs/*.md and ../README.md (src/docs/catalog.ts); the dev server may read those too.
  server: { fs: { allow: [searchForWorkspaceRoot(process.cwd()), '../docs', '../README.md'] } },
  build: {
    // the chart library is one large file by nature (about 1.1 MB, 380 KB compressed); only chart screens load it
    chunkSizeWarningLimit: 1200,
    rolldownOptions: { output: { codeSplitting: { groups: VENDOR } } },
  },
})
