// Administration sections of the settings page (admins only; the API checks every call, /admin/*): Users & roles,
// Sessions, Sign-in & access, Limits, Site, Account activity and Database. Built from the shared kit (components/).
import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { admin, type AdminSession, type AdminUser, type AuthEvent, type Banner, type MaintenanceAction, type Role, type Setting, type SettingValue } from '../api/account'
import { ROLES, roleName } from '../auth/access'
import { useAuth } from '../auth/useAuth'
import { Badge, Button, Card, Checkbox, ConfirmButton, DataTable, Disclosure, EmptyNote, ErrorNote, Loading, Msg, Popover, RoleBadge, Segmented, Select, Switch, TextArea, TextInput, type Column } from '../components'
import { useAction, useFocusBack, useLoad } from '../hooks'
import { fmtBytes, fmtDate, fmtInt, fmtWhen } from '../lib/format'
import { NAME_MAX } from './prefs'
import { refreshBanner } from './siteStatus'
import { deviceName } from './device'
import { Row, ShownOnce } from './ui'

const when = (iso: string | null | undefined) => (iso ? fmtWhen(iso) : '–')

const ROLE_OPTIONS: { value: Role; label: string; text: string }[] = [
  { value: 'user', label: ROLES.user.short, text: 'can read everything' },
  { value: 'editor', label: ROLES.editor.short, text: 'can read everything and add data for review' },
  { value: 'admin', label: ROLES.admin.short, text: 'can also approve, publish, manage users and change site settings' },
]
const roleWord = (r: string) => roleName(r)

/** Settles the text box a moment after the last key press, so a search does not run on every letter. */
function useSettled(value: string, ms = 300): string {
  const [v, setV] = useState(value)
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t) }, [value, ms])
  return v
}

// ---------------------------------------------------------------- Users & roles
type Secret = { email: string; value: string }
const RESET_NOTE = 'They have been signed out everywhere. Give it to them privately; it is shown only this once.'

