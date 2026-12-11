import { useCallback, useState } from 'react'
import { responseData, type Schema } from '@/api/client'
import { Button } from '@/components/ui/button'
import { useSession } from '@/session/session-context'
import { blocks, decimal, decimalGreater, formatDecimal, positiveDecimal } from '@/setup/fields'
import { unitLabels } from '@/setup/equivalenceForm'
import { CheckField, FormError, LoadError, Loading, SelectField, TextAreaField, TextField } from '@/setup/SetupUI'
import { useResource } from '@/setup/useResource'
import { itemLabel, targetRange, type Item, type ListedItem } from './mealFields'

type Targets = Schema['SlotStatusView']['targets']
type BlockInputs = Partial<Record<Schema['Block'], string | null>>

export function BlockEntry({ block, target, value, onChange, allowUnknown = true, total = false }: {
  block: Schema['Block']
  target?: Schema['TargetView'] | null
  value?: string | null
  onChange: (value: string | null) => void
  allowUnknown?: boolean
  total?: boolean
}) {
  const parsed = decimal.safeParse(value)
  const wholeBlocks = target ? Math.min(10, Math.floor(Number(target.max))) : 0
  return <fieldset className="grid min-w-0 gap-2 rounded-md border p-3">
    <legend className="px-1 font-medium">{block}{target && ` · Objetivo ${targetRange(target)}`}</legend>
    {wholeBlocks > 0 && <div className="flex flex-wrap gap-1">
      {Array.from({ length: wholeBlocks }, (_, index) => {
        const unit = index + 1
        const checked = parsed.success && !decimalGreater(String(unit), parsed.data)
        return <label key={unit} className="grid size-11 cursor-pointer place-items-center rounded-md border">
          <input aria-label={`${block}: bloque ${unit}`} type="checkbox" checked={checked}
            className="size-5 accent-primary" onChange={() => onChange(String(checked ? index : unit))} />
        </label>
      })}
    </div>}
    <TextField label={`${total ? 'Total' : 'Cantidad'} de ${block}`} inputMode="decimal" value={value ?? ''}
      placeholder={value === null ? 'Desconocido' : undefined}
      error={value && !parsed.success ? parsed.error?.issues[0]?.message : undefined}
      onChange={(event) => onChange(event.target.value)} />
    {allowUnknown && <CheckField label={`No sé cuánto ${block}`} checked={value === null}
      onChange={(event) => onChange(event.target.checked ? null : '')} />}
  </fieldset>
}

export function BlockItemForm({ targets, selectedBlocks, initial, onItem }: {
  targets?: Targets
  selectedBlocks?: Schema['Block'][]
  initial?: Schema['BlocksItem-Input']
  onItem: (item: Schema['BlocksItem-Input']) => void
}) {
  const prescribed = blocks.filter((block) => targets?.[block])
  const [showExtras, setShowExtras] = useState(false)
  const [values, setValues] = useState<BlockInputs>(() => Object.fromEntries(
    blocks.flatMap((block) => {
      const existing = initial?.blocks[block]
      if (existing !== undefined) return [[block, existing === null ? null : String(existing)]]
      return prescribed.includes(block) ? [[block, null]] : []
    }),
  ))
  const [error, setError] = useState('')
  const shown = selectedBlocks?.length ? selectedBlocks
    : !prescribed.length || showExtras ? blocks : blocks.filter((block) => targets?.[block] || values[block] !== undefined)

  function submit() {
    const entries = Object.entries(values).filter(([, value]) => value !== '')
    const result: Schema['BlocksItem-Input']['blocks'] = {}
    for (const [block, value] of entries) {
      if (value === null) {
        result[block] = null
      } else {
        const parsed = decimal.safeParse(value)
        if (!parsed.success) {
          setError('Revisá las cantidades de los bloques.')
          return
        }
        result[block] = parsed.data
      }
    }
    if (!Object.keys(result).length) {
      setError('Ingresá una cantidad o marcá un bloque como desconocido.')
      return
    }
    // Omitted counts default to zero on the API, so blank prescribed inputs keep their unknown state.
    for (const block of prescribed) if (result[block] === undefined) result[block] = null
    onItem({ kind: 'blocks', role: initial?.role ?? 'food', label: initial?.label, blocks: result })
  }

  return <div className="grid gap-3">
    <p className="text-sm">Marcá bloques enteros o escribí la cantidad. Podés poner 0, una fracción como 1,5 o una cantidad mayor al objetivo.</p>
    <div className="grid min-w-0 gap-3 sm:grid-cols-2">
      {shown.map((block) => <BlockEntry key={block} block={block} target={targets?.[block]} value={values[block]}
        onChange={(value) => setValues((current) => ({ ...current, [block]: value }))} />)}
    </div>
    {!selectedBlocks && prescribed.length > 0 && shown.length < blocks.length && <div>
      <Button type="button" variant="outline" onClick={() => setShowExtras(true)}>Mostrar bloques extra</Button>
    </div>}
    <FormError message={error} />
    <div><Button type="button" onClick={submit}>{initial ? 'Actualizar bloques' : 'Usar estos bloques'}</Button></div>
  </div>
}

