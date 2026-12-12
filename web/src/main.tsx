import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
// The design system, in this order: names, the page itself, the shared classes, paper. Each area's own layout
// file is imported by that area and loads after these.
import './styles/tokens.css'
import './styles/base.css'
import './styles/components.css'
import './styles/print.css'
import App from './App.tsx'
import { initTheme } from './theme'

initTheme()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
