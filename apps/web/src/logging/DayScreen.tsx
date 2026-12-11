import { useCallback } from 'react'
import { Link } from 'react-router'
import { responseData, type Schema } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { useSession } from '@/session/session-context'
import { copy } from '@/strings'
import { OverrideForm } from '@/setup/CalendarScreen'
import { blocks, formatDate, formatDecimal, variantLabels } from '@/setup/fields'
import { LoadError, Loading, SetupPage, TextField } from '@/setup/SetupUI'
import { useResource } from '@/setup/useResource'
import { suggestionsUrl, weekUrl } from '@/summaries/summaryFields'
import { BlockFacts, QuestionSummary, Verdict } from './mealFacts'
import { amount, dayUrl, mealUrl, slotStates, targetRange } from './mealFields'
import { useDay, useDiaryDate } from './useDiaryDay'

function DayVariant({ day, onSaved }: { day: Schema['DayStatusView']; onSaved: () => void }) {
  const { setup: { client } } = useSession()
  const load = useCallback(async (signal: AbortSignal) => responseData(await client.GET('/api/v1/days/{date}/variant', {
    params: { path: { date: day.date } }, signal,
  })), [client, day.date])
  const { state, retry } = useResource(load)
  return <div className="grid gap-3 pt-3">
    {state.status === 'loading' && <Loading />}
    {state.status === 'error' && <LoadError error={state.error} retry={retry} />}
    {state.status === 'ready' && <OverrideForm day={state.data} onSaved={onSaved} />}
  </div>
}

function SlotCard({ slot, date, canLog, questions }: {
  slot: Schema['SlotStatusView']; date: string; canLog: boolean; questions: Schema['QuestionView'][]
}) {
  const query = new URLSearchParams({ fecha: date, turno: slot.key })
  return <Card><CardContent className="grid min-w-0 gap-3">
    <div>
      <h3 className="text-lg font-semibold">{slot.label}</h3>
      <p>{slot.local_time.slice(0, 5)} · {slotStates[slot.state]}{!slot.required && ' · Opcional'}</p>
      {slot.origin && <p className="text-sm">Origen · {slot.origin}</p>}
    </div>
    {slot.comparison.length > 0
      ? <BlockFacts comparison={slot.comparison} />
      : <dl className="grid gap-1 text-sm" aria-label="Objetivos de la comida">
        {blocks.map((block) => {
          const target = slot.targets[block]
          return <div key={block} className="flex flex-wrap gap-x-2">
            <dt className="font-medium">{block}</dt>
            <dd>{target ? `Objetivo ${targetRange(target)}` : 'No prescrito'}</dd>
            {target && slot.state === 'without_information' && <dd>· Registro pendiente</dd>}
          </div>
        })}
      </dl>}
    {questions.length > 0 && <section className="grid gap-2" aria-label="Preguntas pendientes">
      <h4 className="font-semibold">Preguntas pendientes</h4>
      <ul className="grid gap-2">
        {questions.map((question) => <li key={question.id}><QuestionSummary question={question} /></li>)}
      </ul>
    </section>}
    <Verdict verdict={slot.verdict} />
    {slot.meal_id && <div><Button asChild variant="outline">
      <Link to={mealUrl(slot.meal_id)} aria-label={`Ver comida de ${slot.label}`}>Ver comida</Link>
    </Button></div>}
    {!slot.meal_id && canLog && <div className="flex flex-wrap gap-2">
      <Button asChild><Link to={`/registrar?${query}`} aria-label={`Registrar ${slot.label}`}>Registrar</Link></Button>
      <Button asChild variant="outline">
        <Link to={suggestionsUrl(date, slot.key)} aria-label={`Sugerencias para ${slot.label}`}>Ver sugerencias</Link>
      </Button>
    </div>}
  </CardContent></Card>
}

