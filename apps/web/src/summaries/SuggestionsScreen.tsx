import { useCallback } from 'react'
import { Link, useSearchParams } from 'react-router'
import { responseData, type Schema } from '@/api/client'
import { ApiError } from '@/api/http'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { dayUrl, itemLabel, targetRange } from '@/logging/mealFields'
import { useToday } from '@/logging/useDiaryDay'
import { useSession } from '@/session/session-context'
import { blocks, formatDate, formatDecimal, localDate, variantLabels } from '@/setup/fields'
import { LoadError, Loading, SetupPage } from '@/setup/SetupUI'
import { useResource } from '@/setup/useResource'
import { copy } from '@/strings'
import { prefillFrom, suggestionReason, suggestionsUrl } from './summaryFields'

type Suggestions = Schema['NextMealSuggestionsView']

function Option({ option, suggestions, userId, canSimulate }: {
  option: Schema['SuggestionView']
  suggestions: Suggestions
  userId: string
  canSimulate: boolean
}) {
  const { date, slot, slot_label } = suggestions
  const query = new URLSearchParams({ fecha: date, turno: slot })
  return <Card><CardContent>
    <article className="grid gap-2" aria-label={`Opción ${option.rank}`}>
      <h3 className="text-lg font-semibold">Opción {option.rank}</h3>
      <ul className="list-disc pl-5">
        {option.items.map(({ item, name, preparation, allergen_status }) =>
          <li key={item.equivalence_version_id}>
            {itemLabel(item, name)}{preparation && ` · ${preparation}`}
            {allergen_status === 'unknown' && ' · Alérgenos sin revisar'}
          </li>
        )}
      </ul>
      <p className="text-sm">{suggestionReason(option, slot_label)}</p>
      <dl className="grid gap-1 text-sm">
        {option.comparison.filter(({ target }) => target !== null).map(({ block, observed }) =>
          <div key={block} className="flex gap-2">
            <dt className="font-medium">{block}</dt>
            <dd>{observed === null ? 'Cantidad desconocida' : formatDecimal(observed)}</dd>
          </div>
        )}
      </dl>
      {option.gaps.length > 0 && <p className="text-sm">Bloques que faltan · {
        option.gaps.map(({ block, deficit }) => `${block} ${formatDecimal(deficit)}`).join(', ')
      }</p>}
      {canSimulate && <div><Button asChild>
        <Link to={`/registrar?${query}`} state={{ suggestion: prefillFrom(option, userId, date, slot) }}
          aria-label={`Simular opción ${option.rank}`}>Simular esta opción</Link>
      </Button></div>}
    </article>
  </CardContent></Card>
}

function SuggestionResults({ suggestions, userId, canSimulate }: {
  suggestions: Suggestions
  userId: string
  canSimulate: boolean
}) {
  const { accumulated, options, targets, uncovered_blocks } = suggestions
  const previous = accumulated.filter(({ deficit, excess }) =>
    [deficit, excess].some((value) => value !== null && Number(value) !== 0))
  return <>
    <section aria-labelledby="suggestion-targets" className="grid gap-2">
      <h2 id="suggestion-targets" className="text-xl font-semibold">{suggestions.slot_label} · {variantLabels[suggestions.variant]}</h2>
      <dl className="grid grid-cols-[1fr_auto] gap-1 text-sm">
        {blocks.map((block) => {
          const target = targets[block]
          return target && <div key={block} className="contents">
            <dt>{block}</dt><dd>{targetRange(target)}</dd>
          </div>
        })}
      </dl>
    </section>
    {previous.length > 0 && <section aria-labelledby="suggestion-day-totals" className="grid gap-2 text-sm">
      <h2 id="suggestion-day-totals" className="font-semibold">Diferencias registradas en el día</h2>
      <p>Se muestran aparte. Los objetivos de este turno son los de tu plan.</p>
      <ul className="grid gap-1">
        {previous.map(({ block, deficit, excess }) => <li key={block}>
          {block}{deficit && Number(deficit) !== 0 && ` · Déficit ${formatDecimal(deficit)}`}
          {excess && Number(excess) !== 0 && ` · Exceso ${formatDecimal(excess)}`}
        </li>)}
      </ul>
    </section>}
    <section aria-labelledby="suggestion-options" className="grid gap-3">
      <h2 id="suggestion-options" className="text-xl font-semibold">Opciones</h2>
      {options.length > 0
        ? <p className="text-sm">Vista previa calculada sin aceite ni aderezo aparte de los alimentos listados.</p>
        : <p>No hay opciones que se ajusten al objetivo con tus equivalencias actuales.</p>}
      {uncovered_blocks.length > 0 && <p className="text-sm">
        Sin una equivalencia para cubrir estos bloques · {uncovered_blocks.join(', ')}
      </p>}
      {options.map((option) => <Option key={option.rank} option={option} suggestions={suggestions}
        userId={userId} canSimulate={canSimulate} />)}
    </section>
  </>
}

export function SuggestionsScreen() {
  const [search] = useSearchParams()
  const slot = search.get('turno') || undefined
  const { today, profile } = useToday()
  const requested = localDate.safeParse(search.get('fecha'))
  const date = requested.success ? requested.data : today
  const { state: session, setup: { client } } = useSession()
  const load = useCallback(async (signal: AbortSignal) => date
    ? responseData(await client.GET('/api/v1/next-meal-suggestions', { params: { query: { date, slot } }, signal }))
    : null, [client, date, slot])
  const { state, retry } = useResource(load)
  const fields = state.status === 'error' && state.error instanceof ApiError ? state.error.fields : {}
  const message = fields.date === 'no_plan' ? 'No hay un plan activo para esta fecha.'
    : fields.slot === 'none_open' ? 'Todas las comidas obligatorias de esta fecha tienen un registro.'
      : fields.slot === 'taken' ? 'Este turno ya tiene un registro.'
        : fields.slot === 'not_in_plan' ? 'Este turno no figura en el plan para esta fecha.' : undefined

  return <SetupPage title={copy.suggestions.title} back={{ to: date ? dayUrl(date) : '/hoy', label: 'Volver al día' }}>
    {date && <p>{formatDate(date)}</p>}
    {!date && profile.state.status === 'error' && <LoadError error={profile.state.error} retry={profile.retry} />}
    {!date && profile.state.status === 'loading' && <Loading />}
    {date && state.status === 'loading' && <Loading />}
    {date && state.status === 'error' && (message ? <div className="grid gap-3">
      <p role="status">{message}</p>
      {slot && <div><Button asChild variant="outline">
        <Link to={suggestionsUrl(date)}>Buscar la próxima comida</Link>
      </Button></div>}
    </div> : <LoadError error={state.error} retry={retry} />)}
    {state.status === 'ready' && state.data && session.status === 'signed-in' &&
      <SuggestionResults suggestions={state.data} userId={session.session.user.id} canSimulate={!!today && date <= today} />}
  </SetupPage>
}
