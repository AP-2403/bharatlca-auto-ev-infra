// @vitest-environment jsdom
// Table browser: the first page shows as many rows as the person chose in Settings (page_size); a size in the
// address still wins.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Outlet, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it } from 'vitest'
import { applyPrefs } from '../settings/prefs'
import { callsTo, mockApi } from '../test/mockApi'
import DbTable from './DbTable'

const TABLE = {
  name: 'vehicle', description: null, primary_key: ['id'], foreign_keys: [], referenced_by: [], indexes: [], checks: [],
  columns: [{ name: 'id', type: 'text', category: 'text', nullable: false, description: null, default: null }],
}

function renderTable(at: string, records = 4, rows: unknown[] = []) {
  const f = mockApi({ 'GET /db/tables/vehicle': TABLE, 'GET /db/tables/vehicle/rows': { table: 'vehicle', total: rows.length, rows, columns: ['id'], primary_key: ['id'], limit: 50, offset: 0 } })
  render(
    <MemoryRouter initialEntries={[at]}>
      <Routes>
        <Route element={<Outlet context={{ tables: [{ name: 'vehicle', rows: records, description: 'Vehicles the calculator knows.' }] }} />}>
          <Route path="/db/t/:table" element={<DbTable />} />
        </Route>
      </Routes>
    </MemoryRouter>,
  )
  return f
}

const limitAsked = (f: ReturnType<typeof mockApi>) => new URL(callsTo(f, 'GET /db/tables/vehicle/rows')[0].url).searchParams.get('limit')

afterEach(() => { applyPrefs({}) })

describe('DbTable page size', () => {
  it('asks for 50 rows when nothing is chosen', async () => {
    const f = renderTable('/db/t/vehicle')
    await waitFor(() => expect(callsTo(f, 'GET /db/tables/vehicle/rows')).toHaveLength(1))
    expect(limitAsked(f)).toBe('50')
  })

  it('asks for the rows per page chosen in Settings', async () => {
    applyPrefs({ page_size: 200 })
    const f = renderTable('/db/t/vehicle')
    await waitFor(() => expect(callsTo(f, 'GET /db/tables/vehicle/rows')).toHaveLength(1))
    expect(limitAsked(f)).toBe('200')
  })

  it('a size in the address (a shared link) still wins', async () => {
    applyPrefs({ page_size: 200 })
    const f = renderTable('/db/t/vehicle?limit=25')
    await waitFor(() => expect(callsTo(f, 'GET /db/tables/vehicle/rows')).toHaveLength(1))
    expect(limitAsked(f)).toBe('25')
  })
})

describe('DbTable states', () => {
  it('an empty table says so calmly, asks for no rows and offers its columns instead of filters', async () => {
    const f = renderTable('/db/t/vehicle', 0)
    expect(await screen.findByText('Nothing here yet')).toBeTruthy()
    expect(screen.getByText(/It will hold: vehicles the calculator knows/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Add filter/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /Download/ })).toBeNull()
    expect(screen.getByRole('button', { name: 'See its columns' })).toBeTruthy()
    expect(callsTo(f, 'GET /db/tables/vehicle/rows')).toHaveLength(0)
  })

  it('a filter that matches nothing is not an error and offers to clear the filters', async () => {
    renderTable('/db/t/vehicle?filter=id:eq:x')
    expect(await screen.findByText('No records match')).toBeTruthy()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByRole('button', { name: 'Clear filters' })).toBeTruthy()
  })

  it('an unknown table is a calm not-found page with a way back', async () => {
    render(
      <MemoryRouter initialEntries={['/db/t/nosuch']}>
        <Routes>
          <Route element={<Outlet context={{ tables: [] }} />}>
            <Route path="/db/t/:table" element={<DbTable />} />
          </Route>
        </Routes>
      </MemoryRouter>,
    )
    expect(screen.getByRole('heading', { name: 'There is no table called “nosuch”' })).toBeTruthy()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByRole('link', { name: 'Back to the database' }).getAttribute('href')).toBe('/db')
  })

  it('marks the key column on the same line as its name', async () => {
    const f = mockApi({
      'GET /db/tables/vehicle': TABLE,
      'GET /db/tables/vehicle/rows': { total: 1, rows: [{ _pk: 'v1', id: 'v1' }], columns: ['id'], limit: 50, offset: 0 },
    })
    render(
      <MemoryRouter initialEntries={['/db/t/vehicle']}>
        <Routes>
          <Route element={<Outlet context={{ tables: [{ name: 'vehicle', rows: 1, description: null }] }} />}>
            <Route path="/db/t/:table" element={<DbTable />} />
          </Route>
        </Routes>
      </MemoryRouter>,
    )
    const head = await screen.findByRole('columnheader', { name: /id/ })
    expect(head.querySelector('.cn .db-key')?.textContent).toBe('key')
    expect(callsTo(f, 'GET /db/tables/vehicle/rows')).toHaveLength(1)
  })
})

describe('DbTable search as you type', () => {
  it('keeps a sort chosen during the pause before the search applies', async () => {
    const f = renderTable('/db/t/vehicle', 4, [{ _pk: 'a', id: 'a' }, { _pk: 'b', id: 'b' }])
    const table = await screen.findByRole('table')
    fireEvent.change(screen.getByLabelText('Search in vehicle'), { target: { value: 'dz' } })
    fireEvent.click(within(table).getByRole('button', { name: /^id/ }))         // sort, within the 300 ms pause
    await waitFor(() => {
      const last = new URL(callsTo(f, 'GET /db/tables/vehicle/rows').at(-1)!.url).searchParams
      expect([last.get('q'), last.get('sort')]).toEqual(['dz', 'id'])
    })
  })
})
