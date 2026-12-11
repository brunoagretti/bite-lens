import { useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router'
import { responseData, type Schema } from '@/api/client'
import { ApiError } from '@/api/http'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { useSession } from '@/session/session-context'
import { copy } from '@/strings'
import { formatDate, localDate, saveError, variantLabels } from '@/setup/fields'
import { CheckField, FormError, LoadError, Loading, SelectField, SetupPage, TextField } from '@/setup/SetupUI'
import { readPrefill, type SuggestionPrefill } from '@/summaries/summaryFields'
import { useDay, useDiaryDate } from './useDiaryDay'
import { DraftReview } from './DraftReview'
import { MealItems } from './MealItems'
import { dayUrl, listDraftItems, mealUrl, type ListedItem } from './mealFields'

function MealEntry({ day, slot, visible, prefill, onReview, onCommitted }: {
  day: Schema['DayStatusView']
  slot: Schema['SlotStatusView']
  visible: boolean
  prefill?: SuggestionPrefill
  onReview: (draft: Schema['DraftView']) => void
  onCommitted: (meal: Schema['MealView']) => void
}) {
  const { setup: { client, write } } = useSession()
  const [mode, setMode] = useState<Schema['MealMode']>(prefill ? 'before_eating' : 'consumed')
  const [entries, setEntries] = useState<ListedItem[]>(prefill?.entries ?? [])
  const [working, setWorking] = useState(false)
  const [noOil, setNoOil] = useState(prefill?.noOil ?? false)
  const [copyOpen, setCopyOpen] = useState(false)
  const [source, setSource] = useState('')
  const [skipOpen, setSkipOpen] = useState(false)
  const [skipAttempted, setSkipAttempted] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const inFlight = useRef(false)
  const skipKey = useRef<string>(undefined)
  const context = { date: day.date, slot: slot.key }
  const validSource = source === '' || (localDate.safeParse(source).success && source < day.date)

  async function run(action: () => Promise<void>) {
    if (inFlight.current) return
    inFlight.current = true
    setBusy(true)
    setError('')
    try {
      await action()
    } catch (error) {
      const fields = error instanceof ApiError ? error.fields : {}
      setError(fields.source_date === 'no_meal' ? 'No hay una comida confirmada en esa fecha. Elegí otra o ingresá los alimentos.'
        : fields.slot === 'taken' ? 'Ya se registró este turno. Volvé al día para revisar la comida.' : saveError(error))
    } finally {
      setBusy(false)
      inFlight.current = false
    }
  }

  return <div hidden={!visible}><Card><CardContent className="grid min-w-0 gap-4">
    <h2 className="text-lg font-semibold">{slot.label} · {variantLabels[day.variant]}</h2>
    <fieldset disabled={busy || skipAttempted} className="grid min-w-0 gap-4">
      <legend className="sr-only">Datos de la comida</legend>
      <SelectField label="Qué querés hacer" value={mode} onChange={(event) => {
        setMode(event.target.value === 'before_eating' ? 'before_eating' : 'consumed')
        if (prefill && event.target.value === 'consumed') setNoOil(false)
        setCopyOpen(false)
        setSkipOpen(false)
        setError('')
      }}>
        <option value="consumed">Registrar lo que comí</option>
        <option value="before_eating">Simular antes de comer</option>
      </SelectField>
      <MealItems entries={entries} onChange={setEntries} onWorkingChange={setWorking} targets={slot.targets} consumed={mode === 'consumed'} />
      <CheckField label="No agregué aceite ni aderezo al servir" checked={noOil}
        onChange={(event) => setNoOil(event.target.checked)} />
      <div><Button type="button" disabled={!entries.length || working} onClick={() => void run(async () => {
        const items = entries.map(({ item }) => item)
        onReview(responseData(await client.POST('/api/v1/meal-drafts', {
          ...write(), body: { ...context, items, mode, evidence_type: items.some(({ kind }) => kind === 'text') ? 'free_text' : 'user_entry',
            added_oil: noOil ? 'none' : null },
        })))
      })}>{mode === 'before_eating' ? 'Ver simulación' : 'Revisar borrador'}</Button></div>
      {mode === 'consumed' && <div className="grid gap-3 border-t pt-3">
        <div><Button type="button" variant="outline" aria-expanded={copyOpen} onClick={() => {
          setCopyOpen(!copyOpen)
          setSkipOpen(false)
          setError('')
        }}>Igual que ayer</Button></div>
        {copyOpen && <>
          <TextField label="Copiar desde otra fecha (opcional)" type="date" value={source}
            error={!validSource ? 'Elegí una fecha anterior a esta comida.' : undefined}
            onChange={(event) => setSource(event.target.value)} />
          <div><Button type="button" disabled={!validSource} onClick={() => void run(async () => {
            const draft = responseData(await client.POST('/api/v1/meal-drafts/same-as-yesterday', {
              ...write(), body: { ...context, source_date: source || null },
            }))
            setEntries(listDraftItems(draft))
            setNoOil(false)
            onReview(draft)
          })}>{source ? 'Copiar de la fecha elegida' : 'Copiar de ayer'}</Button></div>
        </>}
        <div><Button type="button" variant="outline" disabled={skipOpen} onClick={() => {
          setSkipOpen(true)
          setCopyOpen(false)
          setError('')
        }}>Omitir comida</Button></div>
      </div>}
    </fieldset>
    {skipOpen && <section className="grid gap-2 rounded-md border p-3" aria-label="Omitir comida">
      <p>¿Querés dejar constancia de que no comiste en este turno?</p>
      <div className="flex flex-wrap gap-2">
        <Button type="button" disabled={busy} onClick={() => void run(async () => {
          setSkipAttempted(true)
          skipKey.current ??= crypto.randomUUID()
          const params = write().params
          onCommitted(responseData(await client.POST('/api/v1/skips', {
            params: { header: { ...params.header, 'Idempotency-Key': skipKey.current } }, body: context,
          })))
        })}>{skipAttempted ? 'Reintentar omisión' : 'Confirmar omisión'}</Button>
        {!skipAttempted && <Button type="button" variant="outline" disabled={busy} onClick={() => setSkipOpen(false)}>Cancelar</Button>}
      </div>
    </section>}
    <FormError message={error} />
    {busy && <p role="status">Guardando…</p>}
  </CardContent></Card></div>
}

function LogDay({ day, requestedSlot, readOnly, prefill }: {
  day: Schema['DayStatusView']
  requestedSlot: string | null
  readOnly: boolean
  prefill?: SuggestionPrefill
}) {
  const navigate = useNavigate()
  const [, setSearch] = useSearchParams()
  const [draft, setDraft] = useState<Schema['DraftView']>()
  const available = day.slots.filter((slot) => !slot.meal_id)
  const slot = available.find((entry) => entry.key === requestedSlot) ?? (requestedSlot ? undefined : available[0])
  const onCommitted = (meal: Schema['MealView']) => void navigate(mealUrl(meal.id), { replace: true })
  if (!day.plan_version_id || !day.slots.length) return <p>No hay comidas planificadas para esta fecha.
    {' '}<Button asChild variant="link" className="p-0"><Link to="/plan">Revisá tu plan</Link></Button></p>
  if (readOnly) return <p>Elegí hoy o una fecha anterior para registrar.</p>
  if (!available.length) return <p>Todas las comidas de esta fecha ya tienen un registro.</p>

  return <>
    <SelectField label="Turno de la comida" value={slot?.key ?? ''} disabled={!!draft} onChange={(event) => {
      setSearch(new URLSearchParams({ fecha: day.date, turno: event.target.value }))
    }}>
      {!slot && <option value="">Elegí un turno disponible</option>}
      {available.map((entry) => <option key={entry.key} value={entry.key}>{entry.label} · {entry.local_time.slice(0, 5)}</option>)}
    </SelectField>
    {requestedSlot && !slot && <p>Ese turno ya no está disponible para registrar. Elegí otro turno o revisá el día.</p>}
    {slot && <MealEntry key={slot.key} day={day} slot={slot} onReview={setDraft} onCommitted={onCommitted} visible={!draft} prefill={prefill} />}
    {draft && <DraftReview key={draft.id} initial={draft} onConfirmed={onCommitted} onBack={() => setDraft(undefined)}
      onReload={() => void navigate(dayUrl(day.date), { replace: true })} />}
  </>
}

export function LoggingScreen() {
  const [search] = useSearchParams()
  const location = useLocation()
  const { state: session } = useSession()
  const slot = search.get('turno')
  const { date, today, setDate, profile } = useDiaryDate()
  const { state, retry } = useDay(date)
  const prefill = session.status === 'signed-in'
    ? readPrefill(location.state, session.session.user.id, date, slot)
    : undefined
  return <SetupPage title={copy.log.title} back={date ? { to: dayUrl(date), label: 'Volver al día' } : undefined}>
    <TextField label="Fecha de la comida" type="date" value={date} max={today || undefined} onChange={(event) => setDate(event.target.value)} />
    {profile.state.status === 'error' && <LoadError error={profile.state.error} retry={profile.retry} />}
    {(profile.state.status === 'loading' || (date && state.status === 'loading')) && <Loading />}
    {date && state.status === 'error' && <LoadError error={state.error} retry={retry} />}
    {state.status === 'ready' && state.data && today && <>
      <p className="sr-only">Registro del {formatDate(date)}</p>
      <LogDay key={prefill ? location.key : date} day={state.data} requestedSlot={slot} readOnly={date > today}
        prefill={prefill} />
    </>}
  </SetupPage>
}
