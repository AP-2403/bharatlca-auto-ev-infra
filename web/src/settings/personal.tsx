// Personal sections of the settings page: Profile, Password & security, Appearance, Query defaults, API tokens and
// Your data. Everything except Appearance needs an account (a guest has nothing saved on the server).
import { useRef, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { me, TOKEN_DAYS, type ApiToken, type Density, type NumberFormat, type PageSize, type SavedQuery, type StartPage, type TimeZonePref, type TokenDays } from '../api/account'
import { API_BASE } from '../api/client'
import { roleCan } from '../auth/access'
import { useAuth } from '../auth/useAuth'
import { Badge, Button, Card, Checkbox, ConfirmButton, EmptyNote, ErrorNote, Loading, Msg, RoleBadge, Segmented, Select, TextInput } from '../components'
import { useAction, useFocusBack, useLoad } from '../hooks'
import { fmtInt, fmtWhen } from '../lib/format'
import { useTheme, type ThemeChoice } from '../theme'
import { NAME_MAX, PAGE_SIZES, QUERY_LIMIT_MAX, QUERY_LIMIT_MIN, START_PAGES, TIME_ZONES } from './prefs'
import { deviceName } from './device'
import { Row, ShownOnce } from './ui'

const when = (iso: string | null | undefined) => (iso ? fmtWhen(iso) : '–')

// ---------------------------------------------------------------- Profile
export function ProfileSection() {
  const { refresh } = useAuth()
  const profile = useLoad('me-profile', () => me.profile())
  const act = useAction()
  const p = profile.data
  // what is typed, until it is saved (then the saved name shows again)
  const [typed, setTyped] = useState<string | null>(null)
  const name = typed ?? p?.name ?? ''
  const setName = setTyped
  const trimmed = name.trim()
  const nameProblem = !trimmed ? 'Your name cannot be empty.' : trimmed.length > NAME_MAX ? `Use at most ${NAME_MAX} characters.`
    : trimmed.includes('@') ? 'A name cannot contain @: it is shown publicly next to the changes you make.' : null
  const save = (e: FormEvent) => {
    e.preventDefault()
    if (nameProblem || !p) return
    void act.run('name', async () => { await me.rename(trimmed); await refresh(); profile.reload(); setTyped(null) }, 'Saved.')
  }
  return (
    <Card id="profile" title="Your details" intro="Your name is shown next to the changes you make, as “Name (#number)”. Your email is never shown to others.">
      {profile.error ? <ErrorNote error={profile.error} onRetry={profile.reload} title="Your profile could not be loaded." /> : !p ? <Loading /> : (
        <>
          <form className="set-rows" onSubmit={save}>
            <Row label="Name" htmlFor="set-name" help={nameProblem && name !== p.name ? <span className="set-warn">{nameProblem}</span> : `Up to ${NAME_MAX} characters.`}>
              <div className="set-inline">
                <TextInput id="set-name" value={name} onChange={(v) => { setName(v); act.clear() }} maxLength={NAME_MAX} autoComplete="name"
                  invalid={(!!nameProblem && name !== p.name) || undefined} />
                <Button type="submit" variant="primary" busy={act.busy === 'name'} disabled={!!nameProblem || trimmed === p.name}>{act.busy === 'name' ? 'Saving…' : 'Save'}</Button>
              </div>
            </Row>
            <Row label="Email"><span className="set-value">{p.email}</span></Row>
            <Row label="Signs in with"><span className="set-value">{p.provider === 'google' ? (p.has_password ? 'Google, or email and password' : 'Google') : 'Email and password'}</span></Row>
            <Row label="Access" help={roleCan(p.role)}><RoleBadge role={p.role} /></Row>
            <Row label="Account number"><span className="set-value">#{p.id}</span></Row>
            <Row label="Joined on"><span className="set-value">{when(p.created_at)}</span></Row>
            <Row label="Last sign-in"><span className="set-value">{when(p.last_login_at)}</span></Row>
          </form>
          <Msg ok={act.ok} bad={act.bad} />
        </>
      )}
    </Card>
  )
}

// ---------------------------------------------------------------- Password & security
export function SecuritySection() {
  const { config } = useAuth()
  // reloaded after a change: an account that just set its first password now has one, so the next change asks for it
  const profile = useLoad('me-profile-security', () => me.profile())
  const [setOnce, setSetOnce] = useState(false)
  const sessions = useLoad('me-sessions', () => me.sessions())
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [again, setAgain] = useState('')
  const [show, setShow] = useState(false)
  const pw = useAction()
  const ses = useAction()
  const min = config?.password_min ?? 8
  const hasPassword = setOnce || (profile.data?.has_password ?? true)
  const tooShort = next.length > 0 && next.length < min
  const mismatch = again.length > 0 && again !== next
  const canSave = next.length >= min && again === next && (!hasPassword || current.length > 0)
  const change = (e: FormEvent) => {
    e.preventDefault()
    if (!canSave) return
    void pw.run('pw', async () => {
      await me.changePassword(hasPassword ? { current, new: next } : { new: next })
      setCurrent(''); setNext(''); setAgain(''); setSetOnce(true); sessions.reload(); profile.reload()
    }, hasPassword ? 'Password changed. Your other devices have been signed out.' : 'Password set. You can now also sign in with your email and this password.')
  }
  const others = (sessions.data ?? []).filter((s) => !s.current)
  const kind = show ? 'text' : 'password'
  return (
    <>
      <Card id="password" title={hasPassword ? 'Change password' : 'Set a password'}
        intro={hasPassword ? 'After a change, every other device where you are signed in is signed out and your API tokens stop working.' : 'You sign in with Google. A password lets you sign in with your email too.'}>
        <form className="set-rows" onSubmit={change}>
          {hasPassword && (
            <Row label="Current password" htmlFor="set-pw-cur">
              <TextInput id="set-pw-cur" type={kind} value={current} onChange={(v) => { setCurrent(v); pw.clear() }} autoComplete="current-password" />
            </Row>
          )}
          <Row label="New password" htmlFor="set-pw-new" help={tooShort ? <span className="set-warn">Use at least {min} characters.</span> : `At least ${min} characters.`}>
            <TextInput id="set-pw-new" type={kind} value={next} onChange={(v) => { setNext(v); pw.clear() }} autoComplete="new-password" invalid={tooShort || undefined} />
          </Row>
          <Row label="New password again" htmlFor="set-pw-again" help={mismatch ? <span className="set-warn">The two new passwords are not the same.</span> : undefined}>
            <TextInput id="set-pw-again" type={kind} value={again} onChange={(v) => { setAgain(v); pw.clear() }} autoComplete="new-password" invalid={mismatch || undefined} />
          </Row>
          <div className="set-actions">
            <Checkbox className="set-check" checked={show} onChange={setShow} label="Show passwords" />
            <Button type="submit" variant="primary" busy={pw.busy === 'pw'} disabled={!canSave}>{pw.busy === 'pw' ? 'Saving…' : hasPassword ? 'Change password' : 'Set password'}</Button>
          </div>
        </form>
        <Msg ok={pw.ok} bad={pw.bad} />
      </Card>

      <Card id="sessions" title="Where you are signed in" intro="Each device or browser where your account is signed in. Sign out of any you do not recognise.">
        {sessions.error ? <ErrorNote error={sessions.error} onRetry={sessions.reload} title="The list could not be loaded." /> : !sessions.data ? <Loading /> : (
          <>
            <ul className="set-list">
              {sessions.data.map((s) => (
                <li key={s.id} className="set-item">
                  <div className="set-item-main">
                    <strong>{deviceName(s.user_agent)}{s.current && <Badge tone="success">This device</Badge>}</strong>
                    <span className="hint">{s.ip ? `${s.ip} · ` : ''}last active {when(s.last_seen_at ?? s.created_at)} · signed in {when(s.created_at)} · ends {when(s.expires_at)}</span>
                  </div>
                  {!s.current && (
                    <Button size="sm" busy={ses.busy === s.id} disabled={!!ses.busy && ses.busy !== s.id}
                      onClick={() => void ses.run(s.id, async () => { await me.endSession(s.id); sessions.reload() }, 'Signed out of that device.')}>
                      {ses.busy === s.id ? 'Signing out…' : 'Sign out'}
                    </Button>
                  )}
                </li>
              ))}
            </ul>
            <div className="set-actions">
              <ConfirmButton label="Sign out everywhere else" disabled={others.length === 0} busy={ses.busy === 'all'}
                question={`Sign out of ${others.length} other ${others.length === 1 ? 'device' : 'devices'}?`} yes="Sign them out"
                onYes={() => void ses.run('all', async () => { const r = await me.endOtherSessions(); sessions.reload(); return r },
                  (r) => `Signed out of ${r.revoked} other ${r.revoked === 1 ? 'device' : 'devices'}.`)} />
              {others.length === 0 && <span className="hint">You are signed in only here.</span>}
            </div>
            <Msg ok={ses.ok} bad={ses.bad} />
          </>
        )}
      </Card>
    </>
  )
}

// ---------------------------------------------------------------- Appearance
const THEME_OPTIONS: { value: ThemeChoice; label: string }[] = [
  { value: 'light', label: 'Light' }, { value: 'dark', label: 'Dark' }, { value: 'system', label: 'Same as this device' },
]

/** A fixed moment for the time-zone example (12 Dec 2026, 08:35 UTC). */
const SAMPLE_TIME = '2026-12-12T08:35:00Z'

export function AppearanceSection() {
  const { prefs, savePrefs, isAccount } = useAuth()
  const [theme, setTheme] = useTheme()
  const act = useAction()
  const save = (patch: Parameters<typeof savePrefs>[0]) => void act.run('prefs', () => savePrefs(patch), isAccount ? 'Saved to your account.' : 'Saved in this browser.')
  // formatters read the prefs in force (settings/prefs.ts), which AuthContext updates before this renders
  const sample = { n: fmtInt(1234567), at: fmtWhen(SAMPLE_TIME) }
  return (
    <Card id="appearance" title="Look and format"
      intro={isAccount ? 'How the app looks and shows numbers and dates. Saved to your account, so every device you sign in on uses them.'
        : 'How the app looks and shows numbers and dates. As a guest these are kept in this browser only.'}>
      <div className="set-rows">
        <Row label="Theme" help="Light, dark, or follow your device’s own setting.">
          <Segmented label="Theme" value={theme} options={THEME_OPTIONS} onChange={(t) => { act.clear(); setTheme(t) }} />
        </Row>
        <Row label="Density" help="Compact fits more rows on screen in tables and lists.">
          <Segmented<Density> label="Density" value={prefs.density} options={[{ value: 'comfortable', label: 'Comfortable' }, { value: 'compact', label: 'Compact' }]}
            onChange={(density) => save({ density })} />
        </Row>
        <Row label="Number format" help={<>Counts are shown like <strong>{sample.n}</strong>.</>}>
          <Segmented<NumberFormat> label="Number format" value={prefs.number_format}
            options={[{ value: 'indian', label: '12,34,567 (Indian)' }, { value: 'international', label: '1,234,567 (international)' }]}
            onChange={(number_format) => save({ number_format })} />
        </Row>
        <Row label="Time zone" htmlFor="set-tz" help={<>Dates and times are shown like <strong>{sample.at}</strong>.</>}>
          <Select id="set-tz" width="auto" value={prefs.time_zone} onChange={(v) => save({ time_zone: v as TimeZonePref })}>
            {TIME_ZONES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
          </Select>
        </Row>
        <Row label="Rows per page" htmlFor="set-rows" help="How many rows a table shows at first. You can still change it on each table.">
          <Select id="set-rows" width="auto" value={String(prefs.page_size)} onChange={(v) => save({ page_size: Number(v) as PageSize })}>
            {PAGE_SIZES.map((n) => <option key={n} value={n}>{n} rows</option>)}
          </Select>
        </Row>
        <Row label="Start page" htmlFor="set-start" help="Where you land after signing in, unless a link took you somewhere else.">
          <Select id="set-start" width="auto" value={prefs.start_page} onChange={(v) => save({ start_page: v as StartPage })}>
            {START_PAGES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </Select>
        </Row>
      </div>
      <Msg ok={act.ok} bad={act.bad} />
    </Card>
  )
}

/** A guest's settings page: Appearance (kept in this browser) and a calm invitation to create an account. */
export function GuestCard() {
  const go = useNavigate()
  return (
    <Card id="guest" title="Create an account to save settings" intro="As a guest you can read everything and choose how the app looks in this browser. With a free account you can also keep your settings on every device, save queries and create API tokens.">
      <div className="set-actions">
        <Button variant="primary" onClick={() => go('/login?mode=up')}>Create an account</Button>
        <Button onClick={() => go('/login')}>Sign in</Button>
      </div>
    </Card>
  )
}

// ---------------------------------------------------------------- Query defaults
const HISTORY_KEY = 'bharatlca.db.queries'
function historyCount(): number {
  try { const v = JSON.parse(localStorage.getItem(HISTORY_KEY) ?? '[]') as unknown; return Array.isArray(v) ? v.length : 0 } catch { return 0 }
}

export function ConsoleSection() {
  const { prefs, savePrefs } = useAuth()
  const [limit, setLimit] = useState(String(prefs.query_limit))
  const lim = useAction()
  const list = useLoad('me-queries', () => me.queries())
  const [hist, setHist] = useState(historyCount)
  const v = Number(limit)
  const limitOk = Number.isInteger(v) && v >= QUERY_LIMIT_MIN && v <= QUERY_LIMIT_MAX
  return (
    <>
      <Card id="console" title="Defaults" intro="Defaults for the Query page.">
        <form className="set-rows" onSubmit={(e) => { e.preventDefault(); if (limitOk) void lim.run('limit', () => savePrefs({ query_limit: v }), 'Saved.') }}>
          <Row label="Default row limit" htmlFor="set-qlimit"
            help={limitOk || !limit ? `Between ${QUERY_LIMIT_MIN} and ${fmtInt(QUERY_LIMIT_MAX)}. The site may set a lower cap.` : <span className="set-warn">Use a whole number from {QUERY_LIMIT_MIN} to {fmtInt(QUERY_LIMIT_MAX)}.</span>}>
            <div className="set-inline">
              <TextInput id="set-qlimit" width="sm" type="number" min={QUERY_LIMIT_MIN} max={QUERY_LIMIT_MAX} step={1} inputMode="numeric"
                invalid={(!limitOk && !!limit) || undefined} value={limit} onChange={(x) => { setLimit(x); lim.clear() }} />
              <Button type="submit" variant="primary" busy={lim.busy === 'limit'} disabled={!limitOk || v === prefs.query_limit}>Save</Button>
            </div>
          </Row>
          <Row label="Query history" help="The queries you ran are listed on the Query page. They are kept in this browser only.">
            <div className="set-inline">
              <span className="set-value">{hist === 0 ? 'Empty' : `${hist} ${hist === 1 ? 'query' : 'queries'}`}</span>
              <ConfirmButton label="Clear history" disabled={hist === 0} question="Clear the history in this browser?" yes="Clear"
                onYes={() => { try { localStorage.removeItem(HISTORY_KEY) } catch { /* nothing kept */ } setHist(0) }} />
            </div>
          </Row>
        </form>
        <Msg ok={lim.ok} bad={lim.bad} />
      </Card>
      <Card id="saved" title="Saved queries" intro={<>Saved with <strong>Save</strong> on the Query page, kept on your account. Up to 200.</>}>
        {list.error ? <ErrorNote error={list.error} onRetry={list.reload} title="Your saved queries could not be loaded." /> : !list.data ? <Loading /> : list.data.length === 0 ? (
          <EmptyNote title="Nothing saved yet" hint="On the Query page, write a query and press Save." action={<Button to="/db/query">Open the Query page</Button>} />
        ) : (
          <ul className="set-list">{list.data.map((q) => <SavedRow key={q.id} q={q} onChange={list.reload} />)}</ul>
        )}
      </Card>
    </>
  )
}

function SavedRow({ q, onChange }: { q: SavedQuery; onChange: () => void }) {
  const [editing, setEditing] = useState(false)
  const [name, setName] = useState(q.name)
  const act = useAction()
  const ok = name.trim().length >= 1 && name.trim().length <= NAME_MAX
  return (
    <li className="set-item">
      <div className="set-item-main">
        {editing ? (
          <form className="set-inline" onSubmit={(e) => { e.preventDefault(); if (ok) void act.run('rename', async () => { await me.updateQuery(q.id, { name: name.trim() }); setEditing(false); onChange() }) }}>
            <TextInput value={name} onChange={setName} maxLength={NAME_MAX} aria-label="New name" autoFocus />
            <Button type="submit" variant="primary" busy={act.busy === 'rename'} disabled={!ok}>Save</Button>
            <Button variant="ghost" onClick={() => { setEditing(false); setName(q.name) }}>Cancel</Button>
          </form>
        ) : <strong>{q.name}</strong>}
        <code className="set-sql">{q.sql.replace(/\s+/g, ' ').slice(0, 160)}</code>
        <span className="hint">Saved {when(q.updated_at ?? q.created_at)}</span>
        <Msg bad={act.bad} />
      </div>
      {!editing && (
        <div className="set-item-tools">
          <Button size="sm" to={`/db/query?saved=${q.id}`}>Open</Button>
          <Button size="sm" onClick={() => setEditing(true)}>Rename</Button>
          <ConfirmButton size="sm" label="Delete" danger question={`Delete “${q.name}”?`} yes="Delete" busy={act.busy === 'del'}
            onYes={() => void act.run('del', async () => { await me.deleteQuery(q.id); onChange() })} />
        </div>
      )}
    </li>
  )
}

// ---------------------------------------------------------------- API tokens
function tokenState(t: ApiToken): { label: string; tone: 'success' | 'neutral' } {
  if (t.revoked) return { label: 'Revoked', tone: 'neutral' }
  if (t.expires_at && new Date(t.expires_at).getTime() < Date.now()) return { label: 'Expired', tone: 'neutral' }
  return { label: 'Active', tone: 'success' }
}

export function TokensSection() {
  const { user } = useAuth()
  const list = useLoad('me-tokens', () => me.tokens())
  const [name, setName] = useState('')
  const [days, setDays] = useState<TokenDays>(30)
  const [fresh, setFresh] = useState<{ token: string; name: string } | null>(null)
  // the new token's box takes the focus (its Copy button); after Done it comes back to the name box
  const nameBox = useRef<HTMLInputElement>(null)
  useFocusBack(!!fresh, nameBox)
  const act = useAction()
  const rev = useAction()
  const role = user?.role ?? 'user'
  const create = (e: FormEvent) => {
    e.preventDefault()
    if (!name.trim()) return
    void act.run('create', async () => {
      const t = await me.createToken({ name: name.trim(), days })
      setFresh({ token: t.token, name: t.name }); setName(''); list.reload()
    })
  }
  const active = (list.data ?? []).filter((t) => tokenState(t).tone === 'success').length
  return (
    <>
      <Card id="tokens" title="Create a token"
        intro={<>A token lets a script or a notebook use the API as you, without your password. {role === 'user'
          ? 'Your tokens can read, like your account.'
          : 'A token can read, and add data if your account may; it can never approve, publish or change settings.'}</>}>
        {fresh ? (
          <ShownOnce label={`Your new token “${fresh.name}”`} value={fresh.token} onDone={() => setFresh(null)} />
        ) : (
          <form className="set-rows" onSubmit={create}>
            <Row label="Name" htmlFor="set-tok-name" help="What it is for, so you can tell your tokens apart.">
              <TextInput id="set-tok-name" ref={nameBox} value={name} onChange={(v) => { setName(v); act.clear() }} maxLength={NAME_MAX} placeholder="e.g. Analysis notebook" />
            </Row>
            <Row label="Expires after" htmlFor="set-tok-days">
              <Select id="set-tok-days" width="auto" value={String(days)} onChange={(v) => setDays(Number(v) as TokenDays)}>
                {TOKEN_DAYS.map((d) => <option key={d} value={d}>{d === 365 ? '1 year' : `${d} days`}</option>)}
              </Select>
            </Row>
            <div className="set-actions">
              <Button type="submit" variant="primary" busy={act.busy === 'create'} disabled={!name.trim() || active >= 20}>{act.busy === 'create' ? 'Creating…' : 'Create token'}</Button>
              {active >= 20 && <span className="hint">You have 20 active tokens, the most allowed. Revoke one first.</span>}
            </div>
          </form>
        )}
        <Msg bad={act.bad} />
      </Card>
      <Card id="token-list" title="Your tokens">
        {list.error ? <ErrorNote error={list.error} onRetry={list.reload} title="Your tokens could not be loaded." /> : !list.data ? <Loading /> : list.data.length === 0 ? (
          <EmptyNote title="You have no tokens yet" hint="Create one above when a script needs to read the data." />
        ) : (
          <ul className="set-list">
            {list.data.map((t) => {
              const st = tokenState(t)
              return (
                <li key={t.id} className={`set-item${st.tone === 'neutral' ? ' is-faded' : ''}`}>
                  <div className="set-item-main">
                    <strong>{t.name}<Badge tone={st.tone}>{st.label}</Badge></strong>
                    <span className="hint"><code>{t.prefix}…</code> · created {when(t.created_at)} · {st.label === 'Expired' ? 'expired' : 'expires'} {when(t.expires_at)} · {t.last_used_at ? `last used ${when(t.last_used_at)}` : 'never used'}</span>
                  </div>
                  {st.tone === 'success' && (
                    <div className="set-item-tools">
                      <ConfirmButton size="sm" label="Revoke" danger question="Revoke it? Scripts using it stop working at once." yes="Revoke" busy={rev.busy === `rev-${t.id}`}
                        onYes={() => void rev.run(`rev-${t.id}`, async () => { await me.revokeToken(t.id); list.reload() }, 'Token revoked.')} />
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        )}
        <Msg ok={rev.ok} bad={rev.bad} />
      </Card>
      <Card id="tokens-how" title="How to use a token">
        <p className="set-intro">Send it in the Authorization header of each request:</p>
        <pre className="set-code">{`curl -H "Authorization: Bearer blca_…" \\\n  ${API_BASE}/db/tables`}</pre>
        <p className="hint">A token cannot open Settings or the admin pages. Keep it secret like a password; if it leaks, revoke it here.</p>
      </Card>
    </>
  )
}

// ---------------------------------------------------------------- Your data
function downloadJson(name: string, data: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.append(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function DataSection() {
  const { user, signOut } = useAuth()
  const profile = useLoad('me-profile-data', () => me.profile())
  const go = useNavigate()
  const exp = useAction()
  const del = useAction()
  const [typed, setTyped] = useState('')
  const [password, setPassword] = useState('')
  const needsPassword = profile.data?.has_password ?? true
  const ready = typed === 'DELETE' && (!needsPassword || password.length > 0)
  const remove = (e: FormEvent) => {
    e.preventDefault()
    if (!ready) return
    void del.run('delete', async () => {
      await me.deleteAccount(needsPassword ? { password, confirm: 'DELETE' } : { confirm: 'DELETE' })
      await signOut()
      go('/', { replace: true })
    })
  }
  return (
    <>
      <Card id="export" title="Download your data" intro="Everything kept about your account: profile, settings, saved queries, token names and dates (never the tokens themselves) and the datasets you sent.">
        <div className="set-actions">
          <Button variant="primary" busy={exp.busy === 'export'}
            onClick={() => void exp.run('export', async () => { downloadJson(`bharatlca-account-${user?.id ?? 'me'}.json`, await me.exportData()) }, 'Downloaded.')}>
            {exp.busy === 'export' ? 'Preparing…' : 'Download (JSON)'}
          </Button>
        </div>
        <Msg ok={exp.ok} bad={exp.bad} />
      </Card>
      <Card id="delete" title="Delete your account" tone="danger"
        intro="Your account, its sign-ins, settings, saved queries and tokens are deleted for good. Data you sent that was published stays in the database, under your name as recorded then.">
        <form className="set-rows" onSubmit={remove}>
          {needsPassword && (
            <Row label="Your password" htmlFor="set-del-pw">
              <TextInput id="set-del-pw" type="password" value={password} onChange={(x) => { setPassword(x); del.clear() }} autoComplete="current-password" />
            </Row>
          )}
          <Row label="Type DELETE to confirm" htmlFor="set-del-typed">
            <TextInput id="set-del-typed" value={typed} onChange={(x) => { setTyped(x); del.clear() }} autoComplete="off" spellCheck={false} />
          </Row>
          <div className="set-actions">
            <Button type="submit" variant="danger-solid" busy={del.busy === 'delete'} disabled={!ready}>{del.busy === 'delete' ? 'Deleting…' : 'Delete my account'}</Button>
          </div>
        </form>
        <Msg bad={del.bad} />
      </Card>
    </>
  )
}