export function UsersSection() {
  const { user: self } = useAuth()
  const [q, setQ] = useState('')
  const [role, setRole] = useState('')
  const [status, setStatus] = useState('')
  const query = useSettled(q.trim())
  const list = useLoad(`admin-users-${query}-${role}-${status}`, () => admin.users({ q: query, role, status }))
  const [adding, setAdding] = useState(false)
  // a new account's temporary password, shown at the top next to the form it came from
  const [added, setAdded] = useState<Secret | null>(null)
  // reset passwords, one per account, shown in that account's row: a second reset never hides the first
  const [secrets, setSecrets] = useState<Record<number, Secret>>({})
  // news about an account that may have left the list (added, deleted)
  const [notice, setNotice] = useState<string | null>(null)
  const addBtn = useRef<HTMLButtonElement>(null)
  useFocusBack(!!added, addBtn)
  // the list on screen stays while a new one loads (useLoad keeps the last answer), so each row keeps its own result line
  const rows = list.data
  const reload = list.reload
  const forget = (id: number) => setSecrets(({ [id]: _gone, ...rest }) => rest)
  const ids = new Set((rows ?? []).map((u) => u.id))
  // a reset password whose row is filtered out of the list now: still shown, at the top, until copied
  const away = rows ? Object.entries(secrets).filter(([id]) => !ids.has(Number(id))) : []
  return (
    <Card id="users" title="Accounts" intro="Everyone with an account. Change what each may do, switch an account off, or reset a password. You cannot change your own role or switch yourself off, and the last admin always stays.">
      {added && <ShownOnce label={`Temporary password for ${added.email}`} value={added.value} onDone={() => setAdded(null)}
        note="Give it to them in person or by a private message. It is shown only this once; they can change it in Settings after signing in." />}
      {away.map(([id, sec]) => <ShownOnce key={id} label={`New temporary password for ${sec.email}`} value={sec.value} note={RESET_NOTE} onDone={() => forget(Number(id))} />)}
      <div className="set-toolbar">
        <TextInput type="search" placeholder="Search name or email" aria-label="Search users" value={q} onChange={setQ} />
        <Select width="auto" aria-label="Role" value={role} onChange={setRole}>
          <option value="">Every role</option>
          {ROLE_OPTIONS.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
        </Select>
        <Select width="auto" aria-label="Status" value={status} onChange={setStatus}>
          <option value="">Active and switched off</option>
          <option value="active">Active</option>
          <option value="disabled">Switched off</option>
        </Select>
        <Button ref={addBtn} variant="primary" className="set-toolbar__main" onClick={() => { setNotice(null); setAdding((x) => !x) }} aria-expanded={adding}>{adding ? 'Close' : 'Add user'}</Button>
      </div>
      {adding && <AddUser onDone={(temp, email) => {
        setAdding(false); reload()
        if (temp) { setNotice(null); setAdded({ email, value: temp }) } else setNotice(`${email} can now sign in.`)
      }} />}
      <Msg ok={notice} />
      {list.error ? <ErrorNote error={list.error} onRetry={list.reload} title="The list of users could not be loaded." /> : !rows ? <Loading /> : rows.length === 0 ? (
        <EmptyNote title={query || role || status ? 'No account matches' : 'No accounts yet'} hint={query || role || status ? 'Try another word, or clear the filters.' : undefined} />
      ) : (
        <ul className="set-list">
          {rows.map((u) => <UserRow key={u.id} u={u} self={u.id === self?.id} onChange={reload}
            secret={secrets[u.id] ?? null} onSecret={(temp) => setSecrets((m) => ({ ...m, [u.id]: { email: u.email, value: temp } }))}
            onSecretDone={() => forget(u.id)} onDeleted={(text) => { forget(u.id); setNotice(text); reload() }} />)}
        </ul>
      )}
    </Card>
  )
}

function UserRow({ u, self, onChange, secret, onSecret, onSecretDone, onDeleted }: {
  u: AdminUser; self: boolean; onChange: () => void; secret: Secret | null
  onSecret: (temp: string) => void; onSecretDone: () => void; onDeleted: (text: string) => void
}) {
  // each row has its own result line, so a refusal or a success shows where the admin is looking
  const act = useAction()
  const [wanted, setWanted] = useState<Role | null>(null)
  // the "More" menu closes when an action starts; when a reset password has been copied the focus returns to it
  const more = useRef<HTMLDivElement>(null)
  const hadSecret = useRef(false)
  useEffect(() => {
    if (hadSecret.current && !secret) more.current?.querySelector('button')?.focus()
    hadSecret.current = !!secret
  }, [secret])
  // when the role question closes (Change role or Cancel) its buttons go away: the focus goes back to the row's role
  // menu, once that is usable again, instead of dropping to the top of the page
  const tools = useRef<HTMLDivElement>(null)
  const focusRole = useRef(false)
  useEffect(() => {
    if (!focusRole.current || wanted) return
    const s = tools.current?.querySelector('select')
    if (s && !s.disabled) { s.focus(); focusRole.current = false }
  })
  const name = u.name || u.email
  const busy = act.busy === `u-${u.id}`
  const change = (body: Parameters<typeof admin.updateUser>[1], done: string) =>
    void act.run(`u-${u.id}`, async () => { await admin.updateUser(u.id, body); onChange() }, done)
  return (
    <li className={`set-item set-user${u.disabled ? ' is-faded' : ''}`}>
      <div className="set-item-main">
        <strong>{name}{self && <Badge tone="neutral">You</Badge>}{u.disabled && <Badge tone="danger">Switched off</Badge>}</strong>
        <span className="hint">{u.email} · #{u.id} · {u.provider === 'google' ? 'Google' : 'password'} · {u.sessions ? `${u.sessions} active ${u.sessions === 1 ? 'session' : 'sessions'}` : 'not signed in'} · last sign-in {when(u.last_login_at)}</span>
      </div>
      <div className="set-item-tools" ref={tools}>
        <Select width="auto" aria-label={`Role of ${name}`} value={wanted ?? u.role} disabled={self || busy}
          title={self ? 'You cannot change your own role' : undefined}
          onChange={(r) => { act.clear(); setWanted(r === u.role ? null : (r as Role)) }}>
          {ROLE_OPTIONS.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
        </Select>
        {/* right after the select in the page order, so the next Tab reaches it; shown under the row's buttons.
            Always there (empty when nothing is asked), so the question is read out when it appears. */}
        <div className="set-role-ask" aria-live="polite">
          {wanted && (
            <div className="confirm" role="group" aria-label="Confirm the role change">
              <span>Change {name} from {roleWord(u.role)} to <strong>{roleWord(wanted)}</strong>? They {ROLE_OPTIONS.find((o) => o.value === wanted)?.text}.</span>
              <Button variant="primary" onClick={() => { const r = wanted; focusRole.current = true; setWanted(null); change({ role: r }, `${name} is now ${roleWord(r)}.`) }}>Change role</Button>
              <Button onClick={() => { focusRole.current = true; setWanted(null) }}>Cancel</Button>
            </div>
          )}
        </div>
        {!self && (
          <div ref={more}>
            <Popover label="More" align="right" panelLabel={`More for ${name}`}>
              {(close) => (
                <div className="set-menu">
                  {u.disabled
                    ? <Button disabled={!!act.busy} onClick={() => { close(); change({ disabled: false }, `${name} can sign in again.`) }}>Switch on</Button>
                    : <ConfirmButton label="Switch off" question={`Switch off ${name}? They are signed out at once and cannot sign in until switched on.`} yes="Switch off" danger
                      busy={busy} onYes={() => { close(); change({ disabled: true }, `${name} is switched off.`) }} />}
                  {u.provider !== 'google' && (
                    <ConfirmButton label="Reset password" disabled={!!secret}
                      question={`Give ${name} a new temporary password? They are signed out everywhere.`} yes="Reset"
                      busy={act.busy === `pw-${u.id}`} onYes={() => { close(); void act.run(`pw-${u.id}`, async () => { const r = await admin.resetPassword(u.id); onSecret(r.temp_password) }) }} />
                  )}
                  <ConfirmButton label="Delete" danger question={`Delete ${name}'s account for good?`} yes="Delete"
                    busy={act.busy === `del-${u.id}`} onYes={() => { close(); void act.run(`del-${u.id}`, async () => { await admin.deleteUser(u.id); onDeleted(`${name}'s account is deleted.`) }) }} />
                </div>
              )}
            </Popover>
          </div>
        )}
      </div>
      {(secret || act.ok || act.bad) && (
        <div className="set-item-more">
          {secret && <ShownOnce label={`New temporary password for ${secret.email}`} value={secret.value} note={RESET_NOTE} onDone={onSecretDone} />}
          <Msg ok={act.ok} bad={act.bad} />
        </div>
      )}
    </li>
  )
}

function AddUser({ onDone }: { onDone: (temp: string | null | undefined, email: string) => void }) {
  const { config } = useAuth()
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [role, setRole] = useState<Role>('user')
  const [password, setPassword] = useState('')
  const act = useAction()
  const min = config?.password_min ?? 8
  const nameBad = name.includes('@')
  const pwBad = password !== '' && password.length < min
  const ok = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim()) && name.trim().length > 0 && !nameBad && !pwBad
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!ok) return
    void act.run('add', async () => {
      const r = await admin.addUser({ email: email.trim(), name: name.trim(), role, ...(password ? { password } : {}) })
      onDone(r.temp_password, email.trim())
    })
  }
  return (
    <form className="set-sub set-rows" onSubmit={submit} aria-label="Add a user">
      <Row label="Email" htmlFor="au-email"><TextInput id="au-email" type="email" value={email} onChange={setEmail} autoComplete="off" /></Row>
      <Row label="Name" htmlFor="au-name" help={nameBad ? <span className="set-warn">A name cannot contain @.</span> : 'Shown next to the changes they make.'}>
        <TextInput id="au-name" value={name} onChange={setName} maxLength={NAME_MAX} autoComplete="off" invalid={nameBad || undefined} />
      </Row>
      <Row label="Role" htmlFor="au-role" help={`They ${ROLE_OPTIONS.find((o) => o.value === role)?.text}.`}>
        <Select id="au-role" width="auto" value={role} onChange={(r) => setRole(r as Role)}>
          {ROLE_OPTIONS.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
        </Select>
      </Row>
      <Row label="Password (optional)" htmlFor="au-pw" help={pwBad ? <span className="set-warn">Use at least {min} characters, or leave it empty.</span> : 'Leave empty to get a temporary password to give them.'}>
        <TextInput id="au-pw" type="password" value={password} onChange={setPassword} autoComplete="new-password" invalid={pwBad || undefined} />
      </Row>
      <div className="set-actions"><Button type="submit" variant="primary" busy={act.busy === 'add'} disabled={!ok}>{act.busy === 'add' ? 'Adding…' : 'Add user'}</Button></div>
      <Msg bad={act.bad} />
    </form>
  )
}

