import { useCallback } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { responseData, type Schema } from '@/api/client'
import { ApiError } from '@/api/http'
import { Button } from '@/components/ui/button'
import { useSession } from '@/session/session-context'
import { copy } from '@/strings'
import { blocks, formatDate, formatDecimal, variantLabels, variants } from './fields'
import { LoadError, Loading, SetupPage } from './SetupUI'
import { PlanEditor } from './PlanEditor'
import { useResource } from './useResource'

const planBack = { to: '/plan', label: 'Volver al plan' }
const versionPath = (planId: string, versionId: string) => `/plan/${planId}/versiones/${versionId}`

function VersionDetails({ version }: { version: Schema['PlanVersionView'] }) {
  return <div className="grid gap-4">
    <p>
      Vigente desde el {formatDate(version.effective_from)}
      {version.effective_until ? ` hasta antes del ${formatDate(version.effective_until)}` : ''}.
      {' '}{version.source === 'professional' ? 'Origen profesional.' : 'Plan propio.'}
    </p>
    {version.instructions && <section className="grid gap-2">
      <h2 className="text-lg font-semibold">Indicaciones</h2>
      <p className="whitespace-pre-wrap">{version.instructions}</p>
    </section>}
    {variants.map((variant) => <section key={variant} className="grid gap-3">
      <h2 className="text-xl font-semibold">{variantLabels[variant]}</h2>
      {[...version.meal_slots].sort((a, b) => a.position - b.position).map((slot) => (
        <section key={slot.key} className="grid gap-2 rounded-lg border bg-card p-4">
          <h3 className="font-semibold">{slot.label}</h3>
          <p className="text-sm text-muted-foreground">{slot.local_time.replace(/^(\d{2}:\d{2}):00$/, '$1')} · {slot.required ? 'Obligatoria' : 'Condicional'}</p>
          <dl className="grid gap-1 text-sm">
            {blocks.map((block) => {
              const target = version.variants[variant].targets_by_slot[slot.key]?.[block]
              return <div key={block} className="grid grid-cols-[5rem_minmax(0,1fr)] items-baseline gap-2">
                <dt className="font-medium">{block}</dt>
                <dd>{target === undefined ? 'Pendiente de cargar' : target === null ? 'No prescrito' :
                  <>{formatDecimal(target.min)} a {formatDecimal(target.max)} · peso {formatDecimal(target.weight)}</>}</dd>
              </div>
            })}
          </dl>
        </section>
      ))}
    </section>)}
  </div>
}

export function ActivePlanScreen() {
  const { setup: { client } } = useSession()
  const load = useCallback(async (signal: AbortSignal) => {
    const [plans, active] = await Promise.all([
      client.GET('/api/v1/plans', { signal }).then(responseData),
      client.GET('/api/v1/plans/active', { signal }).then(responseData).catch((error: unknown) => {
        if (error instanceof ApiError && error.status === 404) return null
        throw error
      }),
    ])
    const plan = plans[0]
    const versions = plan ? await client.GET('/api/v1/plans/{plan_id}/versions', {
      params: { path: { plan_id: plan.id } }, signal,
    }).then(responseData) : []
    return { plan, active, versions }
  }, [client])
  const { state, retry } = useResource(load)

  return <SetupPage title={copy.plan.title}>
    <nav aria-label="Administración del plan" className="flex flex-wrap gap-2">
      <Button variant="outline" asChild><Link to="/plan/calendario">Calendario de entrenamiento</Link></Button>
      <Button variant="outline" asChild><Link to="/plan/equivalencias">{copy.equivalences.title}</Link></Button>
    </nav>
    {state.status === 'loading' && <Loading />}
    {state.status === 'error' && <LoadError error={state.error} retry={retry} />}
    {state.status === 'ready' && (() => {
      const { plan, active, versions } = state.data
      return <>
        <div><Button asChild><Link to={plan ? `/plan/${plan.id}/nueva-version` : '/plan/nuevo'}>
          {plan ? 'Crear nueva versión' : 'Crear plan'}
        </Link></Button></div>
        {active ? <VersionDetails version={active} /> : <p>{plan ? 'Todavía no hay una versión vigente.' : 'Todavía no cargaste tu plan.'}</p>}
        {!!versions.length && <section className="grid gap-2">
          <h2 className="text-xl font-semibold">Versiones del plan</h2>
          <ul className="grid gap-2">
            {[...versions].reverse().map((version) => <li key={version.id}>
              <Button asChild variant="outline"><Link to={versionPath(version.plan_id, version.id)}>Desde el {formatDate(version.effective_from)}</Link></Button>
            </li>)}
          </ul>
        </section>}
      </>
    })()}
  </SetupPage>
}

export function PlanVersionScreen() {
  const { planId = '', versionId = '' } = useParams()
  const { setup: { client } } = useSession()
  const load = useCallback(async (signal: AbortSignal) => responseData(await client.GET('/api/v1/plans/{plan_id}/versions/{version_id}', {
    params: { path: { plan_id: planId, version_id: versionId } }, signal,
  })), [client, planId, versionId])
  const { state, retry } = useResource(load)
  return <SetupPage title="Versión del plan" back={planBack}>
    {state.status === 'loading' && <Loading />}
    {state.status === 'error' && <LoadError error={state.error} retry={retry} />}
    {state.status === 'ready' && <VersionDetails version={state.data} />}
  </SetupPage>
}

export function PlanEditorScreen() {
  const { planId } = useParams()
  const navigate = useNavigate()
  const { setup: { client, write } } = useSession()
  const load = useCallback(async (signal: AbortSignal) => {
    if (!planId) return undefined
    const versions = responseData(await client.GET('/api/v1/plans/{plan_id}/versions', {
      params: { path: { plan_id: planId } }, signal,
    }))
    const latest = versions.at(-1)
    if (!latest) throw new TypeError('Missing plan version')
    return responseData(await client.GET('/api/v1/plans/{plan_id}/versions/{version_id}', {
      params: { path: { plan_id: planId, version_id: latest.id } }, signal,
    }))
  }, [client, planId])
  const { state, retry } = useResource(load)

  async function save(body: Schema['PlanVersionInput']) {
    const options = write()
    const version = responseData(planId
      ? await client.POST('/api/v1/plans/{plan_id}/versions', {
        params: { ...options.params, path: { plan_id: planId } }, body,
      })
      : await client.POST('/api/v1/plans', { ...options, body }))
    void navigate(versionPath(version.plan_id, version.id), { replace: true })
  }

  return <SetupPage title={planId ? 'Nueva versión del plan' : 'Creá tu plan'} back={planBack}>
    {!planId && <PlanEditor key="new" onSave={save} />}
    {planId && state.status === 'loading' && <Loading />}
    {planId && state.status === 'error' && <LoadError error={state.error} retry={retry} />}
    {planId && state.status === 'ready' && <PlanEditor key={planId} version={state.data} onSave={save} />}
  </SetupPage>
}
