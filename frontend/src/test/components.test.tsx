import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../api', async () => {
  const actual: any = await vi.importActual('../api')
  return { ...actual, get: vi.fn(), post: vi.fn(), put: vi.fn() }
})
import * as apiMod from '../api'
import { AuthProvider } from '../auth'
import { GapList } from '../components/clinical'
import { Confirm, Empty, ErrorState, RiskBadge, ToastProvider, pct } from '../components/ui'
import Login from '../pages/Login'

const gap = (o: any = {}) => ({ id: 1, category: 'medication_reconciliation', description: 'Medication reconciliation not completed', severity: 'high', responsible_department: 'Pharmacy', suggested_action: 'Complete it', status: 'open', ...o })

beforeEach(() => vi.clearAllMocks())

describe('Login', () => {
  it('validates before calling the API', async () => {
    render(<MemoryRouter><AuthProvider><Login /></AuthProvider></MemoryRouter>)
    await userEvent.click(screen.getByRole('button', { name: /^sign in$/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/enter your email and password/i)
    expect(apiMod.post).not.toHaveBeenCalled()
  })
  it('shows the server error for bad credentials', async () => {
    ;(apiMod.post as any).mockRejectedValue({ response: { status: 401, data: { detail: 'Incorrect email or password' } } })
    render(<MemoryRouter><AuthProvider><Login /></AuthProvider></MemoryRouter>)
    await userEvent.type(screen.getByLabelText('Email'), 'a@b.co')
    await userEvent.type(screen.getByLabelText('Password'), 'nope')
    await userEvent.click(screen.getByRole('button', { name: /^sign in$/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Incorrect email or password')
  })
  it('shows the disclaimer and brand', () => {
    render(<MemoryRouter><AuthProvider><Login /></AuthProvider></MemoryRouter>)
    expect(screen.getByText(/not an autonomous diagnostic or treatment system/i)).toBeInTheDocument()
    expect(screen.getAllByText(/Beyond Prediction/i).length).toBeGreaterThan(0)
  })
})

describe('UI primitives', () => {
  it('formats percentages and risk badges', () => {
    expect(pct(0.1234)).toBe('12.3%')
    expect(pct(null)).toBe('—')
    render(<RiskBadge cat="critical" />)
    expect(screen.getByText('critical')).toBeInTheDocument()
    render(<RiskBadge />)
    expect(screen.getByText('not scored')).toBeInTheDocument()
  })
  it('Empty and Error states render, retry works', async () => {
    const retry = vi.fn()
    render(<><Empty title="Nothing here" hint="Add one" /><ErrorState message="boom" onRetry={retry} /></>)
    expect(screen.getByText('Nothing here')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /retry/i }))
    expect(retry).toHaveBeenCalled()
  })
  it('Confirm dialog gates the action', async () => {
    const ok = vi.fn(), cancel = vi.fn()
    render(<Confirm open title="Approve plan" message="Sure?" onConfirm={ok} onCancel={cancel} />)
    await userEvent.click(screen.getByRole('button', { name: /cancel/i }))
    expect(cancel).toHaveBeenCalled(); expect(ok).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: /confirm/i }))
    expect(ok).toHaveBeenCalled()
  })
})

describe('Care Gap Radar list', () => {
  it('resolves a gap through the backend and refreshes', async () => {
    ;(apiMod.put as any).mockResolvedValue({})
    const changed = vi.fn()
    render(<ToastProvider><GapList gaps={[gap()]} onChanged={changed} /></ToastProvider>)
    await userEvent.click(screen.getByRole('button', { name: 'Resolve' }))
    await userEvent.type(screen.getByLabelText(/resolution note/i), 'done')
    await userEvent.click(screen.getByRole('button', { name: /mark resolved/i }))
    await waitFor(() => expect(apiMod.put).toHaveBeenCalledWith('/api/care-gaps/1/resolve', { note: 'done' }))
    await waitFor(() => expect(changed).toHaveBeenCalled())
  })
  it('does not offer manual resolution for clinician-approval gaps', () => {
    render(<ToastProvider><GapList gaps={[gap({ category: 'clinician_approval', description: 'Outstanding clinician approval' })]} onChanged={() => {}} /></ToastProvider>)
    expect(screen.queryByRole('button', { name: 'Resolve' })).not.toBeInTheDocument()
    expect(screen.getByText(/closes on clinician decision/i)).toBeInTheDocument()
  })
  it('requires a follow-up date input for appointment gaps', async () => {
    render(<ToastProvider><GapList gaps={[gap({ category: 'followup_appointment', description: 'Follow-up appointment not confirmed' })]} onChanged={() => {}} /></ToastProvider>)
    await userEvent.click(screen.getByRole('button', { name: 'Resolve' }))
    expect(screen.getByText(/follow-up appointment date/i)).toBeInTheDocument()
  })
})
