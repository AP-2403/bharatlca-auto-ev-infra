// A slim line under the shared top bar on every page (components/AppTopBar.tsx renders it; its look is in
// styles/components.css): the site banner an admin set (site.banner), and a note while the
// database is in read-only maintenance (site.read_only). The banner can be put away for this browser tab.
import { useState } from 'react'
import { READ_ONLY_TEXT, useAuth } from '../auth/useAuth'
import { MAIN_ID } from '../hooks/useRouteEffects'
import { useBanner } from './siteStatus'

const DISMISSED = 'bharatlca.banner.dismissed'

function dismissedText(): string | null {
  try { return sessionStorage.getItem(DISMISSED) } catch { return null }
}

export default function SiteBanner() {
  const banner = useBanner()
  const { user, config } = useAuth()
  const [gone, setGone] = useState<string | null>(dismissedText)
  const showBanner = !!banner?.on && !!banner.text && gone !== banner.text
  const readOnly = !!config?.read_only && !!user
  if (!showBanner && !readOnly) return null
  const hide = () => {
    if (!banner) return
    try { sessionStorage.setItem(DISMISSED, banner.text) } catch { /* hidden for this page only */ }
    setGone(banner.text)
    // the button goes away with the banner: the focus moves to the page's content, not to the top of the document
    document.getElementById(MAIN_ID)?.focus()
  }
  return (
    <div className="site-banners">
      {showBanner && (
        // a status, never an alert, even as a warning: it is mounted again on every move between the app's parts, and
        // an alert would interrupt each time. The warning tone is said in words for screen readers.
        <div className={`site-banner ${banner.tone === 'warning' ? 'warn' : 'info'}`} role="status">
          <span className="site-banner-dot" aria-hidden="true" />
          <p>{banner.tone === 'warning' && <span className="sr-only">Warning: </span>}{banner.text}</p>
          <button type="button" onClick={hide} aria-label="Hide this message">×</button>
        </div>
      )}
      {readOnly && (
        <div className="site-banner warn" role="status">
          <span className="site-banner-dot" aria-hidden="true" />
          <p>{user?.role === 'admin'
            ? 'Read-only maintenance is on. Only admins can add or change data until it is switched off in Settings.'
            : READ_ONLY_TEXT}</p>
        </div>
      )}
    </div>
  )
}
