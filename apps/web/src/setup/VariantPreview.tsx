import type { Schema } from '@/api/client'
import { formatDecimal, variantLabels } from './fields'

type Result = Schema['BlockResultView']
const stateLabels = {
  not_prescribed: 'No prescrito', unknown: 'Desconocido', below: 'Por debajo',
  within: 'Dentro del objetivo', above: 'Por encima',
} satisfies Record<Result['state'], string>

function Summary({ result }: { result: Result }) {
  const { target, state, deficit, excess, observed } = result
  return <span>
    {stateLabels[state]}
    {target && ` · Objetivo: ${formatDecimal(target.min)} a ${formatDecimal(target.max)}`}
    {observed !== null && ` · Registrado: ${formatDecimal(observed)}`}
    {state === 'below' && deficit !== null && ` · Faltan ${formatDecimal(deficit)}`}
    {state === 'above' && excess !== null && ` · Sobran ${formatDecimal(excess)}`}
  </span>
}

export function VariantPreview({ preview, labels }: {
  preview: Schema['ReEvaluationPreview']
  labels: Record<string, string>
}) {
  return <section className="grid min-w-0 gap-3" aria-label="Vista previa de la reevaluación">
    <p role="status">Revisá cómo quedarían las comidas confirmadas antes de aplicar el cambio.</p>
    <p>{variantLabels[preview.current_variant]} a {variantLabels[preview.proposed_variant]}</p>
    {preview.meals.map((meal) => <section key={meal.meal_id} className="grid gap-2 rounded-lg border p-3">
      <h3 className="font-semibold">{labels[meal.slot] ?? meal.slot}</h3>
      <dl className="grid gap-2 text-sm">
        {meal.proposed.map((result) => {
          const current = meal.current.find((entry) => entry.block === result.block)
          return <div key={result.block}>
            <dt className="font-medium">{result.block}</dt>
            {current && <dd>Antes: <Summary result={current} /></dd>}
            <dd>Después: <Summary result={result} /></dd>
          </div>
        })}
      </dl>
    </section>)}
  </section>
}
