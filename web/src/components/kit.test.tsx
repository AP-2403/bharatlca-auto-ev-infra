// @vitest-environment jsdom
// The shared kit: what each piece promises to every screen that uses it (names for screen readers, keyboard
// behaviour, the one class list, calm empty and failed states).
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { useState } from 'react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/client'
import {
  AppSide, Badge, Brand, Button, buttonClass, Card, ChartFrame, Checkbox, ConfirmButton, cx, DataTable, Disclosure, EmptyNote, ErrorNote,
  Field, IconButton, icons, Loading, Msg, PageShell, Popover, RoleBadge, Segmented, Select, SkipLink, Stat, Switch, TextArea, TextInput,
  type Column, type Sort,
} from './index'

const inRouter = (ui: React.ReactNode, at = '/') => render(<MemoryRouter initialEntries={[at]}>{ui}</MemoryRouter>)

describe('cx and buttonClass', () => {
  it('joins what is truthy', () => {
    expect(cx('a', false, null, undefined, '', 'b')).toBe('a b')
  })
  it('gives the plain button no modifier and each choice exactly one', () => {
    expect(buttonClass()).toBe('btn')
    expect(buttonClass({ variant: 'primary', size: 'sm', block: true, className: 'x' })).toBe('btn btn--primary btn--sm btn--block x')
    expect(buttonClass({ variant: 'danger-solid', size: 'lg' })).toBe('btn btn--danger-solid btn--lg')
  })
})

describe('Button', () => {
  it('is a real button that does not submit a form unless asked', () => {
    render(<><Button>Save</Button><Button type="submit" variant="primary">Send</Button></>)
    expect(screen.getByRole('button', { name: 'Save' }).getAttribute('type')).toBe('button')
    const send = screen.getByRole('button', { name: 'Send' })
    expect(send.getAttribute('type')).toBe('submit')
    expect(send.className).toBe('btn btn--primary')
  })

  it('while busy stays focusable, says so, shows a spinner and ignores presses', () => {
    const press = vi.fn()
    render(<Button busy onClick={press}>Saving</Button>)
    const b = screen.getByRole('button', { name: 'Saving' })
    expect(b.getAttribute('aria-busy')).toBe('true')
    expect(b.getAttribute('aria-disabled')).toBe('true')
    expect(b.hasAttribute('disabled')).toBe(false)
    expect(b.querySelector('.btn__spin')).toBeTruthy()
    fireEvent.click(b)
    expect(press).not.toHaveBeenCalled()
  })

  it('is a link with the same look when given an address', () => {
    inRouter(<><Button to="/db" variant="primary">Open the database</Button><Button href="https://example.org/x.csv" download>Download</Button></>)
    const inside = screen.getByRole('link', { name: 'Open the database' })
    expect(inside.getAttribute('href')).toBe('/db')
    expect(inside.className).toBe('btn btn--primary')
    const out = screen.getByRole('link', { name: 'Download' })
    expect(out.getAttribute('href')).toBe('https://example.org/x.csv')
    expect(out.className).toBe('btn')
  })
})

describe('IconButton', () => {
  it('always has a name: the label is its accessible name and its tooltip', () => {
    const press = vi.fn()
    inRouter(<><IconButton label="Settings" icon={icons.GEAR_PATH} to="/settings" /><IconButton label="Close" icon={icons.CLOSE_PATH} onClick={press} /></>)
    const link = screen.getByRole('link', { name: 'Settings' })
    expect(link.getAttribute('title')).toBe('Settings')
    expect(link.className).toContain('btn--icon')
    expect(link.querySelector('svg')?.getAttribute('aria-hidden')).toBe('true')
    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(press).toHaveBeenCalledOnce()
  })
})

