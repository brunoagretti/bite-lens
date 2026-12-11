import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import App from '@/App'
import type { Schema } from '@/api/client'

const monday = '2026-11-30'
const date = '2026-12-02'
const sunday = '2026-12-06'
const target = { min: '2', max: '3', weight: '1' }
const entry = {
  kind: 'equivalence', equivalence_version_id: 'version', quantity: { amount: '125.5', unit: 'g' },
  role: 'food', evidence: 'agent_estimate', leftovers: false,
} satisfies Schema['EquivalenceItem-Output']
const comparison = [{
  block: 'PROT', target, observed: '1.5', deficit: '0.5', excess: '0', state: 'below',
}] satisfies Schema['BlockResultView'][]
const day = {
  date, variant: 'rest', variant_snapshot: false, plan_version_id: 'plan', rules_version: 'blocks-v1',
  coverage: { numerator: 0, denominator: 1, complete: false }, blocks: [], pending_questions: [],
  slots: [{
    key: 'lunch', label: 'Almuerzo', local_time: '12:00', required: true,
    state: 'without_information', meal_id: null, origin: null, revision: null, targets: { PROT: target },
    comparison: [], verdict: null,
  }],
} satisfies Schema['DayStatusView']

function serve(path: string, handler: (url: string, init?: RequestInit) => Response) {
  const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
    const url = String(input)
    return Promise.resolve(url === '/auth/session' ? Response.json({ user: { id: 'demo' }, csrf_token: 'csrf' })
      : url === '/api/v1/profile' ? Response.json({ timezone: 'America/Argentina/Buenos_Aires' })
        : handler(url, init))
  })
  render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
  return fetchMock
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

it('opens a Monday-based week from history and shows denominators, patterns and stale verdicts', async () => {
  const week = {
    start_date: monday, end_date: sunday, today: sunday, timezone: 'America/Argentina/Buenos_Aires', rules_version: 'blocks-v1',
    coverage: {
      numerator: 3, denominator: 4, through: sunday, days_counted: 7, days_complete: 3, days_partial: 0,
      days_without_information: 1, days_without_plan: 3, confirmed: 3, skipped: 0, without_information: 1,
      evaluable_meals: 3,
    },
    days: [{
      date, state: 'partial', in_progress: false, variant: 'rest', plan_version_id: 'plan',
      coverage: { numerator: 1, denominator: 2, complete: false },
      slots: [{ key: 'lunch', required: true, state: 'confirmed', meal_id: 'meal', verdict: 'stale', evaluable: true }],
    }],
    blocks: [],
    pattern_rule: { min_evaluable: 3, min_occurrences: 2 },
    patterns: [{
      block: 'PROT', slot: 'lunch', direction: 'below', count: 2, evaluable: 3,
      unknown: 0, amount: '1', dates: [date], statement: 'PROT below target',
    }],
    verdicts: { on_plan: 2, stale: 1 }, pending_questions: [],
  } satisfies Schema['WeekSummaryView']

  serve(`/mas/historial?fecha=${date}`, (url) => {
    if (url === `/api/v1/days/${date}`) return Response.json(day)
    if (url === `/api/v1/weeks/${monday}`) return Response.json(week)
    if (url === '/api/v1/plans') return Response.json([{ id: 'p' }])
    if (url === '/api/v1/plans/p/versions') return Response.json([{ id: 'plan', plan_id: 'p' }])
    if (url === '/api/v1/plans/p/versions/plan') {
      return Response.json({ id: 'plan', effective_from: monday, meal_slots: [{ key: 'lunch', label: 'Almuerzo' }] })
    }
    return new Response(null, { status: 404 })
  })
  const link = await screen.findByRole('link', { name: 'Resumen semanal' })
  expect(link.getAttribute('href')).toBe(`/mas/semana?semana=${monday}`)
  fireEvent.click(link)
  await screen.findByText(/3 de 4 comidas declaradas/)
  await screen.findByRole('heading', { name: /PROT por debajo del objetivo en 2 de 3 comidas evaluables de Almuerzo/ })
  const staleRow = screen.getByRole('row', { name: /Desactualizado/ })
  expect(within(staleRow).getByRole('cell').textContent).toContain('1 de 3 confirmadas')
  const days = screen.getByRole('region', { name: 'Días' })
  expect(within(days).getByRole('link').getAttribute('href')).toBe(`/hoy?fecha=${date}`)
})

it('opens an engine-checked option as an editable simulation with no automatic write or confirmation', async () => {
  const suggestions = {
    date, variant: 'rest', slot: 'lunch', slot_choice: 'next_open', slot_label: 'Almuerzo', label: 'preview',
    plan_version_id: 'plan', rules_version: 'blocks-v1', candidates: 1, excluded_equivalence_ids: [],
    targets: { PROT: target }, accumulated: [], uncovered_blocks: [],
    options: [{
      rank: 1, reason: 'close to target', items: [{
        item: entry, equivalence_id: 'food', name: 'Lentejas', preparation: 'Hervidas', recipe: false,
        source: 'professional', allergen_status: 'unknown', blocks: { PROT: '1.5' },
      }], blocks: { PROT: '1.5' }, added_oil: 'none', comparison, gaps: [{ block: 'PROT', deficit: '0.5' }],
    }],
  } satisfies Schema['NextMealSuggestionsView']
  const writes = vi.fn()
  serve(`/hoy?fecha=${date}`, (url, init) => {
    if (url === `/api/v1/days/${date}`) return Response.json(day)
    if (url === `/api/v1/next-meal-suggestions?date=${date}&slot=lunch`) return Response.json(suggestions)
    if (url === '/api/v1/meal-drafts' && init?.method === 'POST') {
      writes(JSON.parse(String(init.body)))
      return Response.json({ id: 'draft', mode: 'before_eating', comparison, items: [], questions: [], pending_reasons: [] })
    }
    return new Response(null, { status: 404 })
  })
  fireEvent.click(await screen.findByRole('link', { name: 'Sugerencias para Almuerzo' }))
  await screen.findByText(/Lentejas.*125,5.*Alérgenos sin revisar/)
  expect(screen.getByText(/Bloques que faltan.*PROT 0,5/)).toBeTruthy()
  fireEvent.click(screen.getByRole('link', { name: 'Simular opción 1' }))
  const simulate = await screen.findByRole('button', { name: 'Ver simulación' })
  expect((screen.getByLabelText('Qué querés hacer') as HTMLSelectElement).value).toBe('before_eating')
  expect(writes).not.toHaveBeenCalled()
  fireEvent.click(simulate)
  await screen.findByRole('heading', { name: 'Simulación antes de comer' })
  expect(writes).toHaveBeenCalledExactlyOnceWith({
    date, slot: 'lunch', items: [entry], mode: 'before_eating', evidence_type: 'user_entry', added_oil: 'none',
  })
  expect(screen.queryByRole('button', { name: 'Confirmar comida' })).toBeNull()
})

it('offers the next open slot when an explicit slot has just been logged', async () => {
  serve(`/sugerencias?fecha=${date}&turno=lunch`, (url) => {
    if (url.includes('&slot=lunch')) return Response.json({ code: 'conflict', fields: { slot: 'taken' } }, { status: 409 })
    return Response.json({ code: 'not_found', fields: { slot: 'none_open' } }, { status: 404 })
  })
  await screen.findByText('Este turno ya tiene un registro.')
  fireEvent.click(screen.getByRole('link', { name: 'Buscar la próxima comida' }))
  await screen.findByText('Todas las comidas obligatorias de esta fecha tienen un registro.')
})
