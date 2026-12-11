import { useEffect, useId, useRef, useState } from 'react'
import { responseData, type Schema } from '@/api/client'
import { ApiError } from '@/api/http'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { useSession } from '@/session/session-context'
import { decimal, decimalGreater, formatDecimal, saveError, variantLabels } from '@/setup/fields'
import { FormError, SelectField, TextField } from '@/setup/SetupUI'
import { BlockEntry, BlockItemForm, EquivalenceItemForm } from './MealItems'
import { BlockFacts, PendingReasons, QuestionSummary } from './mealFacts'
import { isStaleRevision, itemLabel, staleRevisionMessage } from './mealFields'

function answerError(error: unknown) {
  if (error instanceof ApiError && error.fields.draft === 'expired') {
    return 'El borrador venció. Volvé a los datos de la comida y prepará otro.'
  }
  return saveError(error, 'El borrador cambió. Volvé a los datos de la comida para preparar otro.')
}

function FractionAnswer({ onApply }: { onApply: (value: string) => void }) {
  const [value, setValue] = useState('')
  const parsed = decimal.safeParse(value)
  const valid = parsed.success && !decimalGreater(parsed.data, '1')
  return <div className="grid gap-2">
    <TextField label="Fracción que comiste" inputMode="decimal" value={value}
      hint="Ingresá un número de 0 a 1. Por ejemplo, 0,5 si comiste la mitad."
      error={value && !valid ? 'Ingresá una fracción válida de 0 a 1.' : undefined}
      onChange={(event) => setValue(event.target.value)} />
    <div><Button type="button" disabled={!valid} onClick={() => {
      if (valid) onApply(parsed.data)
    }}>Guardar fracción</Button></div>
  </div>
}

function ManualResolution({ question, existing, onResolve }: {
  question: Schema['QuestionView']
  existing: Schema['DraftView']['manual_blocks']
  onResolve: (blocks: NonNullable<Schema['AnswersInput']['manual_blocks']>) => void
}) {
  const [values, setValues] = useState<Record<string, string>>({})
  const [error, setError] = useState('')
  return <div className="grid gap-3">
    <p className="text-sm">Ingresá el total de cada bloque para resolver el cálculo. La composición del plato sigue siendo desconocida.</p>
    {question.affected_blocks.map((block) => <BlockEntry key={block} block={block} value={values[block] ?? existing[block]}
      total allowUnknown={false} onChange={(value) => setValues((current) => ({ ...current, [block]: value ?? '' }))} />)}
    <FormError message={error} />
    <div><Button type="button" onClick={() => {
      const totals = { ...existing }
      for (const block of question.affected_blocks) {
        const parsed = decimal.safeParse(values[block] ?? existing[block])
        if (!parsed.success) {
          setError('Completá el total de todos los bloques afectados.')
          return
        }
        totals[block] = parsed.data
      }
      onResolve(totals)
    }}>Resolver con estos totales</Button></div>
  </div>
}

function DraftQuestion({ question, draft, onUpdate }: {
  question: Schema['QuestionView']
  draft: Schema['DraftView']
  onUpdate: (body: Schema['AnswersInput']) => void
}) {
  const [method, setMethod] = useState<'blocks' | 'equivalence'>('blocks')
  const [replace, setReplace] = useState(false)
  const id = useId()
  const item = draft.items.find(({ position }) => position === question.item_position)
  const oil = question.code === 'OIL_UNKNOWN'
  const deep = question.code === 'DEPTH_UNKNOWN'
  const unknown = question.answer_state === 'unknown'

  function answer(details: Omit<Schema['AnswerInput'], 'question_id'>) {
    onUpdate({ answers: [{ ...details, question_id: question.id }] })
  }

  function applyItem(replacement: Schema['AnswerItem'], text?: string) {
    answer({ state: 'answered', item: replacement, text })
  }

  return <section aria-labelledby={id} className="grid gap-3 rounded-md border p-3">
    <h3 id={id} className="sr-only">Pregunta sobre {question.affected_blocks.join(', ') || 'la comida'}</h3>
    <QuestionSummary question={question} />
    {item && <p className="text-sm">{itemLabel(item.input, item.equivalence?.name)}</p>}
    {!question.resolution && question.answer_state !== 'answered' && <>
      {!unknown && <div><Button type="button" variant="outline" onClick={() => answer({ state: 'unknown', text: 'No sé' })}>No sé</Button></div>}
      {unknown && question.affected_blocks.length > 0 && <ManualResolution question={question} existing={draft.manual_blocks}
        onResolve={(manual_blocks) => onUpdate({ manual_blocks, resolve_question_ids: [question.id] })} />}
      {question.code === 'CONSUMED_AMOUNT' ? <FractionAnswer onApply={(consumed_fraction) =>
        answer({ state: 'answered', consumed_fraction, text: `Fracción consumida: ${formatDecimal(consumed_fraction)}` })} /> : <>
        {(oil || deep) && <div><Button type="button" variant="outline" className="h-auto whitespace-normal" onClick={() =>
          answer({ state: 'answered', text: oil ? 'No agregué aceite' : 'Confirmé la cantidad estimada' })}>
          {oil ? 'No agregué aceite' : 'Usar cantidad estimada'}
        </Button></div>}
        <div><Button type="button" variant="outline" className="h-auto whitespace-normal" aria-expanded={replace}
          onClick={() => setReplace((value) => !value)}>
          {oil ? 'Indicá cuánto agregaste' : 'Indicá la equivalencia o los bloques'}
        </Button></div>
        {replace && <>
          <SelectField label="Cómo responder" value={method} onChange={(event) =>
            setMethod(event.target.value === 'equivalence' ? 'equivalence' : 'blocks')}>
            <option value="blocks">Ingresar bloques del alimento</option>
            <option value="equivalence">Buscar equivalencia</option>
          </SelectField>
          {method === 'equivalence' ? <EquivalenceItemForm onItem={applyItem} />
            : <BlockItemForm
              selectedBlocks={question.affected_blocks.length ? question.affected_blocks : undefined}
              onItem={(replacement) => applyItem(replacement, 'Ingresé los bloques del alimento')} />}
        </>}
      </>}
    </>}
  </section>
}