describe('Field and its controls', () => {
  it('ties the label, the help line and the error to the control inside', () => {
    function Form() {
      const [v, setV] = useState('')
      return <Field label="Email" help="We never share it." error={v === 'x' ? 'Enter a full address.' : undefined}><TextInput value={v} onChange={setV} type="email" /></Field>
    }
    render(<Form />)
    const input = screen.getByLabelText('Email')
    expect(input.className).toBe('input')
    const help = screen.getByText('We never share it.')
    expect(input.getAttribute('aria-describedby')).toBe(help.id)
    expect(help.getAttribute('aria-live')).toBe('polite')
    expect(input.hasAttribute('aria-invalid')).toBe(false)
    fireEvent.change(input, { target: { value: 'x' } })
    const err = screen.getByRole('alert')
    expect(err.textContent).toBe('Enter a full address.')
    expect(input.getAttribute('aria-invalid')).toBe('true')
    expect(input.getAttribute('aria-describedby')).toBe(`${help.id} ${err.id}`)
  })

  it('lays out as a row for settings, and can hide a label from sight but not from screen readers', () => {
    const { container } = render(
      <>
        <Field row label="Density" help="Compact fits more rows."><Select value="a" onChange={() => {}} options={[{ value: 'a', label: 'Comfortable' }, { value: 'b', label: 'Compact' }]} /></Field>
        <Field label="Search" hideLabel><TextInput value="" onChange={() => {}} width="sm" mono /></Field>
      </>,
    )
    expect(container.querySelector('.field--row .field__control select')).toBeTruthy()
    expect((screen.getByLabelText('Density') as HTMLSelectElement).value).toBe('a')
    const search = screen.getByLabelText('Search')
    expect(search.className).toBe('input input--sm input--mono')
    expect(container.querySelector('label.sr-only')?.textContent).toBe('Search')
  })

  it('hands back plain values: text, a choice, a tick, on or off', () => {
    const text = vi.fn(), pick = vi.fn(), tick = vi.fn(), flip = vi.fn(), area = vi.fn()
    render(
      <>
        <Field label="Name"><TextInput value="" onChange={text} /></Field>
        <Field label="Notes"><TextArea value="" onChange={area} /></Field>
        <Field label="Unit"><Select value="kg" onChange={pick} options={[{ value: 'kg', label: 'kg' }, { value: 't', label: 'tonne' }]} /></Field>
        <Checkbox checked={false} onChange={tick} label="Include stand-in data" />
        <Field label="Sign-ups"><Switch checked onChange={flip} label="Allow sign-ups" /></Field>
      </>,
    )
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Steel' } })
    fireEvent.change(screen.getByLabelText('Notes'), { target: { value: 'two\nlines' } })
    fireEvent.change(screen.getByLabelText('Unit'), { target: { value: 't' } })
    fireEvent.click(screen.getByLabelText('Include stand-in data'))
    const sw = screen.getByRole('switch', { name: 'Allow sign-ups' })
    expect(sw.getAttribute('aria-checked')).toBe('true')
    fireEvent.click(sw)
    expect([text.mock.calls[0][0], area.mock.calls[0][0], pick.mock.calls[0][0], tick.mock.calls[0][0], flip.mock.calls[0][0]])
      .toEqual(['Steel', 'two\nlines', 't', true, false])
  })
})