// ---------------------------------------------------------------- Sessions
const SESSION_STEP = 15

/** A list that shows its first rows and asks before showing more: a long list never fills the page. */
function SessionList({ rows, act, onEnded }: { rows: AdminSession[]; act: ReturnType<typeof useAction>; onEnded: () => void }) {
  const [shown, setShown] = useState(SESSION_STEP)
  return (
    <>
      <ul className="set-list">
        {rows.slice(0, shown).map((s) => (
          <li key={s.id} className="set-item">
            <div className="set-item-main">
              <strong>{s.user_label ?? 'Guest'} <RoleBadge role={s.role} short />{s.current && <Badge tone="success">This device</Badge>}</strong>
              <span className="hint">{deviceName(s.user_agent)}{s.ip ? ` · ${s.ip}` : ''} · last active {when(s.last_seen_at ?? s.created_at)} · ends {when(s.expires_at)}</span>
            </div>
            <div className="set-item-tools">
              {!s.current && (
                <Button size="sm" variant="ghost" busy={act.busy === s.id} disabled={!!act.busy && act.busy !== s.id}
                  onClick={() => void act.run(s.id, async () => { await admin.endSession(s.id); onEnded() }, 'Signed out.')}>
                  {act.busy === s.id ? 'Signing out…' : 'Sign out'}
                </Button>
              )}
            </div>
          </li>
        ))}
      </ul>
      {rows.length > shown && (
        <div className="set-actions"><Button variant="ghost" onClick={() => setShown(shown + SESSION_STEP)}>Show {Math.min(SESSION_STEP, rows.length - shown)} more of {fmtInt(rows.length - shown)}</Button></div>
      )}
    </>
  )
}

export function SessionsSection() {
  const list = useLoad('admin-sessions', () => admin.sessions())
  const [q, setQ] = useState('')
  const act = useAction()
  const shown = (list.data ?? []).filter((s) => !q.trim() || `${s.user_label ?? 'guest'} ${s.ip ?? ''} ${roleName(s.role)}`.toLowerCase().includes(q.trim().toLowerCase()))
  // people with an account come first; guest visits are many and mostly noise, so they sit in one fold
  const accounts = shown.filter((s) => s.role !== 'guest')
  const guests = shown.filter((s) => s.role === 'guest')
  return (
    <Card id="all-sessions" title="Signed in now" intro="Everyone signed in right now, guests included. Signing someone out ends that session at once; they can sign in again.">
      <div className="set-toolbar">
        <TextInput type="search" placeholder="Filter by name, address or role" aria-label="Filter sessions" value={q} onChange={setQ} />
        {list.data && <span className="hint">{fmtInt(list.data.length)} active</span>}
      </div>
      {list.error ? <ErrorNote error={list.error} onRetry={list.reload} title="The sessions could not be loaded." /> : !list.data ? <Loading /> : shown.length === 0 ? <EmptyNote title={q ? 'No session matches' : 'Nobody is signed in'} /> : (
        <>
          {accounts.length > 0 && <SessionList rows={accounts} act={act} onEnded={list.reload} />}
          {guests.length > 0 && (
            <Disclosure className="set-guests" summary={`${fmtInt(guests.length)} guest ${guests.length === 1 ? 'visit' : 'visits'}`} defaultOpen={accounts.length === 0}>
              <SessionList rows={guests} act={act} onEnded={list.reload} />
            </Disclosure>
          )}
        </>
      )}
      <Msg ok={act.ok} bad={act.bad} />
    </Card>
  )
}

