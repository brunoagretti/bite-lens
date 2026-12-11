import { useCallback, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { responseData, type Schema } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { useSession } from '@/session/session-context'
import { copy } from '@/strings'
import { EquivalenceEditor } from './EquivalenceEditor'
import { allergenLabels, methodLabels, nutrientLabels, nutrients, oilLabels, scalingLabels, sourceLabels, unitLabels } from './equivalenceForm'
import { blocks, formatDate, formatDecimal, saveError } from './fields'
import { FormError, LoadError, Loading, SelectField, SetupPage, TextField } from './SetupUI'
import { useResource } from './useResource'

const catalogPath = '/plan/equivalencias'
const catalogBack = { to: catalogPath, label: 'Volver a equivalencias' }
const detailPath = (id: string) => `${catalogPath}/${id}`

function CatalogFilters({ query, block, archived }: { query: string; block?: Schema['Block']; archived: boolean }) {
  const [, setParams] = useSearchParams()

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    const q = String(data.get('q') ?? '').trim()
    const selectedBlock = String(data.get('block') ?? '')
    const params = new URLSearchParams()
    if (q) params.set('q', q)
    if (selectedBlock) params.set('bloque', selectedBlock)
    setParams(params)
  }

  return <form role="search" aria-label="Buscar equivalencias" onSubmit={search} className="grid min-w-0 gap-3">
      <TextField label="Buscar equivalencias vigentes" name="q" type="search" defaultValue={query} maxLength={200} />
      <SelectField label="Filtrar por bloque" name="block" defaultValue={block ?? ''}>
        <option value="">Todos los bloques</option>
        {blocks.map((code) => <option key={code} value={code}>{code}</option>)}
      </SelectField>
      <div className="flex flex-wrap gap-2">
        <Button type="submit">Buscar</Button>
        {(query || block) && <Button asChild variant="outline"><Link to={catalogPath}>Limpiar filtros</Link></Button>}
        <Button asChild variant="outline"><Link to={archived ? catalogPath : `${catalogPath}?archivadas=1`}>
          {archived ? 'Ver vigentes' : 'Ver archivadas'}
        </Link></Button>
      </div>
  </form>
}

export function EquivalencesScreen() {
  const [params] = useSearchParams()
  const archived = params.get('archivadas') === '1'
  const query = archived ? '' : (params.get('q') ?? '').trim().slice(0, 200)
  const block = archived ? undefined : blocks.find((value) => value === params.get('bloque'))
  const { setup: { client } } = useSession()
  const load = useCallback(async (signal: AbortSignal) => {
    if (query) return responseData(await client.GET('/api/v1/equivalences/search', {
      params: { query: { q: query, block } }, signal,
    }))
    const entries = responseData(await client.GET('/api/v1/equivalences', {
      params: { query: { include_archived: archived } }, signal,
    }))
    return entries.filter((entry) => (!archived || entry.archived_at) && (!block || Number(entry.blocks[block]) > 0))
  }, [client, query, block, archived])
  const { state, retry } = useResource(load)

  return <SetupPage title={copy.equivalences.title} back={{ to: '/plan', label: 'Volver al plan' }}>
    <div><Button asChild><Link to={`${catalogPath}/nueva`}>Crear equivalencia</Link></Button></div>
    <CatalogFilters key={params.toString()} query={query} block={block} archived={archived} />
    {state.status === 'loading' && <Loading />}
    {state.status === 'error' && <LoadError error={state.error} retry={retry} />}
    {state.status === 'ready' && (state.data.length ? <ul className="grid gap-2">
      {state.data.map((entry) => <li key={entry.id}>
        <Link to={detailPath(entry.id)} className="grid min-h-[44px] gap-1 rounded-lg border bg-card p-3 hover:bg-accent">
          <span className="font-semibold text-primary">{entry.name}</span>
          <span className="text-sm text-muted-foreground">{entry.preparation}{entry.archived_at ? ' · Archivada' : ''}</span>
        </Link>
      </li>)}
    </ul> : <p role="status">{archived ? 'No hay equivalencias archivadas.' : query || block
      ? 'No encontramos equivalencias con esos filtros.' : 'Todavía no cargaste equivalencias.'}</p>)}
  </SetupPage>
}

