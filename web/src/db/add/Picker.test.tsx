// @vitest-environment jsdom
// Keyboard focus in the Add data form: picking a record, "Change" and "Remove" take away the focused control, so
// the focus moves to what replaced it instead of falling back to the page.
import { act, fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { mockApi } from '../../test/mockApi'
import { GridFields, type Options } from './forms'
import { emptyGrid, emptyRow, type GridForm, type Picked } from './payload'
import Picker from './Picker'

function OnePicker() {
  const [v, setV] = useState<Picked | null>(null)
  return <Picker table="flow" label="Material" value={v} onChange={setV} />
}

describe('Picker focus', () => {
  it('moves the focus to "Change" after a pick, and back to the text box after "Change"', async () => {
    vi.useFakeTimers()
    try {
      mockApi({ 'GET /db/tables/flow/rows': { rows: [{ id: 'steel', name: 'Steel', unit: 'kg', kind: 'technosphere' }], total: 1 } })
      render(<OnePicker />)
      const box = screen.getByRole('combobox', { name: 'Material' })
      box.focus()
      fireEvent.focus(box)
      fireEvent.change(box, { target: { value: 'ste' } })
      await act(async () => { await vi.advanceTimersByTimeAsync(300) })
      fireEvent.keyDown(box, { key: 'Enter' })
      const change = screen.getByRole('button', { name: 'Change material' })
      expect(document.activeElement).toBe(change)
      fireEvent.click(change)
      expect(document.activeElement).toBe(screen.getByRole('combobox', { name: 'Material' }))
    } finally {
      vi.useRealTimers()
    }
  })
})

const OPTIONS = { grid: { scenarios: ['baseline'], charging_profiles: [], year_min: 2020, year_max: 2050 } } as unknown as Options

function Grid() {
  const [f, setF] = useState<GridForm>(() => ({ ...emptyGrid(), rows: [emptyRow(), emptyRow(), emptyRow()] }))
  return <GridFields f={f} set={(p) => setF((x) => ({ ...x, ...p }))} o={OPTIONS} states={[]} />
}

describe('Rows focus', () => {
  it('moves the focus to the row that took the removed one\'s place, or to the last row', () => {
    render(<Grid />)
    const remove = (n: number) => fireEvent.click(screen.getByRole('button', { name: `Remove row ${n}` }))
    remove(2)
    expect(document.activeElement?.textContent).toBe('Row 2')
    remove(2)
    expect(document.activeElement?.textContent).toBe('Row 1')
  })
})