describe('Segmented', () => {
  const OPTIONS = [{ value: 'grid', label: 'Grid' }, { value: 'json', label: 'JSON' }, { value: 'off', label: 'Off', disabled: true }, { value: 'schema', label: 'Schema' }]
  function View({ iconOnly }: { iconOnly?: boolean }) {
    const [v, setV] = useState('grid')
    return <Segmented value={v} options={OPTIONS} onChange={setV} label="View" iconOnly={iconOnly} />
  }

  it('is a radio group: one stop for Tab, arrows move and choose, disabled choices are skipped, the ends wrap', () => {
    render(<View />)
    const group = screen.getByRole('radiogroup', { name: 'View' })
    const radio = (name: string) => within(group).getByRole('radio', { name })
    expect(radio('Grid').getAttribute('aria-checked')).toBe('true')
    expect(radio('Grid').tabIndex).toBe(0)
    expect(radio('JSON').tabIndex).toBe(-1)
    fireEvent.keyDown(group, { key: 'ArrowRight' })
    expect(radio('JSON').getAttribute('aria-checked')).toBe('true')
    expect(document.activeElement).toBe(radio('JSON'))
    fireEvent.keyDown(group, { key: 'ArrowRight' })
    expect(radio('Schema').getAttribute('aria-checked')).toBe('true')
    fireEvent.keyDown(group, { key: 'ArrowDown' })
    expect(radio('Grid').getAttribute('aria-checked')).toBe('true')
    fireEvent.keyDown(group, { key: 'ArrowLeft' })
    expect(radio('Schema').getAttribute('aria-checked')).toBe('true')
    fireEvent.click(radio('JSON'))
    expect(radio('JSON').getAttribute('aria-checked')).toBe('true')
  })

  it('names icon-only choices by their label', () => {
    render(<View iconOnly />)
    const json = screen.getByRole('radio', { name: 'JSON' })
    expect(json.getAttribute('title')).toBe('JSON')
    expect(json.textContent).toBe('')
  })
})

describe('DataTable', () => {
  type Row = { stage: string; share: number }
  const COLS: Column<Row>[] = [
    { key: 'stage', header: 'Stage', rowHeader: true, sortable: true },
    { key: 'share', header: 'Share', numeric: true, sortable: true, render: (r) => `${r.share}%` },
  ]
  const ROWS: Row[] = [{ stage: 'Materials', share: 31 }, { stage: 'Use', share: 52 }]

  it('has a caption, column and row headers, right-aligned numbers and a scroll box named after it', () => {
    render(<DataTable columns={COLS} rows={ROWS} caption="Share of each life-cycle stage" rowKey={(r) => r.stage} />)
    const table = screen.getByRole('table', { name: 'Share of each life-cycle stage' })
    expect(table.querySelector('caption')?.className).toBe('sr-only')
    expect(within(table).getAllByRole('columnheader').map((h) => h.getAttribute('scope'))).toEqual(['col', 'col'])
    const use = within(table).getByRole('rowheader', { name: 'Use' })
    expect(use.getAttribute('scope')).toBe('row')
    expect(within(table).getByText('52%').className).toBe('num')
    const box = screen.getByRole('region', { name: 'Share of each life-cycle stage' })
    expect(box.tabIndex).toBe(0)
    expect(box.className).toBe('table-wrap')
  })

  it('offers sorting only where the caller sorts, and says which way', () => {
    const onSort = vi.fn()
    const sort: Sort = { key: 'share', dir: 'asc' }
    render(<DataTable columns={COLS} rows={ROWS} caption="Stages" sort={sort} onSort={onSort} />)
    const [stage, share] = screen.getAllByRole('columnheader')
    expect(stage.getAttribute('aria-sort')).toBe('none')
    expect(share.getAttribute('aria-sort')).toBe('ascending')
    fireEvent.click(within(share).getByRole('button', { name: 'Share' }))
    expect(onSort).toHaveBeenLastCalledWith({ key: 'share', dir: 'desc' })
    fireEvent.click(within(stage).getByRole('button', { name: 'Stage' }))
    expect(onSort).toHaveBeenLastCalledWith({ key: 'stage', dir: 'asc' })
  })

  it('has no sort buttons without onSort', () => {
    render(<DataTable columns={COLS} rows={ROWS} caption="Stages" />)
    expect(screen.queryByRole('button')).toBeNull()
    expect(screen.getAllByRole('columnheader')[0].hasAttribute('aria-sort')).toBe(false)
  })

  it('says so when there is nothing to show, is not a scroll region then, and shows a spinner while the first rows load', () => {
    const { rerender, container } = render(<DataTable columns={COLS} rows={[]} caption="Stages" empty="No stages match." />)
    expect(screen.getByText('No stages match.')).toBeTruthy()
    expect(screen.queryByRole('region')).toBeNull()
    expect(container.querySelector('td')?.getAttribute('colspan')).toBe('2')
    rerender(<DataTable columns={COLS} rows={null} caption="Stages" />)
    expect(screen.getByText('Nothing to show yet')).toBeTruthy()
    rerender(<DataTable columns={COLS} rows={null} caption="Stages" loading />)
    expect(screen.getByRole('status').textContent).toBe('Loading…')
    // rows already on screen stay, dimmed, while the next ones load
    rerender(<DataTable columns={COLS} rows={ROWS} caption="Stages" loading />)
    expect(container.querySelector('.table-wrap')?.className).toContain('is-stale')
    expect(screen.getByRole('rowheader', { name: 'Materials' })).toBeTruthy()
  })

  it('shows a missing value as an en dash', () => {
    render(<DataTable columns={[{ key: 'a', header: 'A' }]} rows={[{ a: null }]} caption="Gaps" />)
    expect(screen.getByRole('cell').textContent).toBe('–')
  })
})

