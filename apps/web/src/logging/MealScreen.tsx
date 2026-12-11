import { useCallback, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router'
import { responseData, type Schema } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { useSession } from '@/session/session-context'
import { formatDate, formatDecimal, saveError, variantLabels } from '@/setup/fields'
import { unitLabels } from '@/setup/equivalenceForm'
import { CheckField, FormError, LoadError, Loading, SetupPage } from '@/setup/SetupUI'
import { useResource } from '@/setup/useResource'
import { DraftReview } from './DraftReview'
import { MealItems } from './MealItems'
import { BlockFacts, QuestionSummary, Verdict } from './mealFacts'
import { dayUrl, isStaleRevision, listDraftItems, slotStates, staleRevisionMessage, type ListedItem } from './mealFields'

const revisionReasons = {
  confirm: 'Confirmación', skip: 'Omisión', edit: 'Edición', re_evaluation: 'Reevaluación',
} satisfies Record<Schema['RevisionReason'], string>

const revisionEvidence = {
  user_entry: 'Ingreso manual', free_text: 'Descripción', agent_description: 'Descripción del asistente', copied: 'Copia de otra fecha',
} satisfies Record<Schema['EvidenceType'], string>

function RevisionFacts({ revision }: { revision: Schema['RevisionView'] }) {
  return <div className="grid gap-3 py-2">
    <p className="text-sm">Origen · {revision.origin} · {variantLabels[revision.variant]}
      {revision.evidence_type && ` · ${revisionEvidence[revision.evidence_type]}`}</p>
    <BlockFacts comparison={revision.comparison} />
    {revision.items.length > 0 && <ul aria-label="Elementos registrados" className="list-disc pl-5 text-sm">
      {revision.items.map((item) => <li key={item.position}>
        {item.text || (item.kind === 'blocks' ? 'Bloques ingresados' : 'Equivalencia guardada')}
        {item.quantity && ` · ${formatDecimal(item.quantity.amount)} ${unitLabels[item.quantity.unit]}`}
        {item.evidence && item.evidence !== 'measured' && ' · Cantidad estimada'}
        {item.consumed_fraction !== null && ` · Fracción consumida ${formatDecimal(item.consumed_fraction)}`}
      </li>)}
    </ul>}
    {revision.questions.length > 0 && <ul aria-label="Preguntas de esta revisión" className="grid gap-2">
      {revision.questions.map((question) => <li key={question.id}><QuestionSummary question={question} /></li>)}
    </ul>}
    <Verdict verdict={revision.verdict} />
  </div>
}

function MealDetail({ meal, onReload }: { meal: Schema['MealView']; onReload: () => void }) {
  const { setup: { client, write } } = useSession()
  const navigate = useNavigate()
  const current = meal.revisions.find((revision) => revision.revision === meal.current_revision)
  const [draft, setDraft] = useState<Schema['DraftView']>()
  const [adjusting, setAdjusting] = useState(false)
  const [working, setWorking] = useState(false)
  const [entries, setEntries] = useState<ListedItem[]>([])
  const [noOil, setNoOil] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [busy, setBusy] = useState(false)
  const [stale, setStale] = useState(false)
  const [error, setError] = useState('')
  const inFlight = useRef(false)
  const path = { meal_id: meal.id }
  const targets = Object.fromEntries((draft?.comparison ?? current?.comparison ?? []).map(({ block, target }) => [block, target]))

  async function action(run: () => Promise<void>) {
    if (inFlight.current) return
    inFlight.current = true
    setBusy(true)
    setError('')
    try {
      await run()
    } catch (error) {
      const conflict = isStaleRevision(error)
      setStale(conflict)
      setError(conflict ? staleRevisionMessage : saveError(error))
    } finally {
      setBusy(false)
      inFlight.current = false
    }
  }

  function prepareEdit(items?: Schema['ItemList']) {
    return action(async () => {
      setDraft(responseData(await client.POST('/api/v1/meals/{meal_id}/edits', {
        params: { ...write().params, path },
        body: {
          base_revision: meal.current_revision,
          evidence_type: items ? items.some(({ kind }) => kind === 'text') ? 'free_text' : 'user_entry' : current?.evidence_type ?? 'user_entry',
          evidence_note: current?.evidence_note,
          ...(items && { items, added_oil: noOil ? 'none' : null }),
        },
      })))
      setAdjusting(false)
    })
  }

  const title = 'Detalle de comida'
  return <SetupPage title={title} back={{ to: dayUrl(meal.date), label: 'Volver al día' }}>
    <p>{formatDate(meal.date)} · {meal.slot} · {meal.status === 'deleted' ? 'Eliminada' : slotStates[meal.status]}</p>
    <p>Origen del registro · {meal.origin}</p>
    {draft && !adjusting ? <DraftReview key={draft.id} initial={draft} onConfirmed={onReload}
      onBack={() => setDraft(undefined)} onReload={onReload} onAdjustItems={(reviewed) => {
        setDraft(reviewed)
        setWorking(false)
        setEntries(listDraftItems(reviewed))
        setNoOil(reviewed.added_oil === 'none')
        setAdjusting(true)
      }} /> : adjusting ? <Card><CardContent className="grid min-w-0 gap-4">
        <h2 className="text-xl font-semibold">Modificá los alimentos</h2>
        <p>Al cambiar los alimentos, revisá de nuevo las cantidades y las preguntas del borrador.</p>
        <fieldset className="grid min-w-0 gap-3" disabled={busy || stale}>
          <legend className="sr-only">Alimentos de la nueva revisión</legend>
          <MealItems entries={entries} targets={targets} onChange={setEntries} onWorkingChange={setWorking} />
          <CheckField label="No agregué aceite ni aderezo al servir" checked={noOil}
            onChange={(event) => setNoOil(event.target.checked)} />
          <div className="flex flex-wrap gap-2">
            <Button type="button" disabled={!entries.length || working} onClick={() => void prepareEdit(entries.map(({ item }) => item))}>Revisar cambios</Button>
            <Button type="button" variant="outline" onClick={() => {
              setAdjusting(false)
              setError('')
            }}>Cancelar</Button>
          </div>
        </fieldset>
      </CardContent></Card> : <>
      {current && <Card><CardContent className="grid gap-3">
        <h2 className="text-xl font-semibold">Revisión actual · {current.revision}</h2>
        <RevisionFacts revision={current} />
      </CardContent></Card>}
      {meal.status !== 'deleted' && <div className="flex flex-wrap gap-2">
        <Button type="button" disabled={busy || stale || deleting} onClick={() => {
          if (meal.status === 'skipped') {
            setEntries([])
            setWorking(false)
            setAdjusting(true)
          } else {
            void prepareEdit()
          }
        }}>Editar comida</Button>
        <Button type="button" variant="outline" disabled={busy || deleting} onClick={() => setDeleting(true)}>Eliminar comida</Button>
      </div>}
      {deleting && <Card><CardContent className="grid gap-3">
        <h2 className="text-lg font-semibold">¿Querés eliminar la comida?</h2>
        <p>La comida va a dejar de aparecer en el día y el turno quedará disponible.</p>
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="destructive" disabled={busy} onClick={() => void action(async () => {
            await client.DELETE('/api/v1/meals/{meal_id}', { params: { ...write().params, path } })
            void navigate(dayUrl(meal.date), { replace: true })
          })}>Confirmar eliminación</Button>
          <Button type="button" variant="outline" disabled={busy} onClick={() => setDeleting(false)}>Cancelar</Button>
        </div>
      </CardContent></Card>}
      <section className="grid gap-3" aria-label="Historial de revisiones">
        <h2 className="text-xl font-semibold">Historial de revisiones</h2>
        <ol className="grid gap-2">
          {[...meal.revisions].sort((left, right) => left.revision - right.revision).map((revision) => <li key={revision.revision}>
            <details className="rounded-md border px-3">
              <summary className="min-h-[44px] cursor-pointer py-2 font-medium">
                Revisión {revision.revision} · {revisionReasons[revision.reason]} · {formatDate(revision.created_at)}
              </summary>
              <RevisionFacts revision={revision} />
            </details>
          </li>)}
        </ol>
      </section>
    </>}
    <FormError message={error} />
    {busy && <p role="status">Guardando…</p>}
    {stale && <div><Button type="button" onClick={onReload}>Cargar última revisión</Button></div>}
  </SetupPage>
}

export function MealScreen() {
  const { mealId = '' } = useParams()
  const { setup: { client } } = useSession()
  const load = useCallback(async (signal: AbortSignal) => responseData(await client.GET('/api/v1/meals/{meal_id}', {
    params: { path: { meal_id: mealId } }, signal,
  })), [client, mealId])
  const { state, retry } = useResource(load)
  return state.status === 'ready' ? <MealDetail key={mealId} meal={state.data} onReload={retry} />
    : <SetupPage title="Detalle de comida" back={{ to: '/hoy', label: 'Volver a Hoy' }}>
      {state.status === 'loading' ? <Loading /> : <LoadError error={state.error} retry={retry} />}
    </SetupPage>
}