function EquivalenceVersionDetails({ version }: { version: Schema['EquivalenceVersionView'] }) {
  const reference = version.reference_quantity
  return <Card><CardContent className="grid gap-4">
    <h2 className="text-xl font-semibold">{version.name}</h2>
    <p className="text-sm text-muted-foreground">Versión {version.revision} · {formatDate(version.created_at)}</p>
    <dl className="grid gap-3">
      <div><dt className="font-medium">Preparación</dt><dd>{version.preparation}</dd></div>
      <div>
        <dt className="font-medium">Porción de referencia</dt>
        <dd>
          {formatDecimal(reference.amount)} · {unitLabels[reference.unit]}
          {reference.household_description ? ` · ${reference.household_description}` : ''}
          {reference.household_mass_g ? ` · ${formatDecimal(reference.household_mass_g)} g` : ''}
        </dd>
      </div>
      <div><dt className="font-medium">Escalado</dt><dd>{scalingLabels[version.scaling]}</dd></div>
      <div><dt className="font-medium">Composición</dt><dd>{methodLabels[version.composite_method]}</dd></div>
      <div><dt className="font-medium">Origen</dt><dd>{sourceLabels[version.source]}</dd>
        {version.source_note && <dd className="whitespace-pre-wrap">{version.source_note}</dd>}
      </div>
      <div><dt className="font-medium">Estado de alérgenos</dt><dd>{allergenLabels[version.allergen_status]}</dd></div>
    </dl>
    <section className="grid gap-2">
      <h3 className="text-lg font-semibold">Bloques por porción</h3>
      <dl className="grid gap-1 text-sm">
        {blocks.map((block) => {
          const amount = version.blocks[block]
          return <div key={block} className="grid grid-cols-[5rem_minmax(0,1fr)] gap-2">
            <dt className="font-medium">{block}</dt><dd>{amount == null ? 'Desconocido' : formatDecimal(amount)}</dd>
          </div>
        })}
      </dl>
    </section>
    {!!version.ingredients?.length && <section className="grid gap-2">
      <h3 className="text-lg font-semibold">Ingredientes</h3>
      <ul className="grid gap-2 text-sm">
        {version.ingredients.map((row, index) => <li key={`${row.equivalence_version_id}-${index}`}>
          <span className="font-medium">{formatDecimal(row.quantity)} en la unidad de la versión{row.oil ? ` · Aceite: ${oilLabels[row.oil].toLowerCase()}` : ''}</span>
          <p className="text-muted-foreground">Identificador: {row.equivalence_version_id}</p>
        </li>)}
      </ul>
    </section>}
    {!!Object.keys(version.nutrients_per_100g ?? {}).length && <section className="grid gap-2">
      <h3 className="text-lg font-semibold">Nutrientes por 100 g</h3>
      <dl className="grid gap-1 text-sm">
        {nutrients.map((nutrient) => {
          const value = version.nutrients_per_100g?.[nutrient]
          return value && <div key={nutrient}><dt className="font-medium">{nutrientLabels[nutrient]}</dt>
            <dd>{value.amount === null ? 'Desconocido' : formatDecimal(value.amount)} · {value.source}</dd>
          </div>
        })}
      </dl>
    </section>}
  </CardContent></Card>
}

