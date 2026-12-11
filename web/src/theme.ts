// Light, dark, or follow the system. The choice is stored in this browser and applied as data-theme on <html>,
// which every stylesheet already keys its dark tokens on (index.css, viz.css, db/db.css).
import { useEffect, useState } from 'react'

export type ThemeChoice = 'light' | 'dark' | 'system'
const KEY = 'bharatlca.theme'

function stored(): ThemeChoice {
  try {
    const v = localStorage.getItem(KEY)
    return v === 'light' || v === 'dark' ? v : 'system'
  } catch { return 'system' }
}

export function applyTheme(choice: ThemeChoice) {
  const root = document.documentElement
  if (choice === 'system') root.removeAttribute('data-theme')
  else root.setAttribute('data-theme', choice)
}

/** Apply the stored choice before the first paint (called from main.tsx). */
export function initTheme() { applyTheme(stored()) }

export function useTheme(): [ThemeChoice, (c: ThemeChoice) => void] {
  const [choice, setChoice] = useState<ThemeChoice>(stored)
  useEffect(() => {
    applyTheme(choice)
    try { if (choice === 'system') localStorage.removeItem(KEY); else localStorage.setItem(KEY, choice) } catch { /* kept for this visit only */ }
  }, [choice])
  return [choice, setChoice]
}