// ---------------------------------------------------------------- site settings (Sign-in & access, Limits)
const CHOICE_WORDS: Record<string, string> = { user: ROLES.user.short, editor: ROLES.editor.short, info: 'Information', warning: 'Warning' }
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b)

function useSettings() {
  const list = useLoad('admin-settings', () => admin.settings())
  return { list, reload: list.reload }
}

/** The settings of one group as a form: change any, then Save (all checked by the server first, stored together).
 *  "Back to default" only marks a setting in the form (sent as null, which removes the stored value); like every
 *  other change it goes live when Save is pressed, and it never touches the other unsaved changes. */
export function SettingsGroup({ group, title, intro }: { group: string; title: string; intro: ReactNode }) {
  const { refreshConfig } = useAuth()
  const { list, reload } = useSettings()
  const [draft, setDraft] = useState<Record<string, SettingValue | null>>({})
  const act = useAction()
  const items = (list.data ?? []).filter((s) => s.group === group)
  const changed = Object.entries(draft).filter(([k, v]) => {
    const s = items.find((x) => x.key === k)
    return v === null ? !!s && !same(s.value, s.default) : !same(s?.value, v)
  })
  const bad = changed.some(([k, v]) => { const s = items.find((x) => x.key === k); return v !== null && s?.type === 'int' && !intOk(s, v) })
  const save = (values: Record<string, SettingValue | null>) => void act.run('save', async () => {
    await admin.saveSettings(values)
    // what was saved leaves the form; anything typed while it was saving stays
    setDraft((d) => Object.fromEntries(Object.entries(d).filter(([k, v]) => !(k in values) || !same(values[k], v))))
    reload(); await refreshConfig().catch(() => {})
  }, 'Saved. Changes reach every part of the site within 30 seconds.')
  const edit = (key: string, v: SettingValue | null) => { act.clear(); setDraft((d) => ({ ...d, [key]: v })) }
  const undo = (key: string) => setDraft(({ [key]: _gone, ...rest }) => rest)
  return (
    <Card id={`set-${group}`} title={title} intro={intro}>
      {list.error ? <ErrorNote error={list.error} onRetry={list.reload} title="The settings could not be loaded." /> : !list.data ? <Loading /> : (
        <form className="set-rows" onSubmit={(e) => { e.preventDefault(); if (changed.length && !bad) save(Object.fromEntries(changed)) }}>
          {items.map((s) => {
            const resetting = s.key in draft && draft[s.key] === null
            return (
              <SettingRow key={s.key} s={s} value={s.key in draft ? draft[s.key] ?? s.default : s.value} resetting={resetting}
                onChange={(v) => edit(s.key, v)} onReset={() => edit(s.key, null)} onKeep={() => undo(s.key)} />
            )
          })}
          <div className="set-actions">
            <Button type="submit" variant="primary" busy={act.busy === 'save'} disabled={!changed.length || bad}>{act.busy === 'save' ? 'Saving…' : changed.length ? `Save ${changed.length} ${changed.length === 1 ? 'change' : 'changes'}` : 'Save'}</Button>
            {changed.length > 0 && <Button variant="ghost" onClick={() => { act.clear(); setDraft({}) }}>Undo changes</Button>}
          </div>
        </form>
      )}
      <Msg ok={act.ok} bad={act.bad} />
    </Card>
  )
}

const intOk = (s: Setting, v: unknown) => typeof v === 'number' && Number.isInteger(v) && (s.min == null || v >= s.min) && (s.max == null || v <= s.max)
const shownValue = (v: unknown) => (typeof v === 'boolean' ? (v ? 'on' : 'off') : typeof v === 'number' ? fmtInt(v) : typeof v === 'string' ? (CHOICE_WORDS[v] ?? v) : '')

function SettingRow({ s, value, resetting, onChange, onReset, onKeep }: {
  s: Setting; value: SettingValue; resetting: boolean; onChange: (v: SettingValue) => void; onReset: () => void; onKeep: () => void
}) {
  const id = `st-${s.key.replace(/\W/g, '-')}`
  const isDefault = same(s.value, s.default)
  const invalid = s.type === 'int' && !intOk(s, value)
  const help = (
    <>
      {s.help}
      {s.type === 'int' && s.min != null && <> From {fmtInt(s.min)} to {fmtInt(s.max ?? 0)}.</>}
      {' '}<span className="set-meta">Default: {shownValue(s.default)}.{s.updated_at && !isDefault ? ` Changed ${when(s.updated_at)}${s.updated_by_label ? ` by ${s.updated_by_label}` : ''}.` : ''}</span>
      {resetting ? <> <span className="set-meta">Goes back to the default when you save.</span> <button type="button" className="link" onClick={onKeep}>Keep the current value</button></>
        : !isDefault && <> <button type="button" className="link" onClick={onReset}>Back to default</button></>}
      {invalid && <span className="set-warn"> Use a whole number from {fmtInt(s.min ?? 0)} to {fmtInt(s.max ?? 0)}.</span>}
    </>
  )
  return (
    <Row label={s.label} htmlFor={s.type === 'bool' ? undefined : id} help={help}>
      {s.type === 'bool' ? <Switch id={id} label={s.label} checked={!!value} onChange={onChange} />
        : s.type === 'int' ? <TextInput id={id} width="sm" type="number" inputMode="numeric" min={s.min ?? undefined} max={s.max ?? undefined} step={1}
          invalid={invalid || undefined}
          value={typeof value === 'number' && Number.isFinite(value) ? String(value) : ''} onChange={(x) => onChange(x === '' ? Number.NaN : Number(x))} />
          : <Select id={id} width="auto" value={String(value)} onChange={onChange}>
            {(s.choices ?? []).map((c) => <option key={c} value={c}>{CHOICE_WORDS[c] ?? c}</option>)}
          </Select>}
    </Row>
  )
}