describe('Loading, ErrorNote, EmptyNote, Msg', () => {
  it('Loading is a status with one ellipsis and an optional second line', () => {
    const { container } = render(<><Loading /><Loading label="Running the model..." note="This can take a minute." page /></>)
    const [a, b] = screen.getAllByRole('status')
    expect(a.textContent).toBe('Loading…')
    expect(b.textContent).toBe('Running the model… This can take a minute.')
    expect(container.querySelector('.loading--page')).toBe(b)
  })

  it('ErrorNote says what happened in plain words, keeps the server words under Details, and offers to try again', () => {
    const again = vi.fn()
    render(<ErrorNote error={new ApiError(500, 'psycopg.errors.UndefinedTable: relation "x" does not exist', { request_id: 'req-42' })} onRetry={again} />)
    const note = screen.getByRole('alert')
    expect(note.className).toBe('msg msg--danger')
    expect(within(note).getByText('Something went wrong on the server.')).toBeTruthy()
    expect(within(note).getByText('Try again in a moment.')).toBeTruthy()
    // the raw text is there for a bug report, folded away
    const details = note.querySelector('details') as HTMLDetailsElement
    expect(details.open).toBe(false)
    expect(details.textContent).toContain('UndefinedTable')
    expect(details.textContent).toContain('Reference req-42')
    fireEvent.click(within(note).getByRole('button', { name: 'Try again' }))
    expect(again).toHaveBeenCalledOnce()
  })

  it('ErrorNote uses the API sentence when it was written for people, and a network failure is not blamed on the server', () => {
    const { rerender } = render(<ErrorNote error={new ApiError(409, 'A process with this id already exists. Choose another id.')} />)
    expect(screen.getByText('That clashes with something already there.')).toBeTruthy()
    expect(screen.getByText('A process with this id already exists. Choose another id.')).toBeTruthy()
    expect(screen.queryByText('Details')).toBeNull()
    expect(screen.queryByRole('button')).toBeNull()
    rerender(<ErrorNote error={new TypeError('Failed to fetch')} />)
    expect(screen.getByText('Cannot reach the server.')).toBeTruthy()
    expect(screen.getByText('Check your connection, then try again.')).toBeTruthy()
    rerender(<ErrorNote error={new ApiError(404, 'Not Found')} title="This table could not be opened." text="It may have been renamed." />)
    expect(screen.getByText('This table could not be opened.')).toBeTruthy()
    expect(screen.getByText('It may have been renamed.')).toBeTruthy()
  })

  it('EmptyNote is not an alert', () => {
    render(<EmptyNote title="No submissions yet" hint="Your first one will show here." action={<Button>Add data</Button>} boxed />)
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByText('No submissions yet').className).toBe('empty__title')
    expect(screen.getByRole('button', { name: 'Add data' })).toBeTruthy()
  })

  it('Msg reads good news out through a region already in the page, bad news as an alert, and nothing when there is nothing to say', async () => {
    const { container, rerender } = render(<Msg ok={null} bad={null} />)
    expect(container.firstChild).toBeNull()
    rerender(<Msg ok="Saved." />)
    expect(container.querySelector('.msg')!.className).toBe('msg msg--success')
    expect(container.querySelector('[role="status"]')).toBeNull()   // not a box that appears with its text
    await waitFor(() => expect(document.getElementById('status-announcer')!.textContent).toBe('Saved.'))
    expect(document.getElementById('status-announcer')!.getAttribute('aria-live')).toBe('polite')
    rerender(<Msg ok="Saved." bad="That name is taken." />)
    expect(screen.getByRole('alert').textContent).toBe('That name is taken.')
    rerender(<Msg tone="warning" title="Stand-in data">Three values are placeholders.</Msg>)
    const note = screen.getByRole('status')
    expect(note.className).toBe('msg msg--warning')
    expect(note.textContent).toBe('Stand-in dataThree values are placeholders.')
  })
})

