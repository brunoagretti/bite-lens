import { useCallback, useId } from 'react'
import { Link, useSearchParams } from 'react-router'
import { responseData, type Schema } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { useSession } from '@/session/session-context'
import { copy } from '@/strings'
import { formatDate, formatDecimal, localDate, variantLabels } from '@/setup/fields'
import { LoadError, Loading, SetupPage, TextField } from '@/setup/SetupUI'
import { useResource } from '@/setup/useResource'
import { QuestionSummary } from '@/logging/mealFacts'
import { amount, dayUrl, mealUrl, slotStates, verdictStates } from '@/logging/mealFields'
import { useToday } from '@/logging/useDiaryDay'
import { addDays, dayName, dayStates, mondayOf, patternStatement, plural, ratio } from './summaryFields'

type Week = Schema['WeekSummaryView']
type Labels = (key: string, versionId?: string | null) => string

const verdictOrder = ['on_plan', 'minor_deviation', 'off_plan', 'pending', 'computing', 'failed', 'stale'] as const satisfies readonly Schema['VerdictState'][]
const linkClass = 'inline-flex min-h-[44px] items-center font-medium text-primary underline'

// The week carries slot keys. Only look up versions referenced by its days so later renames do not
// relabel a day in the past. A failed lookup leaves its key available.
function useSlotLabels(week: Week): Labels {
  const { setup: { client } } = useSession()
  const load = useCallback(async (signal: AbortSignal) => {
    const ids = new Set(week.days.map(({ plan_version_id }) => plan_version_id).filter((id) => id !== null))
    if (!ids.size) return []
    const plans = responseData(await client.GET('/api/v1/plans', { signal }))
    const lists = await Promise.allSettled(plans.map(({ id }) => client.GET('/api/v1/plans/{plan_id}/versions', {
      params: { path: { plan_id: id } }, signal,
    }).then(responseData)))
    const summaries = lists.flatMap((result) => result.status === 'fulfilled' ? result.value : [])
    const details = await Promise.allSettled(summaries.filter(({ id }) => ids.has(id)).map(({ id, plan_id }) =>
      client.GET('/api/v1/plans/{plan_id}/versions/{version_id}', {
        params: { path: { plan_id, version_id: id } }, signal,
      }).then(responseData)))
    return details.flatMap((result) => result.status === 'fulfilled' ? [result.value] : [])
  }, [client, week])
  const { state } = useResource(load)
  const versions = state.status === 'ready'
    ? [...state.data].sort((left, right) => right.effective_from.localeCompare(left.effective_from)) : []
  return (key, versionId) => {
    if (versionId !== undefined) {
      return versions.find(({ id }) => id === versionId)?.meal_slots.find((slot) => slot.key === key)?.label ?? key
    }
    return versions.flatMap(({ meal_slots }) => meal_slots).find((slot) => slot.key === key)?.label ?? key
  }
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  const id = useId()
  return <section aria-labelledby={id} className="grid gap-3">
    <h2 id={id} className="text-xl font-semibold">{title}</h2>
    {children}
  </section>
}

function Coverage({ week }: { week: Week }) {
  const { coverage } = week
  if (!coverage.through) return <Card><CardContent><p>Esta semana todavía no empezó. No hay días para contar.</p></CardContent></Card>
  const inProgress = week.days.some(({ in_progress }) => in_progress)
  return <Card><CardContent className="grid gap-3">
    <p className="text-lg font-semibold">Cobertura · {ratio(coverage.numerator, coverage.denominator, 'comidas declaradas')}</p>
    <p className="text-sm">
      Cuenta las comidas confirmadas u omitidas sobre las obligatorias y las opcionales registradas, desde el lunes
      hasta el {formatDate(coverage.through)}{inProgress && ', con hoy en curso'}. Los días siguientes no suman.
    </p>
    <dl className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-1 text-sm">
      <dt>Días contados</dt><dd>{coverage.days_counted}</dd>
      <dt>Días completos</dt><dd>{coverage.days_complete}</dd>
      <dt>Días parciales</dt><dd>{coverage.days_partial}</dd>
      <dt>Días sin información</dt><dd>{coverage.days_without_information}</dd>
      <dt>Días sin plan activo</dt><dd>{coverage.days_without_plan}</dd>
      <dt>Comidas confirmadas</dt><dd>{coverage.confirmed}</dd>
      <dt>Comidas omitidas</dt><dd>{coverage.skipped}</dd>
      <dt>Comidas sin registro</dt><dd>{coverage.without_information}</dd>
      <dt>Comidas evaluables</dt><dd>{ratio(coverage.evaluable_meals, coverage.confirmed, 'confirmadas')}</dd>
    </dl>
    <p className="text-sm">
      Una comida sin registro no cuenta como cero ni como fuera del plan. Un día parcial no se promedia como un día completo.
      Evaluable significa confirmada y con todos sus bloques prescritos conocidos.
    </p>
  </CardContent></Card>
}