// ---------------------------------------------------------------- Site: banner and read-only maintenance
export function SiteSection() {
  const { refreshConfig } = useAuth()
  const { list, reload } = useSettings()
  const bannerSetting = list.data?.find((s) => s.key === 'site.banner')
  const ro = list.data?.find((s) => s.key === 'site.read_only')
  // the form shows the stored banner until it is edited; from then on it shows the draft, whatever a reload brings
  // (the read-only switch below reloads the settings). Worked out while rendering, not in an effect, so there is no
  // moment in which the form is on screen but not yet tied to the stored value: an edit made then used to be
  // replaced by the stored text when the effect ran late.
  const storedBanner = (bannerSetting?.value as Banner | undefined) ?? null
  const [banner, setBanner] = useState<Banner | null>(null)
  // a saved draft becomes the stored value: follow the store again once it says the same
  if (banner !== null && storedBanner !== null && same(banner, storedBanner)) setBanner(null)
  const [askRo, setAskRo] = useState(false)
  const act = useAction()
  const roAct = useAction()
  const max = bannerSetting?.max_length ?? 280
  const b = banner ?? storedBanner ?? { on: false, text: '', tone: 'info' as const }
  const changed = !!bannerSetting && !same(bannerSetting.value, b)
  const ok = b.text.length <= max && (!b.on || b.text.trim().length > 0)
  const saveBanner = (e: FormEvent) => {
    e.preventDefault()
    if (!changed || !ok) return
    const sent = { ...b, text: b.text.trim() }
    void act.run('banner', async () => { await admin.saveSettings({ 'site.banner': sent }); setBanner(sent); reload(); refreshBanner() },
      b.on ? 'Saved. The banner now shows on every page.' : 'Saved. The banner is hidden.')
  }
  const setReadOnly = (on: boolean) => void roAct.run('ro', async () => { await admin.saveSettings({ 'site.read_only': on }); setAskRo(false); reload(); await refreshConfig().catch(() => {}) },
    on ? 'Read-only maintenance is on.' : 'Read-only maintenance is off. Everyone can work as usual.')
  return (
    <>
      <Card id="banner" title="Site banner" intro="A short message at the top of every page, for everyone, signed in or not. For example, planned maintenance.">
        {list.error ? <ErrorNote error={list.error} onRetry={list.reload} title="The settings could not be loaded." /> : !list.data ? <Loading /> : (
          <form className="set-rows" onSubmit={saveBanner}>
            <Row label="Show the banner"><Switch label="Show the banner" checked={b.on} onChange={(on) => setBanner({ ...b, on })} /></Row>
            <Row label="Message" htmlFor="st-banner-text" quietHelp help={<span className={b.text.length > max ? 'set-warn' : undefined}>{b.text.length} of {max} characters.{b.on && !b.text.trim() ? ' Write a message to show it.' : ''}</span>}>
              <TextArea id="st-banner-text" rows={2} invalid={b.text.length > max || undefined} value={b.text} onChange={(text) => setBanner({ ...b, text })} placeholder="e.g. The database will be read-only on Saturday from 10:00 to 12:00 IST." />
            </Row>
            <Row label="Tone">
              <Segmented<'info' | 'warning'> label="Tone" value={b.tone} options={[{ value: 'info', label: 'Information' }, { value: 'warning', label: 'Warning' }]} onChange={(tone) => setBanner({ ...b, tone })} />
            </Row>
            {b.text.trim() && (
              <div className="set-preview" aria-label="Preview">
                <span className="hint">Preview</span>
                <div className={`site-banner ${b.tone === 'warning' ? 'warn' : 'info'}`}><span className="site-banner-dot" aria-hidden="true" /><p>{b.text}</p></div>
              </div>
            )}
            <div className="set-actions">
              <Button type="submit" variant="primary" busy={act.busy === 'banner'} disabled={!changed || !ok}>{act.busy === 'banner' ? 'Saving…' : 'Save banner'}</Button>
            </div>
          </form>
        )}
        <Msg ok={act.ok} bad={act.bad} />
      </Card>

      <Card id="maintenance" title="Read-only maintenance" tone={ro?.value ? 'danger' : undefined}
        intro="While it is on, nobody except admins can add or change data: Add data, checks and the supplier vault answer “The database is in read-only maintenance. Try again later.” Reading, searching, queries and the calculator keep working.">
        {!ro ? (list.error ? null : <Loading />) : (
          <>
            <Row label="Read-only maintenance" help={ro.value ? 'On now. Editors cannot add data until you switch it off.' : 'Off. Everyone can work as usual.'}>
              <Switch label="Read-only maintenance" checked={!!ro.value} disabled={roAct.busy === 'ro'} onChange={(on) => (on ? setAskRo(true) : setReadOnly(false))} />
            </Row>
            {askRo && (
              <div className="confirm set-confirm-wide" role="group" aria-label="Confirm read-only maintenance">
                <span><strong>Switch on read-only maintenance?</strong> Editors are stopped mid-task until you switch it off. Tell them first, for example with the banner above.</span>
                <Button variant="danger-solid" onClick={() => setReadOnly(true)}>Switch on</Button>
                <Button onClick={() => setAskRo(false)}>Cancel</Button>
              </div>
            )}
          </>
        )}
        <Msg ok={roAct.ok} bad={roAct.bad} />
      </Card>
    </>
  )
}