describe('ConfirmButton', () => {
  it('asks once more, moves the focus to Cancel, and gives the focus back when cancelled', () => {
    const yes = vi.fn()
    render(<ConfirmButton label="Delete token" question="Delete this token?" yes="Delete" onYes={yes} danger />)
    const first = screen.getByRole('button', { name: 'Delete token' })
    expect(first.className).toBe('btn btn--danger')
    fireEvent.click(first)
    const group = screen.getByRole('group', { name: 'Delete this token?' })
    expect(document.activeElement).toBe(within(group).getByRole('button', { name: 'Cancel' }))
    expect(within(group).getByRole('button', { name: 'Delete' }).className).toBe('btn btn--danger-solid')
    expect(yes).not.toHaveBeenCalled()
    fireEvent.keyDown(group, { key: 'Escape' })
    expect(screen.queryByRole('group')).toBeNull()
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Delete token' }))
    expect(yes).not.toHaveBeenCalled()
  })

  it('acts only on the second press', () => {
    const yes = vi.fn()
    render(<ConfirmButton label="Publish" question="Publish this release?" yes="Publish" onYes={yes} />)
    fireEvent.click(screen.getByRole('button', { name: 'Publish' }))
    fireEvent.click(within(screen.getByRole('group')).getByRole('button', { name: 'Publish' }))
    expect(yes).toHaveBeenCalledOnce()
    expect(screen.queryByRole('group')).toBeNull()
  })
})

describe('Popover', () => {
  it('opens under its button, closes on Escape, on a press outside and from inside, and returns the focus', () => {
    render(
      <>
        <Popover label="Columns" badge={2} panelLabel="Choose columns">{(close) => <button type="button" onClick={close}>Done</button>}</Popover>
        <p>elsewhere</p>
      </>,
    )
    const btn = screen.getByRole('button', { name: /Columns/ })
    expect(btn.getAttribute('aria-expanded')).toBe('false')
    expect(btn.textContent).toContain('2')
    fireEvent.click(btn)
    expect(btn.getAttribute('aria-expanded')).toBe('true')
    const panel = screen.getByRole('group', { name: 'Choose columns' })
    expect(btn.getAttribute('aria-controls')).toBe(panel.id)
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.queryByRole('group')).toBeNull()
    expect(document.activeElement).toBe(btn)
    fireEvent.click(btn)
    fireEvent.mouseDown(screen.getByText('elsewhere'))
    expect(screen.queryByRole('group')).toBeNull()
    fireEvent.click(btn)
    fireEvent.mouseDown(screen.getByRole('button', { name: 'Done' }))        // a press inside keeps it open
    expect(screen.getByRole('group')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Done' }))
    expect(screen.queryByRole('group')).toBeNull()
  })
})