export function EquivalenceItemForm({ onItem, consumed = false }: {
  onItem: (item: Schema['EquivalenceItem-Input'], label: string) => void; consumed?: boolean
}) {
  const { setup: { client } } = useSession()
  const [text, setText] = useState('')
  const [query, setQuery] = useState('')
  const [id, setId] = useState('')
  const search = useCallback(async (signal: AbortSignal) => query
    ? responseData(await client.GET('/api/v1/equivalences/search', { params: { query: { q: query } }, signal }))
    : [], [client, query])
  const results = useResource(search)
  const selection = results.state.status === 'ready' ? results.state.data.find((entry) => entry.id === id) : undefined

  function runSearch() {
    const next = text.trim()
    if (next === query) results.retry()
    setQuery(next)
    setId('')
  }

  return <div className="grid gap-3">
    <div className="flex flex-wrap items-end gap-2">
      <div className="min-w-0 grow">
        <TextField label="Buscá una equivalencia" type="search" value={text} maxLength={200}
          onChange={(event) => setText(event.target.value)} onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault()
              if (text.trim()) runSearch()
            }
          }} />
      </div>
      <Button type="button" variant="outline" disabled={!text.trim()} onClick={runSearch}>Buscar</Button>
    </div>
    {query && results.state.status === 'loading' && <Loading />}
    {results.state.status === 'error' && <LoadError error={results.state.error} retry={results.retry} />}
    {query && results.state.status === 'ready' && (results.state.data.length ? <SelectField label="Equivalencia"
      value={id} onChange={(event) => setId(event.target.value)}>
      <option value="">Elegí un resultado</option>
      {results.state.data.map((entry) => <option key={entry.id} value={entry.id}>{entry.name} · {entry.preparation}</option>)}
    </SelectField> : <p role="status">No encontramos equivalencias. Probá con otro nombre o ingresá los bloques.</p>)}
    {selection && <EquivalenceQuantity key={selection.current_version_id} entry={selection} onItem={onItem} consumed={consumed} />}
  </div>
}

function EquivalenceQuantity({ entry, onItem, consumed }: {
  entry: Schema['EquivalenceSummary']
  consumed: boolean
  onItem: (item: Schema['EquivalenceItem-Input'], label: string) => void
}) {
  const { setup: { client } } = useSession()
  const [quantity, setQuantity] = useState<string>()
  const [leftovers, setLeftovers] = useState(false)
  const load = useCallback(async (signal: AbortSignal) => responseData(
    await client.GET('/api/v1/equivalences/{ident}/versions/{version_id}', {
      params: { path: { ident: entry.id, version_id: entry.current_version_id } }, signal,
    })), [client, entry.id, entry.current_version_id])
  const { state, retry } = useResource(load)
  if (state.status === 'loading') return <Loading />
  if (state.status === 'error') return <LoadError error={state.error} retry={retry} />
  const reference = state.data.reference_quantity
  const unit = unitLabels[reference.unit]
  const parsed = positiveDecimal.safeParse(quantity ?? reference.amount)
  const error = parsed.error?.issues[0]?.message
  return <>
    <p className="text-sm">Porción de referencia · {formatDecimal(reference.amount)} {unit}
      {reference.household_description && ` · ${reference.household_description}`}</p>
    <TextField label={`Cantidad en ${unit}`} inputMode="decimal" value={quantity ?? formatDecimal(reference.amount)} error={error}
      onChange={(event) => setQuantity(event.target.value)} />
    {consumed && <CheckField label="Dejé parte sin comer" checked={leftovers} onChange={(event) => setLeftovers(event.target.checked)} />}
    <div><Button type="button" disabled={!!error} onClick={() => {
      if (parsed.success) onItem({
        kind: 'equivalence', equivalence_version_id: entry.current_version_id,
        role: 'food', evidence: 'user_estimate', leftovers: consumed && leftovers, quantity: { amount: parsed.data, unit: reference.unit },
      }, entry.name)
    }}>Usar esta equivalencia</Button></div>
  </>
}

function TextItemForm({ initial, onItem, consumed }: {
  initial?: Schema['TextItem-Input']; onItem: (item: Item) => void; consumed: boolean
}) {
  const [text, setText] = useState(initial?.text ?? '')
  const [composite, setComposite] = useState(initial?.composite ?? false)
  const [leftovers, setLeftovers] = useState(initial?.leftovers ?? false)
  return <div className="grid gap-3">
    <TextAreaField label="Describí el alimento o plato" value={text} maxLength={500} rows={3}
      onChange={(event) => setText(event.target.value)} />
    <CheckField label="Es un plato con varios ingredientes" checked={composite}
      onChange={(event) => setComposite(event.target.checked)} />
    {consumed && <CheckField label="Dejé parte sin comer" checked={leftovers} onChange={(event) => setLeftovers(event.target.checked)} />}
    <div><Button type="button" disabled={!text.trim()} onClick={() => onItem({
      kind: 'text', text: text.trim(), composite, role: initial?.role ?? 'food',
      evidence: initial?.evidence ?? 'user_estimate', leftovers: consumed && leftovers, quantity: initial?.quantity,
      container: initial?.container,
    })}>{initial ? 'Actualizar descripción' : 'Usar esta descripción'}</Button></div>
  </div>
}

