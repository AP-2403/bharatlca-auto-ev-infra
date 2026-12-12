// @vitest-environment jsdom
// Add data: how a checked dataset is sent (a file as the file, a form as its payload), what the screen says when the
// checks fail on saving, a file chosen for another kind, a failed load, and file errors in plain words.
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it } from 'vitest'
import { AuthProvider } from '../auth/AuthContext'
import { type Routes, callsTo, CONFIG, mockApi, USERS } from '../test/mockApi'
import DbAdd from './DbAdd'

const OPTIONS = {
  kinds: ['process', 'bom', 'grid'], licences: ['CC-BY-4.0'], tiers: [1, 2, 3], flow_kinds: ['technosphere', 'elementary'],
  gapfill_levels: [{ level: 1, label: 'Indian data for the state' }],
  bom: { segments: ['compact-car'], powertrains: ['BEV'], lab_energy_units: ['kWh/km'], lab_cycles: ['MIDC'], components: ['body'],
    origins: ['domestic'], mass_balance_tolerance: 0.05, lab_energy_ranges: [] },
  grid: { scenarios: ['baseline'], charging_profiles: ['home_night'], year_min: 2020, year_max: 2050 },
  max_payload_bytes: 2_000_000, max_upload_bytes: 5_000_000,
}
const STATES = [{ code: 'MH', name: 'Maharashtra' }]
const PASSED = { kind: 'process', submitter: USERS.admin.email, passed: true, dq_proposed: 2,
  checks: [{ check: 'semantic', passed: true, message: 'units OK' }], payload: { template_version: '1.0', processes: [] } }

function renderAdd(api: Routes = {}, user: unknown = USERS.admin, config: object = CONFIG) {
  const f = mockApi({ 'GET /auth/me': { user }, 'GET /auth/config': config, 'GET /contribute/options': OPTIONS, 'GET /states': STATES, ...api })
  render(<MemoryRouter initialEntries={['/db/add']}><AuthProvider><DbAdd /></AuthProvider></MemoryRouter>)
  return f
}

const radio = (name: RegExp) => screen.getByRole('radio', { name })
const button = (name: string) => screen.getByRole('button', { name }) as HTMLButtonElement
const chooseFile = (name = 'process.xlsx') => {
  const input = document.getElementById('add-file') as HTMLInputElement
  fireEvent.change(input, { target: { files: [new File(['x'.repeat(2048)], name)] } })
}

async function toUpload(kind = /A process/) {
  await screen.findByRole('heading', { name: 'What would you like to add?' })
  fireEvent.click(radio(kind))
  fireEvent.click(button('Next'))
  fireEvent.click(radio(/Upload a file/))
}

beforeEach(() => sessionStorage.clear())

