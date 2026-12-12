# The shared kit

Every screen of BharatLCA is built from the pieces in this folder, the hooks in `../hooks`, and the helpers in
`../lib`. A screen's own stylesheet holds layout only (grids, widths, what sits where). Colours, sizes, controls,
states and the top bar come from here, so the database, the calculator, the docs, settings, the landing page and
sign-in look and behave like one product.

```ts
import { Button, Card, DataTable, ErrorNote, Field, Loading, PageShell, TextInput } from '../components'
import { useAction, useLoad, useTitle } from '../hooks'
import { fmtInt, fmtUnit, fmtWhen } from '../lib/format'
import { plainError, problem } from '../lib/errors'
```

Contents: [Rules](#rules) · [Styles](#styles) · [Frame](#frame) · [Controls](#controls) · [Content](#content) ·
[States](#states) · [Hooks](#hooks) · [lib](#lib) · [Class names](#class-names) · [Old names](#old-names) ·
[Checks](#checks)

## Rules

1. **Build from the kit.** No area writes its own button, input, table, message, spinner, popover or top bar. If a
   piece is missing, add it here (with a test and a line in this file), not in the area.
2. **Colours live in `styles/tokens.css` and nowhere else.** No `#hex`, `rgb()` or `hsl()` in any other stylesheet
   or in TypeScript. Charts get their colours from `useChartTheme()`.
3. **Three breakpoints, all `max-width`:** `600px` (phone), `860px` (tablet: side lists and top-bar links fold away),
   `1180px` (right rails hide). CSS cannot read a variable inside `@media`, so they are written as numbers.
4. **Sizes, gaps, radii, shadows and layers are tokens** (`--fs-*`, `--s-*`, `--r-*`, `--shadow-*`, `--z-*`). An
   area stylesheet may use raw numbers only for its own layout grid.
5. **Every page** renders `<SkipLink />`, `<AppTopBar />` and one `<main id="main" tabIndex={-1}>`, has exactly one
   `<h1>`, and names its tab with `useTitle` (or `PageShell`, which does it for you).
6. **Loading, failed and empty are three different things.** `Loading` while waiting, `ErrorNote` when the request
   failed (with "Try again"), `EmptyNote` when it worked and there is nothing. A failed load must never look like an
   empty list.
7. **Numbers, dates and units go through `lib/format.ts`**; failures through `lib/errors.ts`. No `toLocaleString`,
   `toFixed` or `e.message` on a screen.
8. **No `window.confirm` / `alert`.** Use `ConfirmButton`.
9. **Load data with `useLoad`**, run a save/delete with `useAction`. Do not write `useEffect` + `fetch` + `setState`
   by hand: that is how late answers overwrite newer ones.
10. **Anything a finger presses is at least 40px high at 600px and under.** The kit's controls do this themselves.
    A link that stands alone in a table cell gets a 40px hit area by itself; elsewhere (a list of links, a link in a
    pill) add `hit-pad`, which pads the hit area without moving anything.

## Styles

`main.tsx` loads them once, in this order; area stylesheets load after, with their area's code.

| File | Holds |
| --- | --- |
| `styles/tokens.css` | Variables only: every colour, type size, gap, radius, shadow, layer and layout width. Light on `:root`, dark on `:root[data-theme="dark"]` and again inside `@media (prefers-color-scheme: dark)` for "same as this device" (the two dark blocks must stay identical; the check compares them), and the night skin on `.skin-night`. |
| `styles/base.css` | The page itself, the one focus ring, the one reduced-motion rule, keyframes (`rise`, `fade-in`, `spin`), helpers (`.sr-only`, `.text-muted`, `.nowrap`, `.num`, `.stack`, `.cluster`, `.is-stale`, `.enter`, `.skip-link`). |
| `styles/components.css` | The classes of every kit piece (listed under [Class names](#class-names)) and the site banner. |
| `styles/print.css` | One print sheet for every screen: chrome hidden, light colours forced, tables unrolled. |

**Two skins, one set of names.** The app skin (default) is calm, light or dark, green accent: database, calculator,
docs, settings, state pages. The night skin is the dark ink-blue, saffron and teal look of the landing and sign-in
pages: put `className="skin-night"` on the page wrapper and every kit piece inside follows; it is always dark and
shows no theme switch.

Tokens you will use most:

- colour: `--bg --surface --surface-2 --text --text-muted --line --line-soft --accent --accent-ink --accent-soft --focus`
- status: `--danger --danger-soft --success --success-soft --warning --warning-soft --info --info-soft`
- data: `--series-1..4` (fixed order, blue first) `--chart-rest --chart-grid --ramp-1..7`; code: `--str --num --key --sql-*`
- night extras: `--accent-2 --teal --grad-brand --night-bg --glow-accent`
- type: `--fs-2xs --fs-xs --fs-sm --fs-md --fs-lg --fs-xl --fs-2xl --fs-3xl --fs-display`, `--lh-ui --lh-read --lh-head`, `--fw-regular/medium/semibold/bold`, `--font-sans --font-mono`
- space: `--s-1` 4px, `--s-2` 8, `--s-3` 12, `--s-4` 16, `--s-5` 24, `--s-6` 32, `--s-7` 48, `--s-8` 64
- shape: `--r-xs --r-sm --r-md --r-lg --r-pill`; control heights `--h-sm` 30, `--h-md` 36, `--h-lg` 44, `--h-tap` 40
- depth and motion: `--shadow-1 --shadow-2 --shadow-pop`, `--t-fast --t-base --t-slow --ease`, `--z-behind --z-raised` (inside one box), `--z-sticky --z-pop --z-modal --z-toast`
- layout: `--top-h` 56px, `--side-w`, `--page-w` 1200px, `--page-w-wide` 1600px, `--read-w` 76ch, `--gutter`
- `--top-offset`: set on `<html>` by `AppTopBar` to its real height (bar plus site banner). Sticky things under the
  bar use `top: var(--top-offset, var(--top-h))`.

## Frame

### AppTopBar

The one top bar. Landing, sign-in, database, calculator, docs and settings all render this component.

```tsx
<AppTopBar area="Database"><TopSearch /></AppTopBar>      // database: its search box in the middle slot
<AppTopBar area="Calculator" />
<AppTopBar skin="night" overlay />                         // landing: clear over the hero until the page scrolls
<AppTopBar skin="night" />                                 // sign-in
```

| Prop | |
| --- | --- |
| `area` | `'Database' \| 'Calculator' \| 'Docs' \| 'Settings' \| null`: shown after the brand. |
| `skin` | `'app'` (default) or `'night'` (no theme switch). |
| `overlay` | lies over the top of the page, clear until scrolled; publishes no `--top-offset`. |
| `children` | the middle slot (hidden at 860px and under). |

It always shows Home, Database, Calculator, Docs in that order with the current one marked (`aria-current="page"`);
then the theme switch (app skin), the settings gear and account menu when signed in, or "Sign in" (which comes back
to the page the person was on). At 860px and under the links fold into a menu button and a sheet. The site banner an
admin set renders under it on every surface. An area's own pages never go in this bar: they go in `AppSide`.

### AppSide

The list on the left of an area (Database, Calculator, Settings, Docs). At 860px and under it folds into one
full-width "Go to" button naming the current page; pressing it opens the same groups and links in the kit's popover
panel (`.popover__panel` with `.menu` / `.menu__item`), scrolling inside itself when the list is long. It moves only on
an explicit choice (a click, Enter on a link): opening it and the arrow keys (also Home, End) never change the page, so
it meets WCAG 3.2.2 where a native `<select>` did not (Chrome and Edge on Windows change a closed select on each arrow
press). The focus goes to the current link on opening; Escape or a press outside closes it and the focus returns to the
button; Tab past the last link closes it and goes on; choosing a link closes it (the new page takes the focus).

```tsx
<AppSide label="Calculator pages" foot={<DataLine />} groups={[
  { title: 'Calculator', items: [{ to: '/tools', label: 'Assess', end: true }, { to: '/tools/compare', label: 'Compare' }] },
  { title: 'Tables', items: [{ to: '/db/t/process', label: 'process', count: 49 }, { to: '/db/t/release', label: 'release', count: 0, quiet: true }] },
]} />
```

`SideGroup`: `title` (required: every group has one, the first included, in every area), `items`.
`SideItem`: `to`, `label`, `end?` (current only on exactly this address), `count?`, `quiet?` (greyed, still a link),
`title?`. Props: `label` (names the list), `groups`, `top?` (a small slot above the groups on wide screens, hidden at
860px and under: the docs' "Filter pages" box), `foot?`, `menuLabel?` (the button's words when no item is current, and
the start of its name: "Go to: Compare"; default "Go to"), `className?`.

### The frame of an area

```tsx
<div className="app-frame">
  <SkipLink />
  <AppTopBar area="Calculator" />
  <div className="app-body">
    <AppSide label="Calculator pages" groups={groups} />
    <main id={MAIN_ID} tabIndex={-1} className="app-main">
      <ErrorBoundary resetKey={pathname}>
        <Suspense fallback={<Loading page label="Opening the page" />}><Outlet /></Suspense>
      </ErrorBoundary>
    </main>
  </div>
</div>
```

`.app-frame` also paints the one canvas behind every app area (soft colour fields and a dot grid from the `--blob-*`
and `--grid-dot` tokens, fixed to the window so it fills it on a page of any length). An area adds no backdrop of
its own; the database frame is `className="app-frame db-app"`. Landing and sign-in keep the night skin.

`tools/ToolsLayout.tsx` is the worked example. `MAIN_ID` (`'main'`) comes from `../hooks`.

### PageShell

The body of a page: its one `<h1>`, intro, actions, then the content at a set width. Sets the tab title.

```tsx
<PageShell title="Compare" intro="Two vehicles, side by side." actions={<Button onClick={reset}>Reset</Button>} width="wide">
  ...
</PageShell>
```

Props: `title`, `tabTitle?`, `intro?`, `actions?`, `crumbs?`, `width?: 'narrow' | 'default' | 'wide'` (860 / 1200 /
1600px), `align?: 'start' | 'centre'` (default `start`: every page shares one left edge, hard against the side list),
`className?`. Every page of the database, the calculator, the docs and settings starts with it.

### SkipLink, Brand

`<SkipLink />` is the first thing in every page wrapper; it moves the focus to `#main`.
`<Brand area="Docs" />` is the mark and the name, linking home; `to={null}` makes it plain text.
`<BrandMark size={28} />` is the mark alone.

## Controls

### Button, IconButton

```tsx
<Button variant="primary" onClick={save} busy={busy === 'save'}>Save</Button>
<Button to="/db/add">Add data</Button>                       // a link inside the app, same look
<Button href={api.url('/export/csv')} download>Download CSV</Button>
<Button variant="danger" size="sm">Remove</Button>
<IconButton label="Close" icon={icons.CLOSE_PATH} onClick={close} />
```

`variant`: `secondary` (default, bordered), `primary` (one per view), `ghost`, `danger`, `danger-solid`.
`size`: `sm` 30px, `md` 36px (default), `lg` 44px. `busy` shows a spinner, keeps the focus and ignores presses.
`block` fills the width. `iconStart` puts a node before the words. `type` is `"button"` unless you say `"submit"`.
`IconButton` needs `label` (its accessible name and tooltip); `icon` is a path from `icons` or any node; `to` makes
it a link. For an element that cannot be a `<Button>` (a `<summary>`, a file `<label>`) use `buttonClass({ variant, size })`.

### Field, TextInput, TextArea, Select, Checkbox, Switch

```tsx
<Field label="Email" help="Used to sign in." error={bad}>
  <TextInput type="email" value={email} onChange={setEmail} autoComplete="email" />
</Field>
<Field row label="Rows per page" help="How many rows a table shows at first.">       {/* settings layout */}
  <Select value={size} onChange={setSize} options={[{ value: '50', label: '50 rows' }]} width="md" />
</Field>
<Checkbox checked={standIns} onChange={setStandIns} label="Include stand-in data" />
<Field row label="Sign-ups"><Switch checked={open} onChange={setOpen} label="Allow sign-ups" /></Field>
```

`Field` wires the label, the help line (a polite live region; `quietHelp` to silence it) and the error (an alert) to
the kit control inside: you pass no ids. `hideLabel` keeps the label for screen readers only. Controls hand back plain
values: `onChange(value: string)`, `onChange(checked: boolean)`. `width`: `xs` 5rem, `sm` 8rem, `md` 12rem, `auto`,
`full` (default). `mono` for code and ids. Wiring by hand: `helpId(id)`, `errorId(id)`.

### Segmented

Pick one of a few, all visible. A radio group: Tab reaches the chosen one, arrows move and choose.

```tsx
<Segmented label="View" value={view} onChange={setView} options={[{ value: 'grid', label: 'Grid' }, { value: 'json', label: 'JSON' }]} />
```

`size="sm"`, `iconOnly` (labels become names and tooltips). `ThemeSwitch` is the light/dark/device one.

### Popover

```tsx
<Popover label="Columns" badge={hidden.length} align="right" panelLabel="Choose columns">
  {(close) => <ColumnList onDone={close} />}
</Popover>
```

Closes on Escape, a press outside, or `close()`; the focus returns to the button. Use `.menu` and `.menu__item`
inside for a list of actions.

### ConfirmButton

```tsx
<ConfirmButton label="Delete token" question="Delete this token? Scripts using it stop working." yes="Delete" onYes={remove} danger busy={busy === 'delete'} />
```

`yes` repeats the verb, never "Yes". The focus moves to Cancel; Escape cancels and returns the focus.

## Content

### Card, Stat, Disclosure

```tsx
<Card title="API tokens" intro="For scripts and notebooks." actions={<Button>New token</Button>}>...</Card>
<Card title="Delete account" tone="danger" level={3}>...</Card>
<div className="stats"><Stat label="Records" value={915} /><Stat size="lg" label="Median" value={161.9} digits={1} unit="g CO2e/km" /></div>
<Disclosure summary="How this is calculated">...</Disclosure>
```

A titled `Card` is a `<section>` named by its heading (`h2`, or `h3` with `level={3}`). `flat` drops the shadow,
`enter` adds the rise-in. `Stat` formats numbers through `lib/format.ts`; a string is shown as given.

### DataTable

```tsx
<DataTable caption="Share of each life-cycle stage" rows={rows} rowKey={(r) => r.stage} sort={sort} onSort={setSort}
  empty="No stages match these filters." loading={q.loading}
  columns={[
    { key: 'stage', header: 'Stage', rowHeader: true, sortable: true },
    { key: 'share', header: 'Share', numeric: true, render: (r) => fmtPct(r.share) },
  ]} />
```

`caption` is required (read by screen readers, not shown). Text is left-aligned; `numeric` right-aligns with tabular
figures. The table scrolls sideways inside its own box, never the page. `sortable` columns show a button only when
you pass `onSort` (you do the sorting). `dense`, `sticky` (header), `monoHead`, `plain` (inside a card). The
database's big grid (`.db-grid`) keeps its own markup.

### ChartFrame

```tsx
<ChartFrame summary="Life-cycle emissions by stage; fuel and electricity in use are the largest." height={320}
  table={<DataTable caption="Emissions by stage" columns={cols} rows={rows} plain />}>
  {(theme) => <ReactECharts option={build(theme, data)} style={{ height: 320 }} />}
</ChartFrame>
```

Gives the chart the current colours (`ChartTheme`, see `useChartTheme`), a sentence for people who cannot see it,
and the same figures as a table behind "Show as a table". `note` puts a quiet line under the chart (what it leaves
out, say); `tableOpen` starts with the table open; `tableClassName` names the fold for an area's own layout. The
database's `ChartCard` (`db/DbChart.tsx`) is a `Card` with a title round a `ChartFrame`.

### Badge, RoleBadge

`<Badge tone="warning">Stand-in data</Badge>`: `tone` is `neutral` (default), `accent`, `success`, `warning`,
`danger`, `info`, `plain`; `upper` for small capitals. `<RoleBadge role={user.role} />` shows "Read & write access"
from the one role table (`auth/access.ts`); `short` gives "Read & write".

### Icon

`<Icon d={icons.GEAR_PATH} />`: one outline icon, decorative. Paths are in `icons.ts`.

## States

```tsx
const q = useLoad(`table:${name}:${page}`, (signal) => db.rows(name, { offset: page * 50 }, signal))
if (q.error) return <ErrorNote error={q.error} onRetry={q.reload} />
if (!q.data) return <Loading label="Loading rows" />
if (!q.data.rows.length) return <EmptyNote title="No rows yet" hint="Rows appear here once data is added." action={<Button to="/db/add">Add data</Button>} />
return <div className={q.stale ? 'is-stale' : undefined}>...</div>
```

| Piece | Use |
| --- | --- |
| `Loading` | `label` (no dots: it adds one ellipsis), `note` (a second line for slow work), `page` (centred in a tall area), `inline`. `role="status"`. |
| `ErrorNote` | `error` (anything thrown), `onRetry?`, `title?`/`text?` when the screen knows better words. Plain title and sentence; the server's own words sit under "Details". `role="alert"`. |
| `EmptyNote` | `title`, `hint?`, `action?`, `boxed?`. Not an alert. |
| `Msg` | A result line: `<Msg ok={ok} bad={bad} />` with `useAction`. Or a note: `<Msg tone="warning" title="Heads up">...</Msg>`. Bad news is an alert, the rest a status. |
| `ErrorBoundary` | `what?` ("documentation"), `resetKey` (pass the pathname), `full?` (outermost). Already around all routes and around each layout's page. |
| `NotFound` | `backTo?`, `backLabel?` inside an area. Sets the tab title. |
| `NotAllowed` | `needs: 'editor' \| 'admin'`, `role`. `RequireAuth role="editor"` renders it for you. The way back fits the area: the calculator, settings, the docs or the database. |
| `Unreachable` | `onRetry`, `full?`. The API gave no answer; not a sign-out. |
| `StateCard` | The calm card the three above share, for a new whole-page state. |

## Hooks

| Hook | |
| --- | --- |
| `useLoad(key, (signal) => promise)` | Returns `{ data, error, loading, stale, reload }`. Runs when `key` changes; `key: null` means "not yet". The signal aborts when the person moves on, so a late answer never overwrites a newer one. The last answer stays (`stale`) while the next loads. Pass the signal to the API call. |
| `useAction()` | `{ busy, ok, bad, run, clear }`. `await run('save', () => api.save(x), 'Saved.')`: `busy === 'save'` while it runs, then `ok` for 6 seconds or `bad` as one plain sentence. Returns the result, or `undefined` on failure. |
| `useTitle(title, { bare? })` | Tab title `"<title> · BharatLCA"`. `PageShell` calls it for you. |
| `useRouteEffects()` | Called once in `App.tsx`: on every move between pages scrolls to the top, moves the focus to `<main id="main">` and reads the title out. Do not call it again. |
| `useChartTheme()` | `ChartTheme`: `scheme, text, muted, line, grid, surface, bg, accent, danger, series[4], rest, ramp[7], fontFamily, monoFamily, animation, tooltip`. Changes when the theme does: build chart options with `useMemo(..., [theme, data])`. `readChartTheme(scheme)` outside React. |
| `useDismiss(open, boxRef, close)` | Escape and a press outside close a box. |
| `useFocusBack(open, buttonRef)` | Returns the focus to the opener when a box closes. |
| `useNarrow()` | `true` at 600px and under (the stylesheets' phone width), following the screen as it changes. |

## lib

**`lib/format.ts`**: `fmtInt(n)` 12,34,567 · `fmtNum(x, digits)` · `fmtSig(x, sig)` · `fmtCompact(x)` 12.3K, 15L
for axis ticks · `fmtExact(x)` a stored number grouped with every decimal kept · `fmtPct(share, digits)` ·
`fmtUnit(x, 'g CO2e/km', digits)` · `fmtRange(lo, hi, unit, digits)` · `fmtCount(n, 'row')` · `fmtBytes(n)` ·
`fmtWhen(iso)` 12 Dec 2026, 14:05 IST · `fmtDate(iso)` · `bucketLabel(iso, bucket)` · `plain(v)` · `MISSING` (an en
dash). Counts follow the person's number format and dates their time zone (Settings, Appearance). Anything missing
is an en dash, never "NaN" or "null".

**`lib/errors.ts`**: `plainError(e)` gives `{ title, text, details?, unreachable, status? }` · `problem(e)` one plain
sentence for a form · `errorTitle(e)` · `isAbort(e)`. The API's sentence is used when it was written for people;
status codes, exception names and SQL never reach the screen.

**`lib/labels.ts`**: `PT_LABEL`, `PT_SLOT` (the fixed chart colour slot of each powertrain), `STAGE_LABEL`,
`labelOf(table, code)`.

**`lib/loadOnce.ts`**: `lazyPage('db-query', () => import('./db/DbQuery'))` for a screen in its own chunk. A chunk
that fails to download reloads the page once, then the `ErrorBoundary` shows a calm card.

**`api/client.ts`**: `request<T>(path, { json?, form?, signal?, method? })` and `ApiError` (`status`, `code`,
`requestId`, `fields`). Every API module goes through it. The `api.*` helpers and the database's read calls
(`api/db.ts` `db.*`) take an optional `AbortSignal` last: pass useLoad's, so a request the person has left is really
cancelled. The calculator's `tools/calc.ts` wraps the same helpers with a wait-and-retry for a busy engine.

**`auth/`**: `useAuth()` (from `auth/useAuth.ts`; `AuthProvider` is in `auth/AuthContext.tsx`) gives `{ user, status: 'checking' | 'ok' | 'unreachable', ended, retry, signOut, config }`;
`RequireAuth` (with `role="editor" | "admin"`); `loginPath(next, reason?)`, `safeNext`, `signInReason` in
`auth/next.ts`; role words in `auth/access.ts` (`ROLES`, `accessLabel`, `roleName`, `atLeast`).

## Class names

For markup the components do not cover. Prefer the component when there is one.

| Group | Classes |
| --- | --- |
| Buttons, links | `.btn` `.btn--primary` `.btn--ghost` `.btn--danger` `.btn--danger-solid` `.btn--sm` `.btn--lg` `.btn--block` `.btn--icon` · `.link` `.link--quiet` |
| Fields | `.field` `.field--row` `.field__label` `.field__hint` `.field__error` `.hint` · `.input` `.input--xs/sm/md/auto` `.input--mono` `.input--invalid` · `.check` · `.switch` |
| Choices | `.seg` `.seg--sm` `.seg--icon` · `.chip` `.chip--on` `.chip--removable` `.chip__x` · `.steps` |
| Labels | `.badge` `.badge--neutral/accent/success/warning/danger/info` `.badge--upper` `.badge--dot[data-role]` · `.avatar[data-role]` |
| Blocks | `.card` `.card__head` `.card__title` `.card__intro` `.card__actions` `.card__body` `.card--flat/danger/hero/enter/link` · `.ref-line` · `.stat` `.stat--lg` `.stats` · `.chart-frame` `.chart-frame__note` · `.disclosure` |
| Tables | `.table-wrap` (also holds a visually hidden header inside its scroll box) `.table-wrap--plain` · `.table` `.table--sticky/dense/mono-head` · `th.num td.num` `.nw` `.table__empty` |
| Messages | `.msg` `.msg--info/success/warning/danger/inline` `.msg__actions` `.msg__details` · `.loading` `.loading--inline/page` · `.empty` `.empty--boxed` · `.confirm` |
| Floating | `.popover` `.popover__panel` `.popover__panel--right` · `.menu` `.menu__item` · `.tip[data-tip]` |
| Frame | `.app-frame` `.app-body` `.app-main` · `.page` `.page--wide/narrow/start` `.page-head` `.page-head__title/sub/actions` `.crumbs` |
| Top bar | `.brand` `.brand__mark` `.brand__area` · `.app-top-wrap` `.app-top` `.app-top__slot/nav/link/actions/menu-btn` `.app-sheet` `.app-scrim` |
| Side list | `.app-side` `.app-side__list/title/item/count/foot/top` · narrow menu `.app-side__menu/menu-btn/panel` |
| State pages | `.state-page` `.state-page--full` `.state-card` `.state-card__title/actions/brand` |
| Helpers | `.sr-only` `.text-muted` `.nowrap` `.num` `.stack` `.stack--sm/lg` `.cluster` `.cluster--end/between` `.is-stale` `.enter` `.skip-link` |

State classes are `is-*` (`is-stale`, `is-solid`, `is-empty`). Do not use a bare word such as `.empty`, `.loading`,
`.card`, `.badge`, `.msg` or `.steps` as a modifier in an area stylesheet: those names are the kit's.

## Old names

The move to the kit is finished: no area writes an old class or variable name any more, and the temporary aliases
and guard rules are gone. `npm run check:styles` and `styles/styles.test.ts` fail if one comes back:

- old variables: `--ink --ink-2 --muted --dim --hover --panel --lift --lift-hover --mono --bad --bad-soft --saffron
  --saffron-2 --surface-1 --page --text-primary --text-secondary --grid --axis --border --status-warning --ramp
  --set-top` (each one's new name is in `scripts/check-styles.mjs` `OLD_NAMES`);
- old classes, as a selector or in a `className`: `.muted` (now `.text-muted`), `.status` (`Msg`), `.synthetic`
  (`Badge tone="warning"`), `.db-btn` (`Button`), `.db-input` (`TextInput`, `Select`), `.db-seg` (`Segmented`),
  `.db-sr` (`.sr-only`), `.db-muted`, `.db-hint`, `.access-badge` (`RoleBadge`).

Area stylesheets style a bare heading or link with `:where()` or `:not([class])`, so they carry no weight against a
kit piece: `:where(.db-app a)` for the database's plain links, `:where(.lp) a` on the landing page, and
`:where(.db-app) h2:not([class])` for a database heading without a class of its own.

## Checks

```sh
npm run check:styles                       # every stylesheet and source file
node scripts/check-styles.mjs src/db       # only your area
node scripts/check-styles.mjs --summary    # one line per file
npx vitest run src/components src/hooks src/lib src/styles src/tools
```

`check:styles` fails on a colour literal outside `tokens.css`, a breakpoint other than 600/860/1180, an old variable
or class name, a `var()` nothing defines, and dark blocks that drifted apart. `styles/styles.test.ts` also checks that
`print.css` names only classes that exist. Its short allowlist, with the reason for each
entry, is at the top of `scripts/check-styles.mjs`; one line can be excused with a comment ending in
`check-styles: allow <reason>`. `styles/styles.test.ts` runs the stylesheet rules in the test suite; add your area's
stylesheet to its `COLOUR_FREE` list when it is clean.

Tests for the kit: `components/kit.test.tsx` (each piece), `components/shell.test.tsx` (top bar on all six surfaces,
error boundary, state pages), `hooks/hooks.test.tsx`, `lib/lib.test.ts`, `styles/styles.test.ts`,
`tools/ToolsLayout.test.tsx`.