function Days({ week, label }: { week: Week; label: Labels }) {
  return <Section title="Días">
    <ul className="grid gap-2">
      {week.days.map((day) => <li key={day.date} className="grid gap-1 rounded-md border p-3">
        <h3><Link to={dayUrl(day.date)} className={linkClass}>{dayName(day.date)}</Link></h3>
        <p className="text-sm">
          {[
            day.in_progress && 'Hoy, en curso',
            dayStates[day.state],
            day.state !== 'no_plan' && variantLabels[day.variant],
            day.state !== 'future' && day.state !== 'no_plan'
              && `Cobertura ${ratio(day.coverage.numerator, day.coverage.denominator, 'comidas')}`,
          ].filter(Boolean).join(' · ')}
        </p>
        {day.state === 'partial' && <p className="text-sm">Faltan comidas por declarar. No se completa con ceros.</p>}
        {day.state !== 'future' && day.slots.length > 0 && <ul className="grid gap-1 text-sm" aria-label={`Comidas del ${dayName(day.date)}`}>
          {day.slots.map((slot) => <li key={slot.key}>
            {[
              `${label(slot.key, day.plan_version_id)}: ${slot.state === 'without_information' ? 'Sin registro' : slotStates[slot.state]}`,
              !slot.required && 'Opcional',
              slot.state === 'confirmed' && (slot.evaluable ? 'Evaluable' : 'No evaluable todavía'),
              slot.verdict && `Evaluación ${verdictStates[slot.verdict].toLowerCase()}`,
            ].filter(Boolean).join(' · ')}
          </li>)}
        </ul>}
      </li>)}
    </ul>
  </Section>
}

function Tendencies({ week, label }: { week: Week; label: Labels }) {
  const prescribed = week.blocks.filter(({ prescribed }) => prescribed)
  const contributions = week.blocks.filter(({ prescribed, unprescribed_contribution: value }) =>
    !prescribed && (value === null || formatDecimal(value) !== '0'))
  return <Section title="Tendencias por bloque">
    <p className="text-sm">
      Cada comida confirmada se compara con el objetivo de su turno. Los déficits y los excesos se suman por separado y
      nunca se compensan entre comidas. Las comidas omitidas o sin registro no suman.
    </p>
    {!prescribed.length && <p>Todavía no hay comidas confirmadas con bloques prescritos esta semana.</p>}
    <ul className="grid gap-3">
      {prescribed.map((block) => <li key={block.block} className="grid gap-2 rounded-md border p-3">
        <h3 className="font-semibold">{block.block}</h3>
        <p className="text-sm">
          {plural(block.evaluable, 'comida evaluable', 'comidas evaluables')}: {block.below} por debajo, {block.within} dentro
          y {block.above} por encima del objetivo.
          {block.unknown > 0 && ` ${plural(block.unknown, 'comida quedó', 'comidas quedaron')} fuera del conteo porque la cantidad era desconocida.`}
        </p>
        <dl className="grid grid-cols-[1fr_auto] gap-x-3 text-sm">
          <dt>Déficit sumado</dt><dd>{amount(block.deficit)}</dd>
          <dt>Exceso sumado</dt><dd>{amount(block.excess)}</dd>
          {block.unprescribed_contribution !== null && formatDecimal(block.unprescribed_contribution) !== '0' && <>
            <dt>Aporte en comidas sin objetivo</dt><dd>{formatDecimal(block.unprescribed_contribution)}</dd>
          </>}
        </dl>
        {block.slots.length > 0 && <ul className="grid gap-1 text-sm" aria-label={`${block.block} por turno`}>
          {block.slots.map((slot) => <li key={slot.slot}>
            <span className="font-medium">{label(slot.slot)}</span>
            {`: ${plural(slot.evaluable, 'evaluable', 'evaluables')} · ${slot.below} por debajo · ${slot.within} dentro · ${slot.above} por encima`}
            {slot.unknown > 0 && ` · ${plural(slot.unknown, 'desconocida', 'desconocidas')}`}
            {` · déficit ${formatDecimal(slot.deficit)} · exceso ${formatDecimal(slot.excess)}`}
          </li>)}
        </ul>}
      </li>)}
    </ul>
    {contributions.length > 0 && <div className="grid gap-1 text-sm">
      <h3 className="font-semibold">Bloques sin objetivo en la semana</h3>
      <ul>
        {contributions.map(({ block, unprescribed_contribution: value }) => <li key={block}>
          {block}: aporte registrado {amount(value)}, sin objetivo para comparar
        </li>)}
      </ul>
    </div>}
  </Section>
}

