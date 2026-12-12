// @vitest-environment jsdom
// "How tables connect": the table boxes are buttons a screen reader can reach (the picture is a group, not an image
// whose insides are hidden), and closing the side panel, by Close or Escape, returns the focus to the box.
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { mockApi } from '../test/mockApi'
import DbSchema from './DbSchema'

const col = (name: string) => ({ name, type: 'text', category: 'text', nullable: false, description: null, default: null })
const table = (name: string, fks: { columns: string[]; table: string; ref_columns: string[] }[] = []) => ({
  name, kind: 'Table', description: null, rows: 3, primary_key: ['id'], foreign_keys: fks, referenced_by: [], indexes: [], checks: [],
  columns: [col('id'), ...fks.flatMap((f) => f.columns.map(col))],
})
const SCHEMA = {
  tables: [table('vehicle'), table('component', [{ columns: ['vehicle_id'], table: 'vehicle', ref_columns: ['id'] }])],
  relations: [{ name: 'component_vehicle_fk', from_table: 'component', from_columns: ['vehicle_id'], to_table: 'vehicle', to_columns: ['id'] }],
}

function renderSchema() {
  localStorage.clear()
  mockApi({ 'GET /db/schema': SCHEMA })
  render(<MemoryRouter><DbSchema /></MemoryRouter>)
}

describe('DbSchema', () => {
  it('shows the diagram as a group whose table boxes are named buttons', async () => {
    renderSchema()
    expect(await screen.findByRole('group', { name: /Diagram of 2 tables/ })).toBeTruthy()
    expect(screen.getByRole('button', { name: /^vehicle, 3 records/ })).toBeTruthy()
    expect(screen.getByRole('button', { name: /^component, 3 records, refers to vehicle/ })).toBeTruthy()
  })

  it.each(['Close', 'Escape'])('closing the side panel with %s puts the focus back on the table box', async (how) => {
    renderSchema()
    const box = await screen.findByRole('button', { name: /^vehicle, 3 records/ })
    box.focus()
    fireEvent.keyDown(box, { key: 'Enter' })
    const panel = await screen.findByRole('complementary', { name: 'Table vehicle' })
    if (how === 'Close') fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    else fireEvent.keyDown(screen.getByRole('link', { name: 'Open table' }), { key: 'Escape' })
    await waitFor(() => expect(panel.isConnected).toBe(false))
    expect(document.activeElement).toBe(box)
  })
})
