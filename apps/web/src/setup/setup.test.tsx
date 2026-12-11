import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '@/App'
import type { Schema } from '@/api/client'
import { CSRF_HEADER } from '@/api/http'

const session = { user: { id: 'demo' }, csrf_token: 'setup-csrf' }
const profile = { timezone: 'America/Argentina/Cordoba', locale: 'es-AR', units: 'metric' }
const version: Schema['PlanVersionView'] = {
  id: 'plan-version', plan_id: 'my-plan', effective_from: '2026-12-12', effective_until: null,
  source: 'professional', timezone: profile.timezone, instructions: 'Indicaciones de prueba',
  meal_slots: [{ id: 'slot-id', key: 'breakfast', label: 'Desayuno', local_time: '08:00:00', position: 0, required: true }],
  variants: {
    training: { targets_by_slot: { breakfast: { PROT: null, CHO: { min: '0', max: '0', weight: '1' } } } },
    rest: { targets_by_slot: { breakfast: { PROT: { min: '0.5', max: '1', weight: '2' } } } },
  },
}
const entry: Schema['EquivalenceView'] = {
  id: 'my-equivalence',
  archived_at: null,
  current_version: {
    id: 'eq-version', equivalence_id: 'my-equivalence', revision: 3, created_at: '2026-12-11T12:00:00Z',
    name: 'Papa', preparation: 'Al horno', reference_quantity: { amount: '100', unit: 'g' },
    scaling: 'linear', composite_method: 'not_compound', source: 'professional', allergen_status: 'unknown',
    blocks: { CHO: '1.5' },
  },
}
const entryPath = '/api/v1/equivalences/my-equivalence'
const detailPath = '/plan/equivalencias/my-equivalence'
const dayPath = '/api/v1/days/2026-12-15'

type Routes = Record<string, Response | (() => Response)>
function mockApi(routes: Routes = {}) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, options) => {
    const path = String(url)
    const method = options?.method ?? 'GET'
    if (path === '/auth/session' && !routes['GET /auth/session']) return Response.json(session)
    const result = routes[`${method} ${path}`]
    if (!result) throw new Error(`Unexpected request: ${method} ${path}`)
    return typeof result === 'function' ? result() : result.clone()
  })
}

function requestFor(fetch: ReturnType<typeof mockApi>, method: string, path: string) {
  return fetch.mock.calls.find(([url, options]) => url === path && options?.method === method)?.[1]
}

function renderAt(path: string) {
  render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
}

function fill(label: string, value: string, scope: Pick<typeof screen, 'getByLabelText'> = screen) {
  fireEvent.change(scope.getByLabelText(label, { exact: true }), { target: { value } })
}

afterEach(cleanup)