describe('DbAdd', () => {
  it('sends an uploaded file as the file (POST /contribute, 5 MB), not as JSON (2 MB)', async () => {
    const f = renderAdd({ 'POST /contribute/check': PASSED, 'POST /contribute': { id: 7, kind: 'process', status: 'checks_passed', submitter: USERS.admin.email } })
    await toUpload()
    chooseFile()
    fireEvent.click(button('Check it'))
    await screen.findByText('All 1 check passed')
    fireEvent.click(button('Send for review'))
    expect(await screen.findByRole('heading', { name: 'Sent for review' })).toBeTruthy()
    expect(callsTo(f, 'POST /contribute/json')).toHaveLength(0)
    const [sent] = callsTo(f, 'POST /contribute')
    const body = sent.init?.body as FormData
    expect(body).toBeInstanceOf(FormData)
    expect(body.get('kind')).toBe('process')
    expect((body.get('file') as File).name).toBe('process.xlsx')
  })

  it('sends a filled form as exactly the payload that was checked', async () => {
    const f = renderAdd({ 'POST /contribute/check': PASSED, 'POST /contribute/json': { id: 8, kind: 'process', status: 'checks_passed', submitter: USERS.admin.email } })
    await screen.findByRole('heading', { name: 'What would you like to add?' })
    fireEvent.click(radio(/A process/))
    fireEvent.click(button('Next'))
    fireEvent.click(button('Check it'))
    await screen.findByText('All 1 check passed')
    fireEvent.click(button('Send for review'))
    await screen.findByRole('heading', { name: 'Sent for review' })
    expect(callsTo(f, 'POST /contribute')).toHaveLength(0)
    expect(callsTo(f, 'POST /contribute/json')[0].body).toEqual({ kind: 'process', payload: PASSED.payload })
  })

  it('does not say "Sent for review" when the checks fail as it is saved', async () => {
    renderAdd({
      'POST /contribute/check': PASSED,
      'POST /contribute/json': { id: 9, kind: 'process', status: 'checks_failed', submitter: USERS.admin.email,
        checks: [{ check: 'unique_id', passed: false, message: "process 'p.x' already in the catalogue" }] },
    })
    await screen.findByRole('heading', { name: 'What would you like to add?' })
    fireEvent.click(radio(/A process/))
    fireEvent.click(button('Next'))
    fireEvent.click(button('Check it'))
    await screen.findByText('All 1 check passed')
    fireEvent.click(button('Send for review'))
    expect(await screen.findByText(/Saved as submission #9, but the checks no longer pass/)).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'Sent for review' })).toBeNull()
    expect(screen.getByText("process 'p.x' already in the catalogue")).toBeTruthy()
    expect(button('Send for review').disabled).toBe(true)
  })

  it('drops a file chosen for one kind when another kind is picked', async () => {
    renderAdd()
    await toUpload()
    chooseFile()
    expect(screen.getByText(/process\.xlsx, 2 KB/)).toBeTruthy()
    expect(button('Check it').disabled).toBe(false)
    fireEvent.click(button('Back'))
    fireEvent.click(radio(/Grid factors/))
    fireEvent.click(button('Next'))
    expect(screen.queryByText(/process\.xlsx/)).toBeNull()
    expect(button('Check it').disabled).toBe(true)
  })

  it('shows an error, not an endless spinner, when the list of states cannot be loaded', async () => {
    renderAdd({ 'GET /states': { status: 500, body: { detail: 'pool timeout' } } })
    expect(await screen.findByRole('alert')).toBeTruthy()
    expect(screen.getByText('Something went wrong on the server.')).toBeTruthy()
    expect(screen.getByText('Try again in a moment.')).toBeTruthy()
    expect(screen.queryByText(/Opening the form/)).toBeNull()
  })

  it('explains a file that could not be read in plain words, without the HTTP code', async () => {
    renderAdd({ 'POST /contribute/check': { status: 422, body: { detail: "could not read the template: 'year'" } } })
    await toUpload()
    chooseFile()
    fireEvent.click(button('Check it'))
    const alert = await screen.findByRole('alert')
    expect(alert.querySelector('strong')?.textContent).toBe('Something needed is empty in the file.')
    expect(alert.textContent).not.toMatch(/422|Request failed/)
    // the server's own words stay available under Details
    await waitFor(() => expect(alert.querySelector('details code')?.textContent).toBe("could not read the template: 'year'"))
  })

  it('lets an editor add data, and says an admin reviews it', async () => {
    renderAdd({ 'POST /contribute/check': PASSED, 'POST /contribute/json': { id: 10, kind: 'process', status: 'checks_passed', submitter: 'Esha Editor (#3)' } }, USERS.editor)
    await screen.findByRole('heading', { name: 'What would you like to add?' })
    await waitFor(() => expect(screen.getByText(/an admin approves it before it is published/)).toBeTruthy())
    fireEvent.click(radio(/A process/))
    fireEvent.click(button('Next'))
    fireEvent.click(button('Check it'))
    await screen.findByText('All 1 check passed')
    fireEvent.click(button('Send for review'))
    await screen.findByRole('heading', { name: 'Sent for review' })
    expect(screen.getByText(/An admin now reviews it/)).toBeTruthy()
  })

  it('during read-only maintenance an editor can fill in the form but not check or send it', async () => {
    const f = renderAdd({}, USERS.editor, { ...CONFIG, read_only: true })
    await screen.findByRole('heading', { name: 'What would you like to add?' })
    expect(await screen.findByText(/Checking and sending are paused while the database is in read-only maintenance/)).toBeTruthy()
    fireEvent.click(radio(/A process/))
    fireEvent.click(button('Next'))
    const check = button('Check it')
    expect(check.disabled).toBe(true)
    expect(check.title).toBe('The database is in read-only maintenance. Try again later.')
    fireEvent.click(check)
    expect(callsTo(f, 'POST /contribute/check')).toHaveLength(0)
  })

  it('during read-only maintenance an admin keeps working', async () => {
    renderAdd({}, USERS.admin, { ...CONFIG, read_only: true })
    await screen.findByRole('heading', { name: 'What would you like to add?' })
    fireEvent.click(radio(/A process/))
    fireEvent.click(button('Next'))
    expect(button('Check it').disabled).toBe(false)
    expect(screen.queryByText(/read-only maintenance/)).toBeNull()
  })
  it('clears the form only after asking, and shows the chosen file with its size in plain units', async () => {
    renderAdd()
    await screen.findByRole('heading', { name: 'What would you like to add?' })
    fireEvent.click(radio(/A process/))
    fireEvent.click(button('Next'))
    fireEvent.click(radio(/Fill it in here/))
    fireEvent.click(radio(/A new source/))
    fireEvent.change(screen.getByLabelText('Title'), { target: { value: 'Steel survey' } })
    fireEvent.click(button('Clear the form'))
    fireEvent.click(button('Cancel'))
    expect((screen.getByLabelText('Title') as HTMLInputElement).value).toBe('Steel survey')
    fireEvent.click(button('Clear the form'))
    fireEvent.click(button('Clear'))
    expect(screen.queryByLabelText('Title')).toBeNull()
    fireEvent.click(radio(/Upload a file/))
    chooseFile()
    expect(screen.getByText('process.xlsx, 2 KB (up to 5 MB)')).toBeTruthy()
  })
})