describe('Card, Stat, Disclosure, Badge', () => {
  it('a titled card is a section named by its heading', () => {
    render(<><Card title="API tokens" intro="For scripts." actions={<Button>New token</Button>}>body</Card><Card title="Delete account" tone="danger" level={3}>x</Card></>)
    const card = screen.getByRole('region', { name: 'API tokens' })
    expect(within(card).getByRole('heading', { level: 2, name: 'API tokens' })).toBeTruthy()
    expect(within(card).getByText('For scripts.').className).toBe('card__intro')
    const danger = screen.getByRole('region', { name: 'Delete account' })
    expect(danger.className).toBe('card card--danger')
    expect(within(danger).getByRole('heading', { level: 3 })).toBeTruthy()
  })

  it('a card without a title is a plain box', () => {
    const { container } = render(<Card flat>just a box</Card>)
    expect(container.querySelector('section')).toBeNull()
    expect(container.firstElementChild?.className).toBe('card card--flat')
  })

  it('Stat formats numbers for people and leaves text alone', () => {
    const { container } = render(<><Stat label="Records" value={1234567} /><Stat label="Median" value={161.94} digits={1} unit="g CO2e/km" size="lg" /><Stat label="Release" value="v1.0.2" /><Stat label="Pending" value={null} /></>)
    const values = [...container.querySelectorAll('.stat__value')].map((v) => v.textContent)
    expect(values).toEqual(['12,34,567', '161.9g CO2e/km', 'v1.0.2', '–'])
    expect(container.querySelector('.stat--lg .stat__unit')?.textContent).toBe('g CO2e/km')
  })

  it('Disclosure is closed until asked', () => {
    const { container } = render(<><Disclosure summary="How this is calculated">steps</Disclosure><Disclosure summary="Open" defaultOpen>shown</Disclosure></>)
    const [a, b] = container.querySelectorAll('details')
    expect(a.open).toBe(false)
    expect(b.open).toBe(true)
  })

  it('Badge carries the tone in a class; RoleBadge reads the one role table', () => {
    const { container } = render(<><Badge>Draft</Badge><Badge tone="warning" upper>Stand-in</Badge><Badge tone="plain">3</Badge><RoleBadge role="editor" /><RoleBadge role="admin" short /><RoleBadge role="guest" /></>)
    expect([...container.querySelectorAll('.badge')].map((b) => b.className)).toEqual([
      'badge badge--neutral', 'badge badge--warning badge--upper', 'badge', 'badge badge--dot', 'badge badge--dot', 'badge badge--dot',
    ])
    expect(screen.getByText('Read & write access').getAttribute('data-role')).toBe('editor')
    expect(screen.getByText('Admin').getAttribute('data-role')).toBe('admin')
    expect(screen.getByText('Guest · read-only access').getAttribute('data-role')).toBe('guest')
  })
})

describe('ChartFrame', () => {
  it('describes the picture in words, hands the chart the theme, and offers the same figures as a table', () => {
    const { container } = render(
      <ChartFrame summary="Emissions by stage; use is the largest." height={320} table={<DataTable columns={[{ key: 'a', header: 'A' }]} rows={[{ a: 1 }]} caption="By stage" />}>
        {(theme) => <div data-testid="plot">{theme.series.length} {theme.scheme} {String(theme.animation)}</div>}
      </ChartFrame>,
    )
    const img = screen.getByRole('img', { name: 'Emissions by stage; use is the largest.' })
    expect(img.style.minHeight).toBe('320px')
    expect(screen.getByTestId('plot').textContent).toBe('4 light true')
    const fold = container.querySelector('details') as HTMLDetailsElement
    expect(fold.querySelector('summary')?.textContent).toBe('Show as a table')
    expect(within(fold).getByRole('table', { name: 'By stage' })).toBeTruthy()
  })
})