describe('plan setup', () => {
  it('links an empty account to setup and displays the saved variant targets', async () => {
    mockApi({
      'GET /api/v1/plans': Response.json([]),
      'GET /api/v1/plans/active': new Response(null, { status: 404 }),
      'POST /api/v1/plans': Response.json(version, { status: 201 }),
      'GET /api/v1/plans/my-plan/versions/plan-version': Response.json(version),
    })
    renderAt('/plan')
    expect(await screen.findByText('Todavía no cargaste tu plan.')).toBeDefined()
    fireEvent.click(screen.getByRole('link', { name: 'Crear plan' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Crear plan' }))
    expect(await screen.findByText('No prescrito')).toBeDefined()
    expect(screen.getByText('0 a 0 · peso 1')).toBeDefined()
    expect(screen.getByText('0,5 a 1 · peso 2')).toBeDefined()
    expect(screen.getByText('Indicaciones de prueba')).toBeDefined()
  })

  it('validates precise decimals and submits distinct missing, null and zero targets', async () => {
    const fetch = mockApi({
      'POST /api/v1/plans': Response.json(version, { status: 201 }),
      'GET /api/v1/plans/my-plan/versions/plan-version': Response.json(version),
    })
    renderAt('/plan/nuevo')
    const meal = within(await screen.findByRole('group', { name: 'Comida 1' }))
    const training = within(meal.getByText('Entrenamiento', { selector: 'summary' }).closest('details')!)
    const rest = within(meal.getByText('Descanso', { selector: 'summary' }).closest('details')!)
    fill('Objetivo PROT', 'unprescribed', training)
    fill('Objetivo CHO', 'range', training)
    fill('Mínimo CHO', '0,000000000001', training)
    fill('Máximo CHO', '0', training)
    fireEvent.click(screen.getByRole('button', { name: 'Crear plan' }))
    expect(await screen.findByText('El máximo tiene que ser igual o mayor que el mínimo.')).toBeDefined()
    expect(requestFor(fetch, 'POST', '/api/v1/plans')).toBeUndefined()

    fill('Mínimo CHO', '0', training)
    fill('Objetivo PROT', 'range', rest)
    fill('Mínimo PROT', '0,25', rest)
    fill('Máximo PROT', '0,5', rest)
    fireEvent.click(screen.getByRole('button', { name: 'Crear plan' }))
    await screen.findByRole('heading', { name: 'Versión del plan' })

    const request = requestFor(fetch, 'POST', '/api/v1/plans')
    expect(new Headers(request?.headers).get(CSRF_HEADER)).toBe(session.csrf_token)
    expect(request).toMatchObject({ credentials: 'same-origin', cache: 'no-store', redirect: 'error' })
    const payload: Schema['PlanVersionInput'] = JSON.parse(String(request?.body))
    expect(payload.meal_slots.at(-1)).toMatchObject({ key: 'dessert', required: false, position: 4 })
    expect(payload.variants.training.targets_by_slot.breakfast).toEqual({
      PROT: null, CHO: { min: '0', max: '0', weight: '1' },
    })
    expect(payload.variants.rest.targets_by_slot.breakfast.PROT).toEqual({ min: '0.25', max: '0.5', weight: '1' })
  })

  it('prefills a new version from the latest saved version and preserves the slot key when renamed', async () => {
    const fetch = mockApi({
      'GET /api/v1/plans/my-plan/versions': Response.json([version]),
      'GET /api/v1/plans/my-plan/versions/plan-version': Response.json(version),
      'POST /api/v1/plans/my-plan/versions': Response.json(version, { status: 201 }),
    })
    renderAt('/plan/my-plan/nueva-version')
    const meal = await screen.findByLabelText('Nombre de la comida')
    expect((meal as HTMLInputElement).value).toBe('Desayuno')
    fireEvent.change(meal, { target: { value: 'Desayuno temprano' } })
    fill('Fecha de inicio', '2026-12-15')
    fireEvent.click(screen.getByRole('button', { name: 'Guardar nueva versión' }))
    await screen.findByRole('heading', { name: 'Versión del plan' })

    const request = requestFor(fetch, 'POST', '/api/v1/plans/my-plan/versions')
    expect(JSON.parse(String(request?.body))).toMatchObject({
      effective_from: '2026-12-15', meal_slots: [{ key: 'breakfast', label: 'Desayuno temprano' }],
      variants: version.variants,
    })
  })
})

describe('equivalence setup', () => {
  it('searches by text and block and opens the corresponding revision', async () => {
    const fetch = mockApi({
      'GET /api/v1/equivalences?include_archived=false': Response.json([]),
      'GET /api/v1/equivalences/search?q=papa&block=CHO': Response.json([{
        id: entry.id, archived_at: null, name: 'Papa', preparation: 'Al horno', current_version_id: 'eq-version', revision: 3, blocks: { CHO: '1.5' },
      }]),
      [`GET ${entryPath}`]: Response.json(entry),
      [`GET ${entryPath}/versions`]: Response.json([entry.current_version]),
      [`GET ${entryPath}/versions/eq-version`]: Response.json(entry.current_version),
    })
    renderAt('/plan/equivalencias')
    await screen.findByText('Todavía no cargaste equivalencias.')
    fill('Buscar equivalencias vigentes', 'papa')
    fill('Filtrar por bloque', 'CHO')
    fireEvent.click(screen.getByRole('button', { name: 'Buscar' }))
    fireEvent.click(await screen.findByRole('link', { name: /Papa/ }))
    fireEvent.click(await screen.findByRole('link', { name: 'Versión 3 · 11/12/2026' }))
    expect(await screen.findByText('1,5')).toBeDefined()
    expect(new Headers(requestFor(fetch, 'GET', '/api/v1/equivalences/search?q=papa&block=CHO')?.headers).has(CSRF_HEADER)).toBe(false)
  })

  it('validates household measures and submits an alias and optional nutrients to the server', async () => {
    const fetch = mockApi({
      'POST /api/v1/equivalences': Response.json(entry, { status: 201 }),
      [`GET ${entryPath}`]: Response.json(entry),
      [`GET ${entryPath}/versions`]: Response.json([entry.current_version]),
    })
    renderAt('/plan/equivalencias/nueva')
    const name = await screen.findByLabelText('Nombre')
    fireEvent.change(name, { target: { value: 'Papa' } })
    fill('Preparación', 'Al horno')
    fill('Unidad de referencia', 'household')
    fill('Cantidad de referencia', '1,5')
    fireEvent.click(screen.getByRole('button', { name: 'Crear equivalencia' }))
    await waitFor(() => expect(screen.getByLabelText('Descripción de la medida casera').getAttribute('aria-invalid')).toBe('true'))
    expect(requestFor(fetch, 'POST', '/api/v1/equivalences')).toBeUndefined()

    fill('Descripción de la medida casera', 'Taza')
    fill('Masa de la medida casera (g)', '100')
    fill('Código de origen para CHO', 'VEG_C')
    fill('CHO', '1,5')
    fill('PROT', '0')
    fireEvent.click(screen.getByText('Nutrientes por 100 g', { selector: 'summary' }))
    fireEvent.click(screen.getByLabelText('Cargar fibra (g)'))
    fill('Fuente de fibra (g)', 'Etiqueta')
    fireEvent.click(screen.getByRole('button', { name: 'Crear equivalencia' }))
    await screen.findByRole('heading', { name: 'Equivalencia' })

    const payload = JSON.parse(String(requestFor(fetch, 'POST', '/api/v1/equivalences')?.body))
    expect(payload).toMatchObject({
      blocks: { VEG_C: '1.5', PROT: '0', VEG_A: null },
      reference_quantity: { amount: '1.5', unit: 'household', household_description: 'Taza', household_mass_g: '100' },
      nutrients_per_100g: { fiber_g: { amount: null, source: 'Etiqueta' } },
    })
    expect(payload.blocks).not.toHaveProperty('CHO')
  })

  it('pins a recipe ingredient version and sends the base revision', async () => {
    const ingredientVersion = 'b23af6d3-9df7-4bd7-95b5-9eb4988eaafa'
    const ingredient = { ...entry.current_version, id: ingredientVersion, equivalence_id: 'oil', name: 'Aceite' }
    const fetch = mockApi({
      [`GET ${entryPath}`]: Response.json(entry),
      [`GET ${entryPath}/versions`]: Response.json([entry.current_version]),
      [`POST ${entryPath}/versions`]: Response.json(entry, { status: 201 }),
      'GET /api/v1/equivalences?include_archived=true': Response.json([{
        id: 'oil', name: 'Aceite', preparation: 'Crudo', current_version_id: ingredientVersion, archived_at: null,
      }]),
      'GET /api/v1/equivalences/oil/versions': Response.json([ingredient]),
      [`GET /api/v1/equivalences/oil/versions/${ingredientVersion}`]: Response.json(ingredient),
    })
    renderAt(`${detailPath}/nueva-version`)
    const name = await screen.findByLabelText('Nombre')
    expect((name as HTMLInputElement).value).toBe('Papa')
    fill('Composición', 'recipe_ingredients')
    fireEvent.click(screen.getByRole('button', { name: 'Guardar nueva versión' }))
    expect(await screen.findByText('Agregá al menos un ingrediente.')).toBeDefined()
    fireEvent.click(screen.getByRole('button', { name: 'Agregar ingrediente' }))
    fireEvent.change(await screen.findByLabelText('Equivalencia del ingrediente'), { target: { value: 'oil' } })
    fill('Cantidad del ingrediente', '15')
    fill('Aceite', 'added')
    await screen.findByText('Porción de referencia: 100 · g')
    fireEvent.click(screen.getByRole('button', { name: 'Guardar nueva versión' }))
    await screen.findByRole('heading', { name: 'Equivalencia' })

    expect(JSON.parse(String(requestFor(fetch, 'POST', `${entryPath}/versions`)?.body))).toMatchObject({
      base_revision: 3, blocks: null, ingredients: [{ equivalence_version_id: ingredientVersion, quantity: '15', oil: 'added' }],
    })
  })

  it('keeps the current version visible after confirming archive', async () => {
    const fetch = mockApi({
      [`GET ${entryPath}`]: Response.json(entry),
      [`GET ${entryPath}/versions`]: Response.json([entry.current_version]),
      [`POST ${entryPath}/archive`]: new Response(null, { status: 204 }),
    })
    renderAt(detailPath)
    fireEvent.click(await screen.findByRole('button', { name: 'Archivar equivalencia' }))
    expect(requestFor(fetch, 'POST', `${entryPath}/archive`)).toBeUndefined()
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar archivo' }))
    expect(await screen.findByText('Equivalencia archivada.')).toBeDefined()
    expect(screen.getByRole('heading', { name: 'Papa' })).toBeDefined()
  })
})

describe('calendar and settings', () => {
  it('saves the weekday pattern and clears a date override with null', async () => {
    const fetch = mockApi({
      'GET /api/v1/training-calendar': Response.json({ training_weekdays: ['monday'] }),
      'PUT /api/v1/training-calendar': Response.json({ training_weekdays: ['monday', 'friday'] }),
      [`GET ${dayPath}/variant`]: Response.json({ date: '2026-12-15', variant: 'training', overridden: true }),
      [`PUT ${dayPath}/variant`]: Response.json({ date: '2026-12-15', variant: 'rest', overridden: false }),
    })
    renderAt('/plan/calendario')
    fireEvent.click(await screen.findByLabelText('Viernes'))
    fireEvent.click(screen.getByRole('button', { name: 'Guardar semana' }))
    expect(await screen.findByText('Cambios guardados.')).toBeDefined()
    expect(JSON.parse(String(requestFor(fetch, 'PUT', '/api/v1/training-calendar')?.body))).toEqual({
      training_weekdays: ['monday', 'friday'],
    })

    fill('Fecha de la excepción', '2026-12-15')
    fireEvent.change(await screen.findByLabelText('Variante para esta fecha'), { target: { value: 'weekly' } })
    fireEvent.click(screen.getByRole('button', { name: 'Guardar variante' }))
    expect(await screen.findByText('15/12/2026 · Descanso · Patrón semanal')).toBeDefined()
    expect(JSON.parse(String(requestFor(fetch, 'PUT', `${dayPath}/variant`)?.body))).toEqual({ variant: null, re_evaluate: false })
  })

  it('shows the before and after comparisons before confirming a re-evaluation', async () => {
    let writes = 0
    const result = { block: 'CHO', observed: '1', target: { min: '2', max: '2', weight: '1' }, deficit: '1', excess: '0', state: 'below' }
    const fetch = mockApi({
      'GET /api/v1/training-calendar': Response.json({ training_weekdays: [] }),
      [`GET ${dayPath}/variant`]: Response.json({ date: '2026-12-15', variant: 'rest', overridden: false }),
      [`PUT ${dayPath}/variant`]: () => ++writes === 1
        ? Response.json({ fields: { re_evaluate: 'required' } }, { status: 409 })
        : Response.json({ date: '2026-12-15', variant: 'training', overridden: true }),
      [`GET ${dayPath}`]: Response.json({ slots: [{ key: 'lunch', label: 'Almuerzo' }] }),
      [`GET ${dayPath}/re-evaluation?variant=training`]: Response.json({
        date: '2026-12-15', current_variant: 'rest', proposed_variant: 'training',
        meals: [{ meal_id: 'meal-id', slot: 'lunch', current_variant: 'rest',
          current: [{ ...result, target: null, deficit: null, excess: null, state: 'not_prescribed' }], proposed: [result] }],
      }),
    })
    renderAt('/plan/calendario')
    await screen.findByRole('heading', { name: 'Calendario de entrenamiento' })
    fill('Fecha de la excepción', '2026-12-15')
    fireEvent.change(await screen.findByLabelText('Variante para esta fecha'), { target: { value: 'training' } })
    fireEvent.click(screen.getByRole('button', { name: 'Guardar variante' }))
    const preview = within(await screen.findByRole('region', { name: 'Vista previa de la reevaluación' }))
    expect(preview.getByRole('heading', { name: 'Almuerzo' })).toBeDefined()
    expect(preview.getByText(/Faltan 1/)).toBeDefined()
    expect(writes).toBe(1)

    fireEvent.click(screen.getByRole('button', { name: 'Confirmar cambio y reevaluar' }))
    expect(await screen.findByText('15/12/2026 · Entrenamiento · Excepción')).toBeDefined()
    const requests = fetch.mock.calls.filter(([url, init]) => url === `${dayPath}/variant` && init?.method === 'PUT')
    expect(JSON.parse(String(requests[1][1]?.body))).toEqual({ variant: 'training', re_evaluate: true })
  })

  it('validates the locale and preserves profile entries after a failed save', async () => {
    let writes = 0
    const fetch = mockApi({
      'GET /api/v1/profile': Response.json(profile),
      'PUT /api/v1/profile': () => ++writes === 1 ? new Response(null, { status: 503 })
        : Response.json({ ...profile, locale: 'es-UY', units: 'imperial' }),
    })
    renderAt('/mas/configuracion')
    fireEvent.change(await screen.findByLabelText('Configuración regional'), { target: { value: 'es_uy' } })
    fireEvent.click(screen.getByRole('button', { name: 'Guardar perfil' }))
    expect(await screen.findByText('Usá un código como es-AR.')).toBeDefined()
    expect(requestFor(fetch, 'PUT', '/api/v1/profile')).toBeUndefined()

    fill('Configuración regional', 'es-UY')
    fill('Unidades', 'imperial')
    fireEvent.click(screen.getByRole('button', { name: 'Guardar perfil' }))
    expect(await screen.findByText(/No pudimos guardar los cambios/)).toBeDefined()
    expect((screen.getByLabelText('Unidades') as HTMLSelectElement).value).toBe('imperial')
    fireEvent.click(screen.getByRole('button', { name: 'Guardar perfil' }))
    expect(await screen.findByText('Cambios guardados.')).toBeDefined()
  })

  it.each([true, false])('resumes the profile after reauthentication, same account %s', async (sameAccount) => {
    const fetch = mockApi({
      'GET /auth/csrf': Response.json({ csrf_token: 'login-csrf' }),
      'POST /auth/dev-login': Response.json(session),
      'GET /api/v1/profile': Response.json(profile),
      'PUT /api/v1/profile': new Response(null, { status: 401 }),
    })
    fetch.mockResolvedValueOnce(Response.json(session))
    renderAt('/mas/configuracion')
    fireEvent.change(await screen.findByLabelText('Configuración regional'), { target: { value: 'es-UY' } })
    fireEvent.click(screen.getByRole('button', { name: 'Guardar perfil' }))
    const signIn = await screen.findByRole('heading', { name: 'Iniciá sesión' })
    expect(document.activeElement).toBe(signIn)
    expect(screen.queryByRole('textbox', { name: 'Configuración regional' })).toBeNull()
    const originalFetch = fetch.getMockImplementation()
    fetch.mockImplementation(async (url, init) => url === '/auth/session'
      ? Response.json({ user: { id: sameAccount ? 'demo' : 'other' }, csrf_token: 'fresh-csrf' })
      : originalFetch!(url, init))
    fireEvent.change(await screen.findByLabelText('Nombre de usuario'), { target: { value: 'demo' } })
    fireEvent.click(screen.getByRole('button', { name: 'Ingresar' }))
    const locale = await screen.findByRole('textbox', { name: 'Configuración regional' })
    expect((locale as HTMLInputElement).value).toBe(sameAccount ? 'es-UY' : 'es-AR')
  })
})