function ExistingQuantity({ entry, onItem, consumed }: {
  entry: ListedItem & { item: Schema['EquivalenceItem-Input'] }
  consumed: boolean
  onItem: (item: Item, name?: string) => void
}) {
  const [quantity, setQuantity] = useState(String(entry.item.quantity.amount))
  const [leftovers, setLeftovers] = useState(entry.item.leftovers)
  const parsed = positiveDecimal.safeParse(quantity)
  const reference = entry.reference
  return <div className="grid gap-3">
    {reference && <p className="text-sm">Porción de referencia · {formatDecimal(reference.reference_amount)} {
      unitLabels[reference.reference_unit]}</p>}
    <TextField label={`Cantidad en ${unitLabels[entry.item.quantity.unit]}`} inputMode="decimal" value={quantity}
      onChange={(event) => setQuantity(event.target.value)} error={parsed.error?.issues[0]?.message} />
    {consumed && <CheckField label="Dejé parte sin comer" checked={leftovers} onChange={(event) => setLeftovers(event.target.checked)} />}
    <div><Button type="button" disabled={!parsed.success} onClick={() => {
      if (parsed.success) onItem({ ...entry.item, leftovers: consumed && leftovers, quantity: { ...entry.item.quantity, amount: parsed.data } }, entry.name)
    }}>Actualizar cantidad</Button></div>
  </div>
}

export function MealItems({ entries, targets, onChange, onWorkingChange, consumed = true }: {
  entries: ListedItem[]
  targets: Targets
  consumed?: boolean
  onChange: (items: ListedItem[]) => void
  onWorkingChange: (working: boolean) => void
}) {
  const [method, setMethod] = useState<Item['kind']>('blocks')
  const [editing, setEditing] = useState<string>()
  const [adding, setAdding] = useState(false)
  const [generation, setGeneration] = useState(0)
  const current = entries.find((entry) => entry.key === editing)
  const entering = !!current || adding || entries.length === 0
  const targetsForEntry = entries.length === (current ? 1 : 0) ? targets : undefined

  function closeEditor() {
    setEditing(undefined)
    setAdding(false)
    onWorkingChange(false)
  }

  function accept(item: Item, name?: string) {
    onChange(current ? entries.map((entry) => entry.key === current.key ? { ...entry, item, name } : entry)
      : [...entries, { key: String(generation), item, name }])
    closeEditor()
    setGeneration((value) => value + 1)
  }

  return <div className="grid gap-4">
    {entries.length > 0 && <ul aria-label="Alimentos y bloques" className="grid gap-2">
      {entries.map((entry, index) => <li key={entry.key} className="grid gap-2 rounded-md border p-3">
        <p>{itemLabel(entry.item, entry.name)}</p>
        {entry.fraction !== null && entry.fraction !== undefined && <p className="text-sm">
          Fracción consumida · {formatDecimal(entry.fraction)}</p>}
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" aria-label={`Modificar elemento ${index + 1}`} onClick={() => {
            setEditing(entry.key)
            setAdding(false)
            onWorkingChange(true)
          }}>Modificar</Button>
          <Button type="button" variant="ghost" aria-label={`Quitar elemento ${index + 1}`} onClick={() => {
            if (editing === entry.key || entries.length === 1) closeEditor()
            onChange(entries.filter(({ key }) => key !== entry.key))
          }}>Quitar</Button>
        </div>
      </li>)}
    </ul>}
    {!entering && entries.length < 30 && <div><Button type="button" variant="outline" onClick={() => {
      setAdding(true)
      onWorkingChange(true)
    }}>Agregar otro elemento</Button></div>}
    {(current || adding) && <div><Button type="button" variant="outline" onClick={closeEditor}>Cancelar cambios del elemento</Button></div>}
    {entering && !current && <SelectField label="Método de registro" value={method} onChange={(event) => {
      const value = event.target.value
      if (value === 'blocks' || value === 'text' || value === 'equivalence') setMethod(value)
    }}>
      <option value="blocks">Contar bloques</option>
      <option value="equivalence">Buscar equivalencia</option>
      <option value="text">Escribir una descripción</option>
    </SelectField>}
    {entering && <div key={current?.key ?? `${method}-${generation}`}>
      {(current?.item.kind ?? method) === 'blocks' && <BlockItemForm targets={targetsForEntry}
        initial={current?.item.kind === 'blocks' ? current.item : undefined} onItem={accept} />}
      {(current?.item.kind ?? method) === 'text' && <TextItemForm consumed={consumed}
        initial={current?.item.kind === 'text' ? current.item : undefined} onItem={accept} />}
      {(current?.item.kind ?? method) === 'equivalence' && (current?.item.kind === 'equivalence'
        ? <ExistingQuantity entry={{ ...current, item: current.item }} onItem={accept} consumed={consumed} />
        : <EquivalenceItemForm onItem={accept} consumed={consumed} />)}
    </div>}
  </div>
}
