import type { ReactNode } from 'react'
import { useTitle } from '../hooks/useTitle'
import { cx } from './cx'

/** The body of a page: its one h1, an optional intro and actions, then the content at a set width. It also sets
 *  the browser tab's title ("<title> · BharatLCA"). Every page of the Calculator, Settings and the database's
 *  reading screens starts with this, so headings and widths line up from page to page.
 *    width: narrow (forms, reading: 860px), default (1200px), wide (tables and charts: 1600px)
 *    align: start (default: hard against the side list, so every area's pages share one left edge) or centre */
export function PageShell({ title, tabTitle, intro, actions, crumbs, width = 'default', align = 'start', className, children }: {
  title: string
  /** the tab title when it should differ from the heading */
  tabTitle?: string
  intro?: ReactNode
  /** buttons to the right of the title */
  actions?: ReactNode
  /** a trail above the title: links back up the hierarchy */
  crumbs?: ReactNode
  width?: 'narrow' | 'default' | 'wide'
  align?: 'centre' | 'start'
  className?: string
  children: ReactNode
}) {
  useTitle(tabTitle ?? title)
  return (
    <div className={cx('page', width !== 'default' && `page--${width}`, align === 'start' && 'page--start', className)}>
      {crumbs && <nav className="crumbs" aria-label="You are here">{crumbs}</nav>}
      <header className="page-head">
        <div>
          <h1 className="page-head__title">{title}</h1>
          {intro && <p className="page-head__sub">{intro}</p>}
        </div>
        {actions && <div className="page-head__actions">{actions}</div>}
      </header>
      {children}
    </div>
  )
}
