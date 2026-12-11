import type { Schema } from '@/api/client'
import { ApiError } from '@/api/http'
import { formatDecimal } from '@/setup/fields'
import { unitLabels } from '@/setup/equivalenceForm'

export const slotStates = {
  confirmed: 'Confirmada', skipped: 'Omitida', without_information: 'Sin información', not_applicable: 'No aplica',
} satisfies Record<Schema['SlotState'], string>


export const verdictStates = {
  pending: 'Pendiente', computing: 'En preparación', failed: 'No disponible', stale: 'Desactualizado',
  on_plan: 'Dentro del plan', minor_deviation: 'Diferencia leve', off_plan: 'Fuera del plan',
} satisfies Record<Schema['VerdictState'], string>

export function amount(value: string | null) {
  return value === null ? 'Desconocido' : formatDecimal(value)
}

export function targetRange(target: Schema['TargetView']) {
  const min = formatDecimal(target.min)
  const max = formatDecimal(target.max)
  return min === max ? min : `${min} a ${max}`
}


export function dayUrl(date: string) {
  return `/hoy?fecha=${encodeURIComponent(date)}`
}

export function mealUrl(id: string) {
  return `/comidas/${encodeURIComponent(id)}`
}

export type Item = Schema['ItemInput-Input']

export function itemLabel(item: Item, equivalenceName?: string) {
  if (item.kind === 'text') return item.text
  if (item.kind === 'equivalence') return `${equivalenceName ?? 'Equivalencia guardada'} · ${formatDecimal(String(item.quantity.amount))} ${unitLabels[item.quantity.unit]}`
  return item.label ?? Object.entries(item.blocks)
    .map(([block, value]) => `${block} ${amount(value === null ? null : String(value))}`).join(' · ')
}

export type ListedItem = { key: string; item: Item; name?: string; reference?: Schema['EquivalenceUsedView'] | null; fraction?: string | null }


export function listDraftItems(draft: Schema['DraftView']): ListedItem[] {
  const items = draft.added_oil_item ? [...draft.items, draft.added_oil_item] : draft.items
  return items.map((entry, index) => ({
    key: `saved-${index}`, item: entry === draft.added_oil_item ? { ...entry.effective, role: 'added_oil' } : entry.effective, name: entry.equivalence?.name, reference: entry.equivalence,
    fraction: entry.consumed_fraction,
  }))
}


export function isStaleRevision(error: unknown) {
  return error instanceof ApiError && error.status === 409 && !!error.fields.base_revision
}

export const staleRevisionMessage = 'La comida cambió desde que empezaste a editarla. Cargá la última revisión para volver a editar.'