// ---------------------------------------------------------------- Account activity
const ACTION_WORDS: Record<string, string> = {
  'sign_in.ok': 'Signed in', 'sign_in.failed': 'Sign-in failed', sign_out: 'Signed out', 'account.registered': 'Account created',
  'password.changed': 'Password changed', 'password.reset': 'Password reset by an admin', 'role.changed': 'Role changed',
  'user.created': 'Account added by an admin', 'user.updated': 'Account changed', 'user.disabled': 'Account switched off',
  'user.enabled': 'Account switched on', 'user.deleted': 'Account deleted', 'session.revoked': 'Signed out by request',
  'token.created': 'API token created', 'token.revoked': 'API token revoked', 'setting.changed': 'Site setting changed', maintenance: 'Maintenance',
  'data.exported': 'Table downloaded',
}
const PAGE = 50

/** The names of the site settings as the Sign-in & access, Limits and Site sections show them (api/settings.py). */
const SETTING_WORDS: Record<string, string> = {
  'access.sign_up': 'Allow new accounts', 'access.guest': 'Allow guest access', 'access.default_role': 'Role of new accounts',
  'access.password_min': 'Shortest password', 'access.session_days': 'Stay signed in (days)', 'access.guest_hours': 'Guest visit length (hours)',
  'console.max_rows': 'Query console: most rows', 'console.timeout_s': 'Query console: time limit (seconds)',
  'limits.query_per_min': 'Queries per minute', 'limits.db_per_min': 'Database requests per minute', 'limits.calc_per_min': 'Calculations per minute',
  'site.banner': 'Site banner', 'site.read_only': 'Read-only maintenance',
}
const MAINTENANCE_WORDS: Record<string, string> = {
  'refresh-engine': 'Reload the calculator data', 'clear-showcase': 'Refresh the landing page figures', 'expire-sessions': 'Remove ended sessions',
  'prune-log': 'Remove old log entries', 'update-statistics': 'Update statistics',
}
const isObj = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)
const count = (n: unknown, one: string, many: string) => (typeof n === 'number' ? `${fmtInt(n)} ${n === 1 ? one : many}` : null)

/** A value in plain words: on/off, numbers grouped, role and tone words, a banner as its text; never JSON. */
function plain(v: unknown): string {
  if (v === null || v === undefined) return 'the default'
  if (typeof v === 'boolean') return v ? 'on' : 'off'
  if (typeof v === 'number') return fmtInt(v)
  if (typeof v === 'string') return CHOICE_WORDS[v] ?? (ROLE_OPTIONS.some((o) => o.value === v) ? roleWord(v) : `“${v}”`)
  if (Array.isArray(v)) return v.map(plain).join(', ')
  if (isObj(v) && 'on' in v && 'text' in v) {
    const text = typeof v.text === 'string' && v.text.trim() ? ` “${v.text.length > 80 ? `${v.text.slice(0, 80)}…` : v.text}”` : ''
    return `${v.on ? 'shown' : 'hidden'}${v.tone ? `, ${CHOICE_WORDS[String(v.tone)] ?? String(v.tone)}` : ''}${text}`
  }
  if (isObj(v)) return Object.entries(v).map(([k, x]) => `${k.replace(/_/g, ' ')} ${plain(x)}`).join(', ')
  return String(v)
}