function DailyTotals({ totals, slots }: { totals: Schema['DailyBlockView'][]; slots: Schema['SlotStatusView'][] }) {
  const pending = new Set(slots.filter(({ state }) => state === 'without_information')
    .flatMap(({ targets }) => blocks.filter((block) => targets[block])))
  const comparable = new Set(slots.flatMap(({ comparison }) => comparison
    .filter(({ deficit, excess }) => deficit !== null && excess !== null).map(({ block }) => block)))
  const contributions = new Set(slots.flatMap(({ comparison }) => comparison
    .filter(({ target, observed }) => target === null && (observed === null || formatDecimal(observed) !== '0'))
    .map(({ block }) => block)))
  return <section aria-labelledby="day-totals" className="grid gap-3">
    <h2 id="day-totals" className="text-xl font-semibold">Totales y bloques pendientes</h2>
    <p>Según lo que registraste, estas son las diferencias por bloque y los objetivos que siguen pendientes.</p>
    <ul className="grid gap-2 sm:grid-cols-2">
      {totals.map((total) => <li key={total.block} className="grid gap-1 rounded-md border p-3 text-sm">
        <h3 className="font-semibold">{total.block}</h3>
        {total.prescribed ? <>
          {comparable.has(total.block) && total.deficit !== null && <p>Déficit registrado · {formatDecimal(total.deficit)}</p>}
          {comparable.has(total.block) && total.excess !== null && <p>Exceso registrado · {formatDecimal(total.excess)}</p>}
          {pending.has(total.block) && total.pending_min !== null && total.pending_max !== null && <p>Objetivo pendiente · {
            formatDecimal(total.pending_min) === formatDecimal(total.pending_max)
              ? formatDecimal(total.pending_min)
              : `${formatDecimal(total.pending_min)} a ${formatDecimal(total.pending_max)}`
          }</p>}
          {total.complete && total.remaining_min !== null && <p>Mínimo restante · {formatDecimal(total.remaining_min)}</p>}
          {!total.complete && <p>Resultado parcial · hay cantidades desconocidas</p>}
        </> : <p>No prescrito</p>}
        {contributions.has(total.block) && <p>Aporte sin objetivo · {amount(total.unprescribed_contribution)}</p>}
      </li>)}
    </ul>
  </section>
}

export function DayScreen({ history = false }: { history?: boolean }) {
  const { date, today, profile, setDate } = useDiaryDate()
  const { state, retry } = useDay(date)
  const heading = history ? copy.history.title : copy.today.title

  return <SetupPage title={heading}>
    <TextField label={history ? 'Fecha del historial' : 'Fecha del día'} type="date" value={date} max={today || undefined}
      onChange={(event) => setDate(event.target.value)} />
    {history && date && <div><Button asChild variant="outline">
      <Link to={weekUrl(date)}>{copy.week.title}</Link>
    </Button></div>}
    {profile.state.status === 'error' && <LoadError error={profile.state.error} retry={profile.retry} />}
    {((!date && profile.state.status === 'loading') || (!!date && state.status === 'loading')) && <Loading />}
    {date && state.status === 'error' && <LoadError error={state.error} retry={retry} />}
    {state.status === 'ready' && state.data && <DayOverview key={date} day={state.data} canLog={!!today && date <= today}
      onSaved={retry} history={history} />}
  </SetupPage>
}

export function DayOverview({ day, canLog, onSaved, history = false }: {
  day: Schema['DayStatusView']; canLog: boolean; onSaved: () => void; history?: boolean
}) {
  const { coverage, slots } = day
  return <>
    <Card><CardContent className="grid gap-3">
      <h2 className="text-xl font-semibold">{formatDate(day.date)} · {variantLabels[day.variant]}</h2>
      <p>Cobertura · {coverage.numerator} de {coverage.denominator} comidas
        {coverage.denominator > 0 && (coverage.complete ? ' · Completa' : ' · Incompleta')}</p>
      {history ? <div><Button asChild variant="outline"><Link to={dayUrl(day.date)}>Abrir día</Link></Button></div>
        : <details>
          <summary className="min-h-[44px] cursor-pointer py-2 font-medium">Cambiar variante</summary>
          <DayVariant day={day} onSaved={onSaved} />
        </details>}
      {!history && canLog && slots.some(({ required, meal_id }) => required && !meal_id) && <div>
        <Button asChild variant="outline"><Link to={suggestionsUrl(day.date)}>{copy.suggestions.title}</Link></Button>
      </div>}
    </CardContent></Card>
    {!day.plan_version_id && <p>No hay un plan activo para esta fecha. <Link to="/plan"
      className="inline-flex min-h-[44px] items-center font-medium text-primary underline">Revisá tu plan</Link>.</p>}
    {day.plan_version_id && !slots.length && <p>El plan no tiene comidas para esta fecha.</p>}
    {slots.length > 0 && <>
      <section aria-labelledby="day-meals" className="grid gap-3">
        <h2 id="day-meals" className="text-xl font-semibold">Comidas</h2>
        {slots.map((slot) => <SlotCard key={slot.key} slot={slot} date={day.date} canLog={canLog}
          questions={day.pending_questions.filter((entry) => entry.slot === slot.key).map(({ question }) => question)} />)}
      </section>
      <DailyTotals totals={day.blocks} slots={slots} />
    </>}
  </>
}
