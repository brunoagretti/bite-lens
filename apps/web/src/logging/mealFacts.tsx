import type { Schema } from '@/api/client'
import { amount, targetRange } from './mealFields'

const pendingReasons = {
  unconfirmed: 'La comida está sin confirmar.',
  missing_blocks: 'Hay bloques con cantidades desconocidas.',
  unresolved_questions: 'Hay preguntas pendientes.',
  no_targets: 'La comida no tiene objetivos prescritos.',
  preview: 'Es una simulación antes de comer.',
} satisfies Record<Schema['PendingReason'], string>

const verdictStates = {
  pending: 'Pendiente', computing: 'En preparación', failed: 'No disponible', stale: 'Desactualizado',
  on_plan: 'Dentro del plan', minor_deviation: 'Diferencia leve', off_plan: 'Fuera del plan',
} satisfies Record<Schema['VerdictState'], string>

export function BlockFacts({ comparison }: { comparison: Schema['BlockResultView'][] }) {
  if (!comparison.length) return null
  return <ul aria-label="Diferencia por bloque" className="grid gap-2 sm:grid-cols-2">
    {comparison.map(({ block, target, observed, deficit, excess }) => <li key={block} className="rounded-md border p-3">
      <h4 className="font-semibold">{block}</h4>
      <dl className="grid grid-cols-[1fr_auto] gap-x-3 text-sm">
        <dt>Objetivo</dt><dd>{target ? targetRange(target) : 'No prescrito'}</dd>
        <dt>Registrado</dt><dd>{amount(observed)}</dd>
        {target && <>
          <dt>Faltan</dt><dd>{amount(deficit)}</dd>
          <dt>Sobran</dt><dd>{amount(excess)}</dd>
        </>}
      </dl>
    </li>)}
  </ul>
}

export function PendingReasons({ reasons }: { reasons: Schema['PendingReason'][] }) {
  return reasons.length > 0 && <ul className="list-disc pl-5 text-sm">
    {reasons.map((reason) => <li key={reason}>{pendingReasons[reason]}</li>)}
  </ul>
}

export function Verdict({ verdict }: { verdict: Schema['VerdictView'] | null }) {
  if (!verdict) return null
  return <section className="grid gap-2" aria-label="Evaluación automática">
    <p className="font-medium">Evaluación automática · {verdictStates[verdict.state]}</p>
    <PendingReasons reasons={verdict.reasons} />
    {verdict.explanation && <p>{verdict.explanation}</p>}
    {(verdict.model_id || verdict.prompt_version) && <p className="text-sm">
      {[verdict.model_id && `Modelo ${verdict.model_id}`, verdict.prompt_version && `Instrucciones ${verdict.prompt_version}`].filter(Boolean).join(' · ')}
    </p>}
  </section>
}

const questionPrompts = {
  OIL_UNKNOWN: '¿Agregaste aceite o aderezo al servir?',
  DEPTH_UNKNOWN: '¿Cuánta comida había en el recipiente?',
  HIDDEN_INGREDIENTS: '¿Qué preparación o receta usaste?',
  PREPARATION_UNKNOWN: '¿Cómo estaba preparado el alimento?',
  PORTION_UNKNOWN: '¿Qué cantidad usaste?',
  CONSUMED_AMOUNT: '¿Qué parte comiste?',
  CLASSIFICATION_AMBIGUOUS: '¿A qué equivalencia corresponde?',
  EQUIVALENCE_MISSING: '¿Qué equivalencia o bloques corresponden a este alimento?',
  OUT_OF_DOMAIN: '¿Qué alimento querías registrar?',
} satisfies Record<Schema['QuestionCode'], string>

const answerStates = { unanswered: 'Pendiente', answered: 'Respondida', unknown: 'No sé', skipped: 'Sin responder' }

export function QuestionSummary({ question }: { question: Schema['QuestionView'] }) {
  return <>
    <p className="font-medium">{questionPrompts[question.code]}</p>
    <p className="text-sm">
      {answerStates[question.answer_state]}
      {question.affected_blocks.length > 0 && ` · ${question.affected_blocks.join(', ')}`}
      {question.resolution?.kind === 'manual_blocks' && ' · Cálculo resuelto con bloques manuales'}
    </p>
    {question.answer_text && question.answer_text !== answerStates[question.answer_state] && <p className="text-sm">{question.answer_text}</p>}
  </>
}
