// The states every screen shares: loading, a failed request, nothing to show, and a short result line.
// A failed load never looks like an empty list, and an empty list never looks like an error.
import { useEffect, type ReactNode } from 'react'
import { announce } from '../lib/announce'
import { plainError } from '../lib/errors'
import { Button } from './Button'
import { Art, type ArtName } from './Art'
import { cx } from './cx'

/** A spinner with words. `note` is a second, quieter line for slow work ("This can take up to a minute.");
 *  `page` centres it in a tall area (a whole screen loading); `inline` sits inside a sentence or a button row. */
export function Loading({ label = 'Loading', note, page, inline, className }: { label?: string; note?: string; page?: boolean; inline?: boolean; className?: string }) {
  return (
    <div className={cx('loading', page && 'loading--page', inline && 'loading--inline', className)} role="status">
      <span>{label.replace(/[.…]+$/, '')}…{note && <span className="loading__note"> {note}</span>}</span>
    </div>
  )
}

/** A failed request: a plain title, one sentence, "Try again" when the screen can ask again, and the server's own
 *  words under "Details". A screen that knows better words passes `title` and `text`. */
export function ErrorNote({ error, title, text, onRetry, retryLabel = 'Try again', className }: {
  error: unknown; title?: string; text?: string; onRetry?: () => void; retryLabel?: string; className?: string
}) {
  const p = plainError(error)
  const raw = error instanceof Error ? error.message : ''
  // the server's sentence moves under Details when the screen gave its own text
  const details = text && !p.unreachable && raw && raw !== text && !p.details?.includes(raw) ? [raw, p.details].filter(Boolean).join('\n') : p.details
  return (
    <div className={cx('msg msg--danger', className)} role="alert">
      <strong>{title ?? p.title}</strong>
      <span>{text ?? p.text}</span>
      {details && <details className="msg__details"><summary>Details</summary><code>{details}</code></details>}
      {onRetry && <div className="msg__actions"><Button size="sm" onClick={onRetry}>{retryLabel}</Button></div>}
    </div>
  )
}

/** Nothing to show, said calmly: "No submissions yet" plus the next step. Not an error. */
export function EmptyNote({ title, hint, action, boxed, art, className }: {
  title: string; hint?: ReactNode; action?: ReactNode; boxed?: boolean
  /** the small picture above the words. A boxed note has one unless this is false: a magnifier when the title speaks
   *  of a search or a match, an empty tray otherwise. */
  art?: ArtName | false
  className?: string
}) {
  const pic = art ?? (boxed ? (/match|search|no rows/i.test(title) ? 'note-search' : 'note-empty') : false)
  return (
    <div className={cx('empty', boxed && 'empty--boxed', className)}>
      {pic && <Art name={pic} className="empty__art" />}
      <p className="empty__title">{title}</p>
      {hint && <p className="empty__hint">{hint}</p>}
      {action && <div className="empty__action">{action}</div>}
    </div>
  )
}

export type MsgTone = 'info' | 'success' | 'warning' | 'danger'

/** A short message. Two ways to use it:
 *  - a result line next to a control: `<Msg ok={ok} bad={bad} />` (hooks/useAction.ts gives both; nothing renders
 *    when both are empty);
 *  - a note: `<Msg tone="warning" title="Heads up">Text</Msg>`.
 *  Bad news is an alert (read out at once). Good news (`ok`) is read out through the page's one polite region
 *  (lib/announce.ts), which is there before the text arrives: a status box mounted with its text often is not
 *  read. A note is a status. */
export function Msg({ ok, bad, tone, title, children, className }: {
  ok?: string | null; bad?: string | null; tone?: MsgTone; title?: string; children?: ReactNode; className?: string
}) {
  const good = !bad && ok ? ok : null
  useEffect(() => { if (good) announce(good) }, [good])
  const t: MsgTone = bad ? 'danger' : ok ? 'success' : tone ?? 'info'
  const body = bad ?? ok ?? children
  if (!body && !title) return null
  return (
    <div className={cx('msg', `msg--${t}`, className)} role={t === 'danger' ? 'alert' : good ? undefined : 'status'}>
      {title && <strong>{title}</strong>}
      {body && <span>{body}</span>}
    </div>
  )
}