function Patterns({ week, label }: { week: Week; label: Labels }) {
  const rule = week.pattern_rule
  return <Section title="Patrones">
    <p className="text-sm">
      Un patrón aparece cuando un turno tiene al menos {rule.min_evaluable} comidas evaluables para un bloque y
      {' '}{rule.min_occurrences} o más quedan del mismo lado del objetivo. Cuenta lo que registraste y no indica una causa.
    </p>
    {!week.patterns.length ? <p>No hay patrones esta semana con esa regla.</p> : <ul className="grid gap-3">
      {week.patterns.map((pattern) => {
        const slot = label(pattern.slot)
        return <li key={`${pattern.block}-${pattern.slot}-${pattern.direction}`} className="grid gap-2 rounded-md border p-3">
          <h3 className="font-semibold">{patternStatement(pattern, slot)}</h3>
          <p className="text-sm">
            {pattern.direction === 'below' ? 'Déficit sumado' : 'Exceso sumado'} · {formatDecimal(pattern.amount)}
            {pattern.unknown > 0 && ` · ${plural(pattern.unknown, 'comida', 'comidas')} de ${slot} fuera del conteo porque ${pattern.block} era desconocido`}
          </p>
          <div className="text-sm">
            <p>Fechas</p>
            <ul className="flex flex-wrap gap-x-4">
              {pattern.dates.map((date) => <li key={date}><Link to={dayUrl(date)} className={linkClass}>{dayName(date)}</Link></li>)}
            </ul>
          </div>
        </li>
      })}
    </ul>}
  </Section>
}

function Verdicts({ week }: { week: Week }) {
  const total = verdictOrder.reduce((sum, state) => sum + (week.verdicts[state] ?? 0), 0)
  return <Section title="Evaluaciones automáticas">
    <p className="text-sm">Evaluación automática según tu plan. No reemplaza a tu nutricionista.</p>
    {!total ? <p>Todavía no hay comidas confirmadas esta semana.</p> : <table className="w-full text-left text-sm">
      <caption className="sr-only">Estado de la evaluación de las comidas confirmadas</caption>
      <thead><tr><th scope="col" className="py-1">Estado</th><th scope="col" className="py-1 text-right">Comidas</th></tr></thead>
      <tbody>
        {verdictOrder.map((state) => <tr key={state} className="border-t">
          <th scope="row" className="py-1 font-normal">{verdictStates[state]}</th>
          <td className="py-1 text-right">{ratio(week.verdicts[state] ?? 0, total, 'confirmadas')}</td>
        </tr>)}
      </tbody>
    </table>}
  </Section>
}

function Questions({ week, label }: { week: Week; label: Labels }) {
  if (!week.pending_questions.length) return null
  return <Section title="Preguntas pendientes">
    <ul className="grid gap-2">
      {week.pending_questions.map(({ question, date, slot, meal_id }) => <li key={question.id} className="grid gap-1 rounded-md border p-3">
        <p className="text-sm">{dayName(date)} · {label(slot)}</p>
        <QuestionSummary question={question} />
        <Link to={mealUrl(meal_id)} className={linkClass} aria-label={`Ver comida de ${label(slot)} del ${dayName(date)}`}>Ver comida</Link>
      </li>)}
    </ul>
  </Section>
}

export function WeekSummary({ week }: { week: Week }) {
  const label = useSlotLabels(week)
  return <>
    <Coverage week={week} />
    <Days week={week} label={label} />
    <Tendencies week={week} label={label} />
    <Patterns week={week} label={label} />
    <Verdicts week={week} />
    <Questions week={week} label={label} />
  </>
}

export function WeekScreen() {
  const [search, setSearch] = useSearchParams()
  const { setup: { client } } = useSession()
  const { today, profile } = useToday()
  const requested = localDate.safeParse(search.get('semana'))
  const start = requested.success ? mondayOf(requested.data) : today && mondayOf(today)
  const current = today && mondayOf(today)
  const load = useCallback(async (signal: AbortSignal) => start
    ? responseData(await client.GET('/api/v1/weeks/{start_date}', { params: { path: { start_date: start } }, signal }))
    : null, [client, start])
  const { state, retry } = useResource(load)
  const go = (date: string) => setSearch({ semana: mondayOf(date) })

  return <SetupPage title={copy.week.title} back={{
    to: start ? `/mas/historial?fecha=${start}` : '/mas/historial', label: 'Volver al historial',
  }}>
    {start && <p className="text-lg font-semibold">Del {dayName(start)} al {dayName(addDays(start, 6))}</p>}
    <nav aria-label="Elegir semana" className="grid gap-3">
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" disabled={!start} onClick={() => go(addDays(start, -7))}>Semana anterior</Button>
        <Button variant="outline" disabled={!start || !current || start >= current} onClick={() => go(addDays(start, 7))}>Semana siguiente</Button>
      </div>
      <TextField label="Ir a la semana de una fecha" type="date" value={start} max={today || undefined}
        onChange={(event) => {
          if (localDate.safeParse(event.target.value).success) go(event.target.value)
        }} />
    </nav>
    {profile.state.status === 'error' && <LoadError error={profile.state.error} retry={profile.retry} />}
    {((!start && profile.state.status === 'loading') || (!!start && state.status === 'loading')) && <Loading />}
    {start && state.status === 'error' && <LoadError error={state.error} retry={retry} />}
    {state.status === 'ready' && state.data && <WeekSummary key={start} week={state.data} />}
  </SetupPage>
}
