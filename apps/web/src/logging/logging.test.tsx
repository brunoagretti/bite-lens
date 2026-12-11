import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '@/App'
import type { Schema } from '@/api/client'

const date = '2026-12-10'
const mealId = 'b97f790d-625b-4c0d-8ec2-3fa46cb05920'
const target = { min: '2', max: '2', weight: '1' }
const fatTarget = { min: '0', max: '0', weight: '1' }
const unknownProtein = { block: 'PROT', target, observed: null, deficit: null, excess: null, state: 'unknown' } satisfies Schema['BlockResultView']
const knownFat = { block: 'FAT', target: fatTarget, observed: '0', deficit: '0', excess: '0', state: 'within' } satisfies Schema['BlockResultView']
const unprescribedFruit = { block: 'FRUIT', target: null, observed: '0.5', deficit: null, excess: null, state: 'not_prescribed' } satisfies Schema['BlockResultView']
const question = {
  id: 'oil-question', key: 'oil', code: 'OIL_UNKNOWN', item_position: null, affected_blocks: ['FAT'], blocking: true,
  answer_state: 'unanswered', answer_text: null, resolution: null,
} satisfies Schema['QuestionView']
const slot = {
  key: 'lunch', label: 'Almuerzo', local_time: '12:30', required: true, state: 'without_information', meal_id: null,
  origin: null, revision: null, targets: { PROT: target, FAT: fatTarget }, comparison: [], verdict: null,
} satisfies Schema['SlotStatusView']

function day(slots: Schema['SlotStatusView'][] = [slot]): Schema['DayStatusView'] {
  return {
    date, slots, variant: 'rest', variant_snapshot: false, plan_version_id: 'plan', pending_questions: [], rules_version: 'blocks-v1',
    coverage: { numerator: 0, denominator: 1, complete: false }, blocks: [],
  }
}

function draft(overrides: Partial<Schema['DraftView']> = {}): Schema['DraftView'] {
  return {
    id: 'draft', status: 'open', mode: 'consumed', label: 'draft', base_meal_id: null, base_revision: null,
    meal_id: null, origin: 'pwa', date, slot: 'lunch', variant: 'rest', plan_version_id: 'plan',
    rules_version: 'blocks-v1', evidence_note: null, evidence_type: 'user_entry', added_oil: null, added_oil_item: null,
    blocks: { PROT: null, FAT: '0' }, manual_blocks: {}, comparison: [unknownProtein, knownFat],
    items: [], questions: [], pending_reasons: ['unconfirmed'], created_at: date, expires_at: date,
    ...overrides,
  }
}

function meal(revision = 1): Schema['MealView'] {
  return {
    id: mealId, current_revision: revision, date, origin: 'mcp:codex', slot: 'lunch', status: 'confirmed',
    timezone: 'America/Argentina/Buenos_Aires',
    revisions: Array.from({ length: revision }, (_, index) => ({
      revision: index + 1, date, created_at: `${date}T15:00:00Z`, actor_id: 'user', draft_id: 'draft',
      origin: index ? 'pwa' : 'mcp:codex', reason: index ? 'edit' : 'confirm', variant: 'rest', slot_id: 'slot',
      mode: 'consumed', evidence_type: 'user_entry', evidence_note: null, data_source: 'items', plan_version_id: 'plan',
      rules_version: 'blocks-v1', blocks: { FAT: '0' }, items: [], questions: [], comparison: [knownFat],
      verdict: null,
    })),
  }
}

function serve(handler: (url: string, init?: RequestInit) => Response | Promise<Response>) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
    const url = String(input)
    return Promise.resolve(
      url === '/auth/session' ? Response.json({ user: { id: 'demo' }, csrf_token: 'csrf' })
        : url === '/api/v1/profile' ? Response.json({ timezone: 'America/Argentina/Buenos_Aires' })
          : handler(url, init),
    )
  })
}

function view(path: string) {
  render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
}

function click(name: string) {
  fireEvent.click(screen.getByRole('button', { name }))
}