/** What an event's details mean, in a sentence fragment per known action; other details as "name: value". */
function detailText(action: string, d: Record<string, unknown> | null): string {
  if (!d) return ''
  const by = d.by === 'self' ? 'by themselves' : null
  const how = (m: unknown) => (m === 'google' ? 'with Google' : m === 'password' ? 'with email and password' : null)
  const parts: (string | null)[] = (() => {
    switch (action) {
      case 'setting.changed': return [`${SETTING_WORDS[String(d.key)] ?? 'A setting'}: from ${plain(d.old)} to ${plain(d.new)}`]
      case 'role.changed': return [`from ${roleWord(String(d.old))} to ${roleWord(String(d.new))}`]
      case 'user.created': return [d.role ? `as ${roleWord(String(d.role))}` : null, d.temporary ? 'with a temporary password' : null, d.how === 'create-admin' ? 'from the command line' : null]
      case 'account.registered': return [how(d.provider), d.role ? `as ${roleWord(String(d.role))}` : null]
      case 'user.deleted': return [by, d.role ? `was ${roleWord(String(d.role))}` : null]
      case 'user.updated': return [isObj(d.name) ? `name from ${plain(d.name.old)} to ${plain(d.name.new)}` : null, by]
      case 'user.disabled': case 'password.reset':
        return [count(d.sessions_ended, 'session ended', 'sessions ended'), count(d.tokens_revoked, 'token revoked', 'tokens revoked')]
      case 'password.changed': return [d.first_password ? 'first password set' : null, count(d.other_sessions_ended, 'other device signed out', 'other devices signed out')]
      case 'session.revoked': return [d.others ? count(d.count, 'other device', 'other devices') : d.this_device ? 'this device' : 'one device', by]
      case 'token.created': return [typeof d.name === 'string' ? `“${d.name}”` : null, typeof d.prefix === 'string' ? `starts ${d.prefix}…` : null, count(d.days, 'day', 'days')]
      case 'token.revoked': return [typeof d.name === 'string' ? `“${d.name}”` : null, typeof d.prefix === 'string' ? `starts ${d.prefix}…` : null, by]
      case 'sign_in.ok': return [how(d.method)]
      case 'sign_in.failed': return [how(d.method), d.reason === 'switched off' ? 'the account is switched off' : null]
      case 'maintenance': return [MAINTENANCE_WORDS[String(d.action)] ?? null, count(d.removed, 'removed', 'removed'), count(d.sessions_removed, 'ended session removed', 'ended sessions removed')]
      case 'data.exported': return [typeof d.table === 'string' ? `table ${d.table}` : null, d.truncated ? 'first 200,000 rows only' : null]
      default: return Object.entries(d).map(([k, v]) => `${k.replace(/_/g, ' ')}: ${plain(v)}`)
    }
  })()
  const text = parts.filter(Boolean).join(' · ')
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : ''
}

