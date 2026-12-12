// The list on the left of an app area (the Calculator's pages, a database's sections, the docs): groups of links,
// the current one marked. At 860px and under it folds into one "Go to" menu button, so it never pushes the page
// down. The menu moves only on an explicit choice (a click, Enter on a link): opening it, or pressing the arrow
// keys inside it, never changes the page (WCAG 3.2.2 On Input; a native <select> did on Windows).
import { useCallback, useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import { useDismiss } from '../hooks/useDismiss'
import { Button } from './Button'
import { cx } from './cx'

export type SideItem = {
  to: string
  label: string
  /** current only on exactly this address (an area's first page: /tools, not /tools/compare) */
  end?: boolean
  /** a quiet figure at the right: a row count */
  count?: ReactNode
  /** greyed, still a link: a table with no rows */
  quiet?: boolean
  title?: string
}
/** Every group has a title, the first one included: the same rule in every area's side list. */
export type SideGroup = { title: string; items: SideItem[] }

const matches = (path: string, item: SideItem) => (item.end ? path === item.to : path === item.to || path.startsWith(`${item.to}/`))

export function AppSide({ label, groups, top, foot, menuLabel = 'Go to', className }: {
  /** names the list for screen readers: "Calculator pages" */
  label: string
  groups: SideGroup[]
  /** a small slot above the groups on wide screens (the docs' "Filter pages" box); hidden at 860px and under */
  top?: ReactNode
  /** a quiet line under the list */
  foot?: ReactNode
  /** what the narrow-screen menu button says when no item is the current page, and the start of its name */
  menuLabel?: string
  className?: string
}) {
  const { pathname } = useLocation()
  const all = groups.flatMap((g) => g.items)
  // the most specific item that contains this address
  const current = all.filter((i) => matches(pathname, i)).sort((a, b) => b.to.length - a.to.length)[0]
  return (
    <nav className={cx('app-side', className)} aria-label={label}>
      {top && <div className="app-side__top">{top}</div>}
      {groups.map((g) => (
        <div key={g.title}>
          <h2 className="app-side__title">{g.title}</h2>
          <ul className="app-side__list">
            {g.items.map((i) => (
              <li key={i.to}>
                <NavLink to={i.to} end={i.end} title={i.title} className="app-side__item">
                  <span className={i.quiet ? 'text-muted' : undefined}>{i.label}</span>
                  {i.count !== undefined && <span className="app-side__count">{i.count}</span>}
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      ))}
      {foot && <div className="app-side__foot">{foot}</div>}
      <SideMenu groups={groups} current={current} menuLabel={menuLabel} />
    </nav>
  )
}

/** The narrow-screen form: a full-width button naming the current page that opens the same groups in a panel (the
 *  kit's popover panel and .menu items). Escape or a press outside closes it and the focus returns to the button;
 *  Tab past its last link closes it and goes on; the arrow keys, Home and End move between its links. */
function SideMenu({ groups, current, menuLabel }: { groups: SideGroup[]; current: SideItem | undefined; menuLabel: string }) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const btn = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const pid = useId()
  const { pathname } = useLocation()
  /** `back`: put the focus on the button again (not when the page changes: the new page takes the focus) */
  const close = useCallback((back = true) => {
    setOpen(false)
    if (back) btn.current?.focus()
  }, [])
  useDismiss(open, box, close)

  // another page by any road (a link on the page, the browser's Back): the menu is closed there
  const [seen, setSeen] = useState(pathname)
  if (seen !== pathname) { setSeen(pathname); setOpen(false) }

  // on opening, the focus goes to the current page in the list (else the first), ready for the arrow keys
  useEffect(() => {
    if (!open || !panel.current) return
    const links = [...panel.current.querySelectorAll<HTMLAnchorElement>('a')]
    ;(links.find((a) => a.getAttribute('aria-current') === 'page') ?? links[0])?.focus()
  }, [open])

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const links = [...(panel.current?.querySelectorAll<HTMLAnchorElement>('a') ?? [])]
    if (!links.length) return
    const at = links.indexOf(document.activeElement as HTMLAnchorElement)
    const to = e.key === 'ArrowDown' ? (at + 1) % links.length
      : e.key === 'ArrowUp' ? (at <= 0 ? links.length - 1 : at - 1)
        : e.key === 'Home' ? 0
          : e.key === 'End' ? links.length - 1 : -1
    if (to < 0) return
    e.preventDefault()
    links[to].focus()
  }

  return (
    <div className="popover app-side__menu" ref={box}
      onBlur={(e) => { if (open && e.relatedTarget && !box.current?.contains(e.relatedTarget as Node)) close(false) }}>
      <Button ref={btn} className="app-side__menu-btn" aria-label={current ? `${menuLabel}: ${current.label}` : menuLabel}
        aria-expanded={open} aria-controls={pid} onClick={() => setOpen((o) => !o)}>
        <span className="app-side__menu-label">{current ? current.label : menuLabel}</span>
        <span aria-hidden="true" className="caret">▾</span>
      </Button>
      {/* built only while open (as Popover does), so the page holds one copy of the list; aria-controls may name a
          panel that is not there while aria-expanded is false */}
      {open && <div id={pid} ref={panel} className="popover__panel app-side__panel" onKeyDown={onKeyDown}>
        {groups.map((g) => (
          <div key={g.title} className="app-side__panel-group">
            <p className="app-side__panel-title" aria-hidden="true">{g.title}</p>
            <ul className="menu" aria-label={g.title}>
              {g.items.map((i) => (
                <li key={i.to}>
                  <NavLink to={i.to} end={i.end} title={i.title} className="menu__item app-side__panel-item"
                    onClick={() => close(i.to === pathname)}>
                    <span className={i.quiet ? 'text-muted' : undefined}>{i.label}</span>
                    {i.count !== undefined && <span className="app-side__count">{i.count}</span>}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>}
    </div>
  )
}
