import { useCallback, useState } from 'react'
import { responseData, type Schema } from '@/api/client'
import { useSession } from '@/session/session-context'
import { formatDate, formatDecimal } from './fields'
import { unitLabels } from './equivalenceForm'
import { LoadError, Loading, SelectField } from './SetupUI'
import { useResource } from './useResource'

export function IngredientCatalog({ excludeId, children }: {
  excludeId?: string
  children: (catalog: Schema['EquivalenceSummary'][]) => React.ReactNode
}) {
  const { setup: { client } } = useSession()
  const load = useCallback(async (signal: AbortSignal) => responseData(await client.GET('/api/v1/equivalences', {
    params: { query: { include_archived: true } }, signal,
  })), [client])
  const { state, retry } = useResource(load)

  return <>
    {state.status === 'loading' && <Loading />}
    {state.status === 'error' && <LoadError error={state.error} retry={retry} />}
    {children(state.status === 'ready' ? state.data.filter((entry) => entry.id !== excludeId) : [])}
  </>
}

export function IngredientPicker({ catalog, versionId, onSelect }: {
  catalog: Schema['EquivalenceSummary'][]
  versionId: string
  onSelect: (value: string) => void
}) {
  const { setup: { client } } = useSession()
  const [selectedId, setSelectedId] = useState('')
  const equivalenceId = selectedId || catalog.find((entry) => entry.current_version_id === versionId)?.id || ''
  const load = useCallback(async (signal: AbortSignal) => {
    if (!equivalenceId) return []
    return responseData(await client.GET('/api/v1/equivalences/{ident}/versions', {
      params: { path: { ident: equivalenceId } }, signal,
    }))
  }, [client, equivalenceId])
  const { state, retry } = useResource(load)
  const selectedVersion = state.status === 'ready' && state.data.some((version) => version.id === versionId)

  if (!catalog.length) return null

  return <>
    <SelectField label="Equivalencia del ingrediente" value={equivalenceId} onChange={(event) => {
      const id = event.target.value
      setSelectedId(id)
      onSelect(catalog.find((entry) => entry.id === id)?.current_version_id ?? '')
    }}>
      <option value="">Elegí una equivalencia</option>
      {catalog.map((entry) => <option key={entry.id} value={entry.id}>
        {entry.name} · {entry.preparation}{entry.archived_at ? ' · Archivada' : ''}
      </option>)}
    </SelectField>
    {equivalenceId && state.status === 'loading' && <Loading />}
    {equivalenceId && state.status === 'error' && <LoadError error={state.error} retry={retry} />}
    {equivalenceId && state.status === 'ready' && <SelectField label="Versión del ingrediente"
      value={selectedVersion ? versionId : ''} onChange={(event) => onSelect(event.target.value)}>
      <option value="">Elegí una versión</option>
      {state.data.map((version) => <option key={version.id} value={version.id}>
        Versión {version.revision} · {formatDate(version.created_at)} · {version.name}
      </option>)}
    </SelectField>}
    {selectedVersion && <IngredientQuantity equivalenceId={equivalenceId} versionId={versionId} />}
  </>
}

function IngredientQuantity({ equivalenceId, versionId }: { equivalenceId: string; versionId: string }) {
  const { setup: { client } } = useSession()
  const load = useCallback(async (signal: AbortSignal) => responseData(await client.GET('/api/v1/equivalences/{ident}/versions/{version_id}', {
    params: { path: { ident: equivalenceId, version_id: versionId } }, signal,
  })), [client, equivalenceId, versionId])
  const { state, retry } = useResource(load)

  if (state.status === 'loading') return <Loading />
  if (state.status === 'error') return <LoadError error={state.error} retry={retry} />
  const reference = state.data.reference_quantity
  return <p className="text-sm text-muted-foreground">
    Porción de referencia: {formatDecimal(reference.amount)} · {unitLabels[reference.unit]}
    {reference.household_description ? ` · ${reference.household_description}` : ''}
  </p>
}