export function DraftReview({ initial, onConfirmed, onBack, onReload, onAdjustItems }: {
  initial: Schema['DraftView']
  onConfirmed: (meal: Schema['MealView']) => void
  onBack: () => void
  onReload?: () => void
  onAdjustItems?: (draft: Schema['DraftView']) => void
}) {
  const { setup: { client, write } } = useSession()
  const [draft, setDraft] = useState(initial)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [confirmAttempted, setConfirmAttempted] = useState(false)
  const [conflict, setConflict] = useState(false)
  const [expired, setExpired] = useState(false)
  const inFlight = useRef(false)
  const confirmationKey = useRef<string>(undefined)
  const simulation = draft.mode === 'before_eating'
  const path = { draft_id: draft.id }
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => { heading.current?.focus() }, [draft])

  async function run(action: () => Promise<void>) {
    if (inFlight.current) return
    inFlight.current = true
    setBusy(true)
    setError('')
    try {
      await action()
    } catch (error) {
      const stale = isStaleRevision(error)
      const slotTaken = error instanceof ApiError && error.status === 409 && error.fields.slot === 'taken'
      setConflict(stale || slotTaken)
      setExpired(error instanceof ApiError && error.fields.draft === 'expired')
      if (error instanceof ApiError && [404, 422].includes(error.status)) setConfirmAttempted(false)
      setError(stale ? staleRevisionMessage : slotTaken
        ? 'Ya se registró una comida en este turno. Volvé al día para revisarla.' : answerError(error))
    } finally {
      inFlight.current = false
      setBusy(false)
    }
  }

  async function confirm() {
    if (simulation) return
    await run(async () => {
      setConfirmAttempted(true)
      confirmationKey.current ??= crypto.randomUUID()
      const params = write().params
      const meal = responseData(await client.POST('/api/v1/meal-drafts/{draft_id}/confirm', {
        params: { path, header: { ...params.header, 'Idempotency-Key': confirmationKey.current } },
      }))
      onConfirmed(meal)
    })
  }

  return <Card><CardContent className="grid min-w-0 gap-4">
    <h2 tabIndex={-1} ref={heading} className="text-xl font-semibold">
      {simulation ? 'Simulación antes de comer' : 'Revisá el borrador'}
    </h2>
    <p>{variantLabels[draft.variant]} · {simulation ? 'Vista previa del plato' : 'Registro por confirmar'}</p>
    <BlockFacts comparison={draft.comparison} />
    {(draft.items.length > 0 || draft.added_oil_item) && <section className="grid gap-2" aria-label="Alimentos del borrador">
      <h3 className="font-semibold">Alimentos y bloques</h3>
      <ul className="list-disc pl-5 text-sm">
        {[...draft.items, ...(draft.added_oil_item ? [draft.added_oil_item] : [])].map((entry, index) =>
          <li key={index}>{itemLabel(entry.effective, entry.equivalence?.name)}
            {entry.equivalence && !entry.equivalence.current && ' · Versión anterior de la equivalencia'}
            {entry.effective.kind !== 'blocks' && entry.effective.evidence !== 'measured' && ' · Cantidad estimada'}
          </li>)}
      </ul>
    </section>}
    {draft.questions.length > 0 && <fieldset disabled={busy || confirmAttempted || expired} className="grid min-w-0 gap-3">
      <legend className="mb-2 font-semibold">Preguntas de la comida</legend>
      {draft.questions.map((question) => <DraftQuestion key={question.id} question={question} draft={draft}
        onUpdate={(body) => void run(async () => {
          setDraft(responseData(await client.POST('/api/v1/meal-drafts/{draft_id}/answers', {
            params: { ...write().params, path }, body,
          })))
        })} />)}
    </fieldset>}
    <PendingReasons reasons={draft.pending_reasons} />
    <FormError message={error} />
    {busy && <p role="status">Guardando…</p>}
    <div className="flex flex-wrap gap-2">
      {conflict && onReload ? <Button type="button" onClick={onReload}>
        {draft.base_meal_id ? 'Cargar última revisión' : 'Volver al día'}
      </Button> : !simulation && !conflict && !expired && <Button type="button" disabled={busy} onClick={() => void confirm()}>
        {confirmAttempted ? 'Reintentar confirmación' : draft.base_meal_id ? 'Confirmar revisión' : 'Confirmar comida'}
      </Button>}
      {!conflict && (!confirmAttempted || expired) && <Button type="button" variant="outline" disabled={busy} onClick={onBack}>
        {draft.base_meal_id ? 'Volver a la comida' : 'Volver a los datos'}
      </Button>}
      {!confirmAttempted && onAdjustItems && <Button type="button" variant="outline" disabled={busy}
        onClick={() => onAdjustItems(draft)}>Modificar alimentos</Button>}
    </div>
  </CardContent></Card>
}
