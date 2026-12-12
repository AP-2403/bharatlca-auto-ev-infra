// One way to say that a request failed, for every screen: a plain title, one calm sentence, and the server's own
// words kept for "Details". No status codes, exception names or SQL are shown as the message. The API's sentence is
// used as the text when it was written for people (docs/api_conventions.md: sentence case, full stop, says what to
// do); anything else gets a sentence by its status.

import { ApiError } from '../api/client'

export type PlainError = {
  /** a short heading: what happened */
  title: string
  /** one sentence: what to do about it */
  text: string
  /** the server's own words and the request reference, for the "Details" fold; absent when there is nothing to add */
  details?: string
  /** the API could not be reached at all (network down, API restarting) */
  unreachable: boolean
  status?: number
}

/** A request that was cancelled on purpose (the person moved on): never an error to show. */
export function isAbort(e: unknown): boolean {
  return e instanceof DOMException ? e.name === 'AbortError' : e instanceof Error && e.name === 'AbortError'
}

const TITLES: Record<number, string> = {
  400: 'That could not be done.',
  401: 'Please sign in again.',
  403: 'Your account cannot do this.',
  404: 'That could not be found.',
  409: 'That clashes with something already there.',
  413: 'That is too large to send.',
  422: 'Some of that could not be accepted.',
  429: 'Too many requests just now.',
  503: 'The database is not available right now.',
}

const SENTENCES: Record<number, string> = {
  401: 'Your session has ended. Sign in to carry on.',
  403: 'Ask an admin if you need this.',
  404: 'It may have been renamed or removed.',
  413: 'Send a smaller file or fewer rows.',
  422: 'Check the values and try again.',
  429: 'Wait a moment, then try again.',
  503: 'Try again in a moment.',
}

/** Whether the API's message reads as a sentence meant for people rather than a program's error text. */
function forPeople(message: string): boolean {
  const m = message.trim()
  return /^[A-Z][^{}<>\n]{2,280}[.!?]$/.test(m) && !/\b(Error|Exception|Traceback|psycopg|SQLSTATE|errno)\b|sql\b/i.test(m)
}

/** A heading for a failed request by its status. */
export function errorTitle(e: unknown): string {
  if (!(e instanceof ApiError)) return 'Cannot reach the server.'
  if (TITLES[e.status]) return TITLES[e.status]
  return e.status >= 500 ? 'Something went wrong on the server.' : 'That could not be done.'
}

/** Everything a screen needs to show a failed request. */
export function plainError(e: unknown): PlainError {
  if (!(e instanceof ApiError)) {
    const raw = e instanceof Error ? e.message : ''
    return {
      title: 'Cannot reach the server.',
      text: 'Check your connection, then try again.',
      details: raw && raw !== 'Failed to fetch' ? raw : undefined,
      unreachable: true,
    }
  }
  const message = e.message?.trim() ?? ''
  const own = forPeople(message)
  const text = own && e.status !== 401 ? message : SENTENCES[e.status] ?? (e.status >= 500 ? 'Try again in a moment.' : 'Check what you entered and try again.')
  const fields = (e.fields ?? []).map((f) => `${f.path}: ${f.message}`)
  const extra = [own && text === message ? '' : message, ...fields, e.requestId ? `Reference ${e.requestId}` : ''].filter(Boolean)
  return { title: errorTitle(e), text, details: extra.length ? extra.join('\n') : undefined, unreachable: false, status: e.status }
}

/** One plain sentence for a failed request (a form's result line): the API's sentence when it is meant for people,
 *  otherwise the calm one for its status. */
export function problem(e: unknown): string {
  const p = plainError(e)
  if (p.unreachable) return 'Cannot reach the server. Check your connection, then try again.'
  if (p.status === 401) return 'Please sign in again.'
  if (e instanceof ApiError && forPeople(e.message)) return e.message.trim()
  return p.status === 422 ? 'Some of that could not be accepted. Check the values and try again.' : `${p.title} ${p.text}`.trim()
}