async function enterCounts() {
  fireEvent.click(await screen.findByRole('checkbox', { name: 'PROT: bloque 1' }))
  fireEvent.change(screen.getByRole('textbox', { name: 'Cantidad de PROT' }), { target: { value: '1,5' } })
  fireEvent.change(screen.getByRole('textbox', { name: 'Cantidad de FAT' }), { target: { value: '0' } })
  click('Usar estos bloques')
}

afterEach(cleanup)

describe('logging and day review', () => {
  it('sends fractions and preserves an explicit zero alongside an unknown extra', async () => {
    const requests = vi.fn()
    serve((url, init) => {
      if (url.includes('/days/')) return Response.json(day())
      requests(JSON.parse(String(init?.body)))
      return Response.json(draft())
    })
    view(`/registrar?fecha=${date}&turno=lunch`)
    const unit = await screen.findByRole('checkbox', { name: 'PROT: bloque 1' })
    fireEvent.click(unit)
    const count = screen.getByRole<HTMLInputElement>('textbox', { name: 'Cantidad de PROT' })
    expect(count.value).toBe('1')
    fireEvent.change(count, { target: { value: '1,5' } })
    fireEvent.change(screen.getByRole('textbox', { name: 'Cantidad de FAT' }), { target: { value: '0' } })
    click('Mostrar bloques extra')
    fireEvent.click(screen.getByRole('checkbox', { name: 'No sé cuánto FRUIT' }))
    click('Usar estos bloques')
    click('Revisar borrador')
    await screen.findByRole('heading', { name: 'Revisá el borrador' })
    expect(requests).toHaveBeenCalledWith(expect.objectContaining({
      date, slot: 'lunch', items: [{ kind: 'blocks', role: 'food', blocks: { PROT: '1.5', FAT: '0', FRUIT: null } }],
    }))
  })

  it('keeps No sé on the question and sends the known total separately for manual resolution', async () => {
    const payloads: unknown[] = []
    const unknown = { ...question, answer_state: 'unknown' as const, answer_text: 'No sé' }
    serve((url, init) => {
      if (url.includes('/days/')) return Response.json(day())
      if (!url.endsWith('/answers')) return Response.json(draft({ questions: [question] }))
      payloads.push(JSON.parse(String(init?.body)))
      return Response.json(draft({ questions: payloads.length === 1 ? [unknown] : [{
        ...unknown, resolution: { kind: 'manual_blocks', covered_blocks: ['FAT'], meal_revision: null, actor_id: 'demo' },
      }] }))
    })
    view(`/registrar?fecha=${date}`)
    await enterCounts()
    click('Revisar borrador')
    fireEvent.click(await screen.findByRole('button', { name: 'No sé' }))
    fireEvent.change(await screen.findByRole('textbox', { name: 'Total de FAT' }), { target: { value: '0,5' } })
    click('Resolver con estos totales')
    await screen.findByText(/Cálculo resuelto con bloques manuales/)
    expect(payloads).toEqual([
      { answers: [{ state: 'unknown', text: 'No sé', question_id: question.id }] },
      { manual_blocks: { FAT: '0.5' }, resolve_question_ids: [question.id] },
    ])
    expect(screen.queryByRole('button', { name: 'No sé' })).toBeNull()
  })

  it('retries confirmation of the same draft with the same idempotency key after a lost response', async () => {
    const keys: (string | null)[] = []
    serve((url, init) => {
      if (url.includes('/days/')) return Response.json(day())
      if (url.endsWith('/confirm')) {
        keys.push(new Headers(init?.headers).get('Idempotency-Key'))
        return keys.length === 1 ? Promise.reject(new TypeError('Lost response')) : Response.json(meal())
      }
      if (url.startsWith('/api/v1/meals/')) return Response.json(meal())
      return Response.json(draft())
    })
    view(`/registrar?fecha=${date}`)
    await enterCounts()
    click('Revisar borrador')
    fireEvent.click(await screen.findByRole('button', { name: 'Confirmar comida' }))
    await screen.findByRole('alert')
    click('Reintentar confirmación')
    await screen.findByRole('heading', { name: 'Detalle de comida' })
    expect(keys[0]).toMatch(/^[a-f0-9-]{36}$/)
    expect(keys).toEqual([keys[0], keys[0]])
  })

  it('shows only a simulation for before eating and keeps confirmation out of the flow', async () => {
    const requests = vi.fn()
    serve((url, init) => {
      if (url.includes('/days/')) return Response.json(day())
      requests(url, JSON.parse(String(init?.body)))
      return Response.json(draft({ mode: 'before_eating', label: 'preview', pending_reasons: ['preview'] }))
    })
    view(`/registrar?fecha=${date}`)
    fireEvent.change(await screen.findByRole('combobox', { name: 'Qué querés hacer' }), { target: { value: 'before_eating' } })
    await enterCounts()
    click('Ver simulación')
    await screen.findByRole('heading', { name: 'Simulación antes de comer' })
    expect(screen.queryByRole('button', { name: /confirmar|omitir comida/i })).toBeNull()
    expect(requests).toHaveBeenCalledExactlyOnceWith('/api/v1/meal-drafts', expect.objectContaining({ mode: 'before_eating' }))
  })

  it('shows unknown, explicit zero, and unprescribed contributions before the verdict', async () => {
    const verdict = { state: 'pending', reasons: ['missing_blocks'], rules_version: 'blocks-v1' } satisfies Schema['VerdictView']
    serve(() => Response.json({ ...day([{
      ...slot, state: 'confirmed', meal_id: mealId, origin: 'mcp:codex',
      comparison: [unknownProtein, knownFat, unprescribedFruit], verdict,
    }, { ...slot, key: 'dessert', label: 'Postre', required: false, state: 'not_applicable' }]),
    coverage: { numerator: 1, denominator: 1, complete: true } }))
    view(`/hoy?fecha=${date}`)
    const facts = await screen.findByRole('list', { name: 'Diferencia por bloque' })
    const [protein, fat, fruit] = within(facts).getAllByRole('listitem')
    expect(within(protein).getAllByText('Desconocido')).toHaveLength(3)
    expect(within(fat).getAllByText('0')).toHaveLength(4)
    expect(within(fruit).getByText('No prescrito')).toBeDefined()
    expect(within(fruit).getByText('0,5')).toBeDefined()
    expect(within(fruit).queryByText('Faltan')).toBeNull()
    expect(screen.getByText(/No aplica/)).toBeDefined()
    expect(screen.getByText(/Cobertura · 1 de 1/)).toBeDefined()
    expect(facts.compareDocumentPosition(screen.getByRole('region', { name: 'Evaluación automática' }))
      & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it.each(['/edits', '/confirm'])('reloads the latest revision after a stale base on %s', async (conflictAt) => {
    let reads = 0
    serve((url, init) => {
      if (!init?.method || init.method === 'GET') return Response.json(meal(++reads))
      if (url.endsWith(conflictAt)) {
        return Response.json({ code: 'conflict', message: 'Stale base', fields: { base_revision: 'Current revision is 2' } }, { status: 409 })
      }
      return Response.json(draft({ base_meal_id: mealId, base_revision: 1 }))
    })
    view(`/comidas/${mealId}`)
    fireEvent.click(await screen.findByRole('button', { name: 'Editar comida' }))
    if (conflictAt === '/confirm') fireEvent.click(await screen.findByRole('button', { name: 'Confirmar revisión' }))
    expect((await screen.findByRole('alert')).textContent).toContain('La comida cambió')
    click('Cargar última revisión')
    await screen.findByRole('heading', { name: 'Revisión actual · 2' })
    expect(screen.getAllByText(/Revisión [12] ·/).map((node) => node.textContent?.slice(0, 10))).toEqual(['Revisión 1', 'Revisión 2'])
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull())
  })
})
