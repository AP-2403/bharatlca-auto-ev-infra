// A small pill with what the signed-in person may do (auth/access.ts): account menu, sign-in page, landing page.
import { accessLabel, accessOf } from './access'
import './access.css'

export default function AccessBadge({ role, className }: { role: string; className?: string }) {
  const level = accessOf(role)
  return <span className={`access-badge access-${level}${className ? ` ${className}` : ''}`}>{accessLabel(level)}</span>
}