describe('PageShell', () => {
  it('gives the page its one h1, its width and its tab title', () => {
    const { container, rerender } = render(<PageShell title="Compare" intro="Two vehicles side by side." actions={<Button>Reset</Button>} width="wide">body</PageShell>)
    expect(screen.getAllByRole('heading', { level: 1 }).map((h) => h.textContent)).toEqual(['Compare'])
    expect(document.title).toBe('Compare · BharatLCA')
    // every page starts at the same left edge unless it asks to be centred
    expect(container.firstElementChild?.className).toBe('page page--wide page--start')
    expect(screen.getByText('Two vehicles side by side.').className).toBe('page-head__sub')
    rerender(<PageShell title="Compare" width="wide" align="centre">x</PageShell>)
    expect(container.firstElementChild?.className).toBe('page page--wide')
    rerender(<PageShell title="process" tabTitle="process table" width="narrow" align="start" crumbs={<a href="/db">Database</a>}>x</PageShell>)
    expect(document.title).toBe('process table · BharatLCA')
    expect(container.firstElementChild?.className).toBe('page page--narrow page--start')
    expect(screen.getByRole('navigation', { name: 'You are here' })).toBeTruthy()
  })
})

describe('SkipLink and Brand', () => {
  it('SkipLink moves the keyboard focus to the page', () => {
    render(<><SkipLink /><main id="main" tabIndex={-1}>page</main></>)
    const link = screen.getByRole('link', { name: 'Skip to the page' })
    expect(link.getAttribute('href')).toBe('#main')
    fireEvent.click(link)
    expect(document.activeElement).toBe(screen.getByRole('main'))
  })

  it('Brand links home and names the area; with no router it is plain text', () => {
    inRouter(<><Brand area="Database" /><Brand to={null} /></>)
    const link = screen.getByRole('link', { name: 'BharatLCA Database: home page' })
    expect(link.getAttribute('href')).toBe('/')
    expect(link.textContent).toBe('BharatLCADatabase')
    expect(screen.getAllByText('BharatLCA')).toHaveLength(2)
  })
})

