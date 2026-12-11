// The signed-in person, top right of every app screen: who they are, what they may do, and a way out.
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from './AuthContext'
import './usermenu.css'

const ROLE = {
  guest: { tag: 'Guest · read-only', text: 'You are browsing as a guest. Everything is open to read; nothing can be changed.' },
  user: { tag: 'Read-only', text: 'Your account can read everything. Changes need an admin account.' },
  admin: { tag: 'Admin · can edit', text: 'Your account can read everything and make changes: sign-offs, reviews, contributions and releases.' },
} as const

export default function UserMenu() {
  const { user, signOut } = useAuth()
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const go = useNavigate()
  useEffect(() => {
    if (!open) return
    const away = (e: Event) => { if (!box.current?.contains(e.target as Node)) setOpen(false) }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('pointerdown', away); document.removeEventListener('keydown', esc) }
  }, [open])
  if (!user) return null
  const role = ROLE[user.role as keyof typeof ROLE] ?? ROLE.user
  const name = user.role === 'guest' ? 'Guest' : user.name || user.email || 'Account'
  return (
    <div className="um" ref={box}>
      <button type="button" className={`um-btn um-${user.role}`} aria-expanded={open} aria-haspopup="true" onClick={() => setOpen((o) => !o)}>
        <span className="um-dot" aria-hidden="true">{name.slice(0, 1).toUpperCase()}</span>
        <span className="um-tag">{role.tag}</span>
      </button>
      {open && (
        <div className="um-pop" role="dialog" aria-label="Your account">
          <strong>{name}</strong>
          {user.email && <span className="um-mail">{user.email}</span>}
          <p>{role.text}</p>
          {user.role === 'guest' && <button type="button" className="um-link" onClick={() => go('/login?mode=up')}>Create an account</button>}
          <button type="button" className="um-out" onClick={async () => { await signOut(); go('/login') }}>Sign out</button>
        </div>
      )}
    </div>
  )
}