function ArchiveControl({ id, initiallyArchived }: { id: string; initiallyArchived: boolean }) {
  const { setup: { client, write } } = useSession()
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [archived, setArchived] = useState(initiallyArchived)
  const [error, setError] = useState<string>()

  async function archive() {
    setBusy(true)
    setError(undefined)
    try {
      await client.POST('/api/v1/equivalences/{ident}/archive', {
        params: { ...write().params, path: { ident: id } },
      })
      setConfirm(false)
      setArchived(true)
    } catch (failure) {
      setError(saveError(failure))
    } finally {
      setBusy(false)
    }
  }

  if (archived) return <p role="status">Equivalencia archivada.</p>

  return <div className="grid justify-items-start gap-3">
    <div className="flex flex-wrap gap-2">
      <Button asChild><Link to={`${detailPath(id)}/nueva-version`}>Crear nueva versión</Link></Button>
      {!confirm && <Button variant="outline" onClick={() => setConfirm(true)}>Archivar equivalencia</Button>}
    </div>
    {confirm && <form className="grid gap-3" onSubmit={(event) => { event.preventDefault(); void archive() }}>
      <p>¿Querés archivar esta equivalencia? Podés seguir consultando sus versiones.</p>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={busy}>Confirmar archivo</Button>
        <Button type="button" variant="outline" disabled={busy} onClick={() => { setConfirm(false); setError(undefined) }}>Cancelar</Button>
      </div>
      <p role="status" className="sr-only">{busy ? 'Archivando…' : ''}</p>
    </form>}
    <FormError message={error} />
  </div>
}

export function EquivalenceDetailScreen() {
  const { id = '', versionId } = useParams()
  const { setup: { client } } = useSession()
  const load = useCallback(async (signal: AbortSignal) => {
    const params = { path: { ident: id } }
    if (versionId) {
      const version = responseData(await client.GET('/api/v1/equivalences/{ident}/versions/{version_id}', {
        params: { path: { ident: id, version_id: versionId } }, signal,
      }))
      return { version }
    }
    const [detail, history] = await Promise.all([
      client.GET('/api/v1/equivalences/{ident}', { params, signal }).then(responseData),
      client.GET('/api/v1/equivalences/{ident}/versions', { params, signal }).then(responseData),
    ])
    return { detail, history, version: detail.current_version }
  }, [client, id, versionId])
  const { state, retry } = useResource(load)

  return <SetupPage title={versionId ? 'Versión de la equivalencia' : 'Equivalencia'}
    back={versionId ? { to: detailPath(id), label: 'Volver a la equivalencia' } : catalogBack}>
    {state.status === 'loading' && <Loading />}
    {state.status === 'error' && <LoadError error={state.error} retry={retry} />}
    {state.status === 'ready' && <>
      {state.data.detail && <ArchiveControl id={id} initiallyArchived={!!state.data.detail.archived_at} />}
      <EquivalenceVersionDetails version={state.data.version} />
      {!!state.data.history?.length && <section className="grid gap-2">
        <h2 className="text-xl font-semibold">Versiones</h2>
        <ul className="grid gap-2">
          {state.data.history.map((version) => <li key={version.id}>
            <Button asChild variant="outline"><Link to={`${detailPath(id)}/versiones/${version.id}`}>
              Versión {version.revision} · {formatDate(version.created_at)}
            </Link></Button>
          </li>)}
        </ul>
      </section>}
    </>}
  </SetupPage>
}

export function EquivalenceEditorScreen() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { setup: { client, write } } = useSession()
  const load = useCallback(async (signal: AbortSignal) => {
    if (!id) return undefined
    return responseData(await client.GET('/api/v1/equivalences/{ident}', { params: { path: { ident: id } }, signal }))
  }, [client, id])
  const { state, retry } = useResource(load)
  const current = state.status === 'ready' ? state.data : undefined

  async function save(body: Schema['EquivalenceInput']) {
    const options = write()
    const result = responseData(id && current
      ? await client.POST('/api/v1/equivalences/{ident}/versions', {
        params: { ...options.params, path: { ident: id } }, body: { ...body, base_revision: current.current_version.revision },
      })
      : await client.POST('/api/v1/equivalences', { ...options, body }))
    void navigate(detailPath(result.id), { replace: true })
  }

  return <SetupPage title={id ? 'Nueva versión de la equivalencia' : 'Creá una equivalencia'}
    back={id ? { to: detailPath(id), label: 'Volver a la equivalencia' } : catalogBack}>
    {!id && <EquivalenceEditor key="new" onSave={save} />}
    {id && state.status === 'loading' && <Loading />}
    {id && state.status === 'error' && <LoadError error={state.error} retry={retry} />}
    {current && (current.archived_at ? <p>Esta equivalencia está archivada.</p>
      : <EquivalenceEditor key={current.id} version={current.current_version} onSave={save} />)}
  </SetupPage>
}