describe('AppSide', () => {
  const GROUPS = [
    { title: 'Calculator', items: [{ to: '/tools', label: 'Assess', end: true }, { to: '/tools/compare', label: 'Compare' }] },
    { title: 'Tables', items: [{ to: '/tools/t/process', label: 'process', count: 49 }, { to: '/tools/t/release', label: 'release', count: 0, quiet: true }] },
  ]
  function Where() {
    return <p data-testid="where">{useLocation().pathname}</p>
  }
  const show = (at: string) => render(
    <MemoryRouter initialEntries={[at]}>
      <Routes><Route path="*" element={<><AppSide label="Calculator pages" groups={GROUPS} foot="49 processes" /><Where /></>} /></Routes>
    </MemoryRouter>,
  )

  it('lists the groups, marks only the current page, and shows counts', () => {
    show('/tools/compare')
    const nav = screen.getByRole('navigation', { name: 'Calculator pages' })
    expect(within(nav).getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual(['Calculator', 'Tables'])
    expect(within(nav).getByRole('link', { name: 'Compare' }).getAttribute('aria-current')).toBe('page')
    // the area's first page is current only on its exact address
    expect(within(nav).getByRole('link', { name: 'Assess' }).hasAttribute('aria-current')).toBe(false)
    expect(within(nav).getByRole('link', { name: /process/ }).textContent).toBe('process49')
    expect(nav.querySelector('.app-side__foot')?.textContent).toBe('49 processes')
  })

  const menuButton = () => screen.getByRole('button', { name: /^Go to/ })
  const panel = () => document.getElementById(menuButton().getAttribute('aria-controls') ?? '') as HTMLElement
  const isOpen = () => menuButton().getAttribute('aria-expanded') === 'true' && !!panel()

  it('offers the same pages as one menu for small screens: a button naming the current page, closed at first', () => {
    show('/tools/t/process/steel-in-2023')
    const btn = menuButton()
    expect(btn.textContent).toBe('process▾')
    expect(btn.getAttribute('aria-label')).toBe('Go to: process')
    expect(btn.getAttribute('aria-expanded')).toBe('false')
    expect(btn.getAttribute('aria-controls')).toBeTruthy()
    expect(panel()).toBeNull()
  })

  it('opening the menu shows the same groups and links, the current one marked, and does not navigate', async () => {
    show('/tools/t/process/steel-in-2023')
    fireEvent.click(menuButton())
    await waitFor(() => expect(isOpen()).toBe(true))
    const box = panel()
    expect(box).toBeTruthy()
    expect(within(box).getAllByRole('list').map((l) => l.getAttribute('aria-label'))).toEqual(['Calculator', 'Tables'])
    expect(within(box).getAllByRole('link').map((l) => l.textContent)).toEqual(['Assess', 'Compare', 'process49', 'release0'])
    expect(within(box).getByRole('link', { name: /process/ }).getAttribute('aria-current')).toBe('page')
    expect(within(box).getByRole('link', { name: /release/ }).querySelector('.text-muted')).toBeTruthy()
    // the focus is on the current page, ready for the arrow keys
    await waitFor(() => expect(document.activeElement).toBe(within(box).getByRole('link', { name: /process/ })))
    expect(screen.getByTestId('where').textContent).toBe('/tools/t/process/steel-in-2023')
  })

  it('the arrow keys, Home and End move between the links without navigating', async () => {
    show('/tools/compare')
    fireEvent.click(menuButton())
    await waitFor(() => expect(isOpen()).toBe(true))
    const box = panel()
    const link = (name: RegExp | string) => within(box).getByRole('link', { name })
    await waitFor(() => expect(document.activeElement).toBe(link('Compare')))
    fireEvent.keyDown(document.activeElement as Element, { key: 'ArrowDown' })
    await waitFor(() => expect(document.activeElement).toBe(link(/process/)))
    fireEvent.keyDown(document.activeElement as Element, { key: 'ArrowUp' })
    fireEvent.keyDown(document.activeElement as Element, { key: 'ArrowUp' })
    await waitFor(() => expect(document.activeElement).toBe(link('Assess')))
    fireEvent.keyDown(document.activeElement as Element, { key: 'ArrowUp' })
    await waitFor(() => expect(document.activeElement).toBe(link(/release/)))
    fireEvent.keyDown(document.activeElement as Element, { key: 'Home' })
    await waitFor(() => expect(document.activeElement).toBe(link('Assess')))
    fireEvent.keyDown(document.activeElement as Element, { key: 'End' })
    await waitFor(() => expect(document.activeElement).toBe(link(/release/)))
    expect(screen.getByTestId('where').textContent).toBe('/tools/compare')
    expect(menuButton().getAttribute('aria-expanded')).toBe('true')
  })

  it('choosing a link navigates and closes the menu', async () => {
    show('/tools/compare')
    fireEvent.click(menuButton())
    await waitFor(() => expect(isOpen()).toBe(true))
    const box = panel()
    fireEvent.click(within(box).getByRole('link', { name: 'Assess' }))
    await waitFor(() => expect(screen.getByTestId('where').textContent).toBe('/tools'))
    await waitFor(() => expect(menuButton().getAttribute('aria-expanded')).toBe('false'))
    expect(panel()).toBeNull()
    expect(box.isConnected).toBe(false)
    expect(menuButton().getAttribute('aria-label')).toBe('Go to: Assess')
  })

  it('Escape closes the menu and returns the focus to the button', async () => {
    show('/tools/compare')
    fireEvent.click(menuButton())
    await waitFor(() => expect(panel()?.contains(document.activeElement)).toBe(true))
    fireEvent.keyDown(document.activeElement as Element, { key: 'Escape' })
    await waitFor(() => expect(menuButton().getAttribute('aria-expanded')).toBe('false'))
    expect(document.activeElement).toBe(menuButton())
    expect(screen.getByTestId('where').textContent).toBe('/tools/compare')
  })

  it('a press outside closes the menu and returns the focus to the button', async () => {
    show('/tools/compare')
    fireEvent.click(menuButton())
    await waitFor(() => expect(isOpen()).toBe(true))
    fireEvent.pointerDown(document.body)
    await waitFor(() => expect(isOpen()).toBe(false))
    expect(document.activeElement).toBe(menuButton())
  })

  it('says "Go to" on the button when the address is none of its pages', () => {
    show('/elsewhere')
    expect(menuButton().textContent).toBe('Go to▾')
  })

})
