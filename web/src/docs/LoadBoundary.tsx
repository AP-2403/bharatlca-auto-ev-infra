/*
Loading the docs chunk safely: this boundary and loadOnce.ts. App.tsx imports both directly, so they stay small
and pull in nothing else from docs/.

Assumptions (Documentation pages):
  A-DOCS-08  A lazily loaded screen whose chunk fails to load (a tab opened before a new deploy asks for a file
             that no longer exists, or the connection drops) reloads the page once, so the browser fetches the new
             build; if it fails again, a short message with a Reload button replaces that screen only. The once-only
             mark lives in sessionStorage and is cleared after a successful load.
*/
import { Component, type ReactNode } from 'react'

/** Catches a screen that failed to load or to render, and shows a calm message in its place instead of a blank page. */
export default class LoadBoundary extends Component<{ children: ReactNode; what: string }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div role="alert" style={{ maxWidth: 520, margin: '72px auto', padding: '0 20px', textAlign: 'center', lineHeight: 1.5 }}>
        <h1 style={{ fontSize: 20, marginBottom: 8 }}>The {this.props.what} could not be opened</h1>
        <p style={{ opacity: 0.8 }}>The connection may have dropped, or the site was just updated. Reloading usually fixes it.</p>
        <p style={{ display: 'flex', gap: 16, justifyContent: 'center', alignItems: 'center' }}>
          <button type="button" onClick={() => window.location.reload()}>Reload the page</button>
          <a href="/">Back to the start</a>
        </p>
      </div>
    )
  }
}