export function ActivitySection() {
  const [action, setAction] = useState('')
  const [q, setQ] = useState('')
  const [offset, setOffset] = useState(0)
  // most of the log is people signing in; those lines are left out until asked for
  const [signIns, setSignIns] = useState(false)
  const query = useSettled(q.trim())
  // sign-ins are left out by the server, so every page is full and the count is right
  const exclude = !signIns && !action.startsWith('sign_in') ? 'sign_in.ok' : undefined
  const filters = `${action}|${query}|${exclude ?? ''}`
  const [seen, setSeen] = useState(filters)
  if (seen !== filters) { setSeen(filters); setOffset(0) }
  const page = useLoad(`admin-events-${filters}-${offset}`, () => admin.events({ action, q: query, limit: PAGE, offset, exclude }))
  const total = page.data?.total ?? 0
  const rows = page.data?.rows ?? []
  // one heading per day, then one line per event
  const days: { day: string; rows: AuthEvent[] }[] = []
  for (const e of rows) {
    const day = fmtDate(e.at)
    const last = days[days.length - 1]
    if (last?.day === day) last.rows.push(e)
    else days.push({ day, rows: [e] })
  }
  return (
    <Card id="activity" title="Recent activity" intro="Sign-ins, account changes, API tokens and site settings. Only admins see this. Passwords and tokens are never recorded. Changes to the data itself are on the public Data changes page.">
      <div className="set-toolbar">
        <Select width="auto" aria-label="What happened" value={action} onChange={setAction}>
          <option value="">Everything</option>
          {Object.entries(ACTION_WORDS).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
        </Select>
        <TextInput type="search" placeholder="Search who or what" aria-label="Search the activity log" value={q} onChange={setQ} />
        <Checkbox checked={signIns} onChange={setSignIns} label="Include sign-ins" />
      </div>
      {page.error ? <ErrorNote error={page.error} onRetry={page.reload} title="The activity log could not be loaded." /> : !page.data ? <Loading /> : rows.length === 0 ? (
        <EmptyNote title={action || query ? 'Nothing recorded that matches' : 'Nothing recorded yet'} hint={exclude ? 'Sign-ins are left out. Tick “Include sign-ins” to see them.' : undefined} />
      ) : (
        <>
          <ul className="set-list set-log">
            {days.flatMap((d) => [
              <li key={`day-${d.day}`} className="set-day"><h3>{d.day}</h3></li>,
              ...d.rows.map((e) => <EventRow key={e.id} e={e} />),
            ])}
          </ul>
          <div className="set-pager">
            <span className="hint">{fmtInt(offset + 1)}–{fmtInt(Math.min(total, offset + rows.length))} of {fmtInt(total)}{exclude ? ' · sign-ins left out' : ''}</span>
            <Button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Newer</Button>
            <Button disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>Older</Button>
          </div>
        </>
      )}
    </Card>
  )
}

const timeOf = (iso: string) => { const w = fmtWhen(iso); const i = w.lastIndexOf(', '); return i >= 0 ? w.slice(i + 2) : w }

function EventRow({ e }: { e: AuthEvent }) {
  const failed = e.action === 'sign_in.failed'
  const detail = detailText(e.action, e.detail)
  return (
    <li className={`set-item${failed ? ' is-bad' : ''}`}>
      <div className="set-item-main">
        <span><strong>{ACTION_WORDS[e.action] ?? 'Other activity'}</strong>{e.target ? <> · <span className="set-target">{e.target}</span></> : null}</span>
        <span className="hint">{timeOf(e.at)} · by {e.actor_label ?? 'someone not signed in'}{e.ip ? ` · ${e.ip}` : ''}</span>
        {detail && <span className="hint">{detail}</span>}
      </div>
    </li>
  )
}

// ---------------------------------------------------------------- Database
const MAINTENANCE: { action: MaintenanceAction; label: string; text: string; question: string }[] = [
  { action: 'refresh-engine', label: 'Reload the calculator data', text: 'The calculator keeps the published data in memory. Reload it after a release or a manual fix.', question: 'Reload the calculator data now? The next calculation takes a little longer.' },
  { action: 'clear-showcase', label: 'Refresh the landing page figures', text: 'The public landing page keeps its counts for a short while. Clear them to show the latest at once.', question: 'Clear the landing page figures now?' },
  { action: 'expire-sessions', label: 'Remove ended sessions', text: 'Sessions that have run out are kept until cleared. Nobody is signed out by this.', question: 'Remove every ended session now?' },
  { action: 'prune-log', label: 'Remove old log entries', text: 'Account activity older than 180 days is removed, with ended sessions. Newer entries stay.', question: 'Remove activity older than 180 days now?' },
  { action: 'update-statistics', label: 'Update statistics', text: 'Refreshes the row counts on this page and helps searches pick a quick route. Nothing is changed.', question: 'Update the statistics now? It can take a minute on a large database.' },
]

type DbTableInfo = NonNullable<Awaited<ReturnType<typeof admin.database>>['tables']>[number]
const TABLE_COLUMNS: Column<DbTableInfo>[] = [
  { key: 'name', header: 'Table', rowHeader: true, render: (t) => <code>{t.schema === 'public' ? t.name : `${t.schema}.${t.name}`}</code> },
  { key: 'rows', header: 'Rows (about)', numeric: true, render: (t) => (t.rows_estimate == null ? '–' : fmtInt(Math.max(0, t.rows_estimate))) },
  { key: 'size', header: 'Size', numeric: true, nowrap: true, render: (t) => fmtBytes(t.size_bytes) },
  { key: 'csv', header: 'Download', render: (t) => (t.schema === 'public' ? <a href={admin.exportUrl(t.name)} download>CSV</a> : <span className="hint">accounts, kept private</span>) },
]

export function DatabaseSection() {
  const info = useLoad('admin-db', () => admin.database())
  const act = useAction()
  const d = info.data
  const tables = useMemo(() => [...(d?.tables ?? [])].sort((a, b) => b.size_bytes - a.size_bytes), [d])
  const conns = d?.connections
  const connText = typeof conns === 'number' ? fmtInt(conns) : conns && typeof conns === 'object'
    ? `${fmtInt(conns.total)} open${conns.max ? ` of ${fmtInt(conns.max)}` : ''} · ${fmtInt(conns.active)} busy` : '–'
  return (
    <>
      <Card id="database" title="Overview" intro="The database behind the site. Only admins see this; the Query page never can.">
        {info.error ? <ErrorNote error={info.error} onRetry={info.reload} title="The database details could not be loaded." /> : !d ? <Loading /> : (
          <>
            <dl className="set-facts">
              <div><dt>PostgreSQL</dt><dd title={d.postgres_version}>{d.postgres_version.split(' (')[0].replace(/^PostgreSQL\s+/, '')}</dd></div>
              <div><dt>Size on disk</dt><dd>{fmtBytes(d.database_size_bytes)}</dd></div>
              <div><dt>Connections</dt><dd>{connText}</dd></div>
              <div><dt>Release</dt><dd>{d.release?.version ?? '–'}</dd></div>
              {d.release?.doi && <div><dt>DOI</dt><dd>{d.release.doi}</dd></div>}
              {d.release?.data_hash && <div><dt>Data fingerprint</dt><dd><code title={d.release.data_hash}>{d.release.data_hash.slice(0, 16)}…</code></dd></div>}
              {d.reader_logins && typeof d.reader_logins.public === 'boolean' && <div><dt>Read-only login</dt><dd>{d.reader_logins.public ? 'in use' : 'not set up'}</dd></div>}
            </dl>
            <Disclosure className="set-more" summary={`Migrations applied (${d.migrations_applied.length})`}>
              <ul>{d.migrations_applied.map((m) => <li key={m}><code>{m}</code></li>)}</ul>
            </Disclosure>
            <h3 className="set-h3">Tables</h3>
            <DataTable className="set-table" columns={TABLE_COLUMNS} rows={tables} caption="Tables, their size and a CSV download" rowKey={(t) => `${t.schema}.${t.name}`} />
            <p className="hint">CSV downloads include rows the public cannot see yet (pending and rejected submissions), up to 200,000 rows.</p>
          </>
        )}
      </Card>
      <Card id="maintenance-actions" title="Maintenance" intro="Safe housekeeping. Each asks once more before it runs.">
        <ul className="set-list">
          {MAINTENANCE.map((m) => (
            <li key={m.action} className="set-item">
              <div className="set-item-main"><strong>{m.label}</strong><span className="hint">{m.text}</span></div>
              <div className="set-item-tools">
                <ConfirmButton label="Run" question={m.question} yes="Run now" busy={act.busy === m.action}
                  onYes={() => void act.run(m.action, async () => { const r = await admin.maintenance(m.action); info.reload(); return r },
                    (r) => `${m.label}: done.${r?.detail ? ` ${r.detail}` : ''}`)} />
              </div>
            </li>
          ))}
        </ul>
        <Msg ok={act.ok} bad={act.bad} />
      </Card>
    </>
  )
}
