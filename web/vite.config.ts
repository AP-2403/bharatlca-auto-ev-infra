import react from '@vitejs/plugin-react'
import { defineConfig, searchForWorkspaceRoot } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // The docs pages bundle ../docs/*.md and ../README.md (src/docs/catalog.ts); the dev server may read those too.
  server: { fs: { allow: [searchForWorkspaceRoot(process.cwd()), '../docs', '../README.md'] } },
})
