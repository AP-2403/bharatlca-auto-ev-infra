/*
One boundary for the whole app: a screen that fails to render, or whose code could not be downloaded, is replaced
by a calm card with a way forward instead of a blank page. App.tsx puts one around all routes and each layout puts
one around its page, so the top bar and side list stay when a single screen fails. The boundary clears itself
when the person moves to another page (resetKey). A chunk that fails to load is first retried by reloading the
page once (lib/loadOnce.ts).

Assumptions (Documentation pages):
  A-DOCS-08  A lazily loaded screen whose chunk fails to load (a tab opened before a new deploy asks for a file
             that no longer exists, or the connection drops) reloads the page once, so the browser fetches the new
             build; if it fails again, a short message with a Reload button replaces that screen only. The once-only
             mark lives in sessionStorage and is cleared after a successful load.
*/
import { Component, type ErrorInfo, type ReactNode } from 'react'
import { Brand } from './Brand'
import { buttonClass } from './buttonClass'
import { cx } from './cx'

type Props = {
  children: ReactNode
  /** what failed, in the title: "documentation" -> "The documentation could not be opened" */
  what?: string
  /** the boundary clears when this changes (pass the path, so moving to another page recovers) */
  resetKey?: unknown
  /** fills the screen and shows the brand: for the outermost boundary, where no top bar is left */
  full?: boolean
}

export class ErrorBoundary extends Component<Props, { failed: boolean; key: unknown }> {
  state = { failed: false, key: this.props.resetKey }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  static getDerivedStateFromProps(props: Props, state: { failed: boolean; key: unknown }) {
    return props.resetKey !== state.key ? { failed: false, key: props.resetKey } : null
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    // for the person who opens the console to report it; nothing is sent anywhere
    console.error('A screen failed to render:', error, info.componentStack)
  }

  render() {
    if (!this.state.failed) return this.props.children
    const { what, full } = this.props
    // plain links and a plain reload: this must work even when the router or a chunk is what broke
    return (
      <div className={cx('state-page', full && 'state-page--full')} role="alert">
        <section className="state-card">
          {full && <Brand to={null} className="state-card__brand" />}
          <h1 className="state-card__title">{what ? `The ${what} could not be opened` : 'Something went wrong on this page'}</h1>
          <p>The connection may have dropped, or the site was just updated. Reloading usually fixes it.</p>
          <div className="state-card__actions">
            <button type="button" className={buttonClass({ variant: 'primary' })} onClick={() => window.location.reload()}>Reload the page</button>
            <a className={buttonClass()} href="/">Back to the start</a>
          </div>
        </section>
      </div>
    )
  }
}
