import type { Schema } from '@/api/client'
import { formatDate, formatDecimal } from '@/setup/fields'
import type { ListedItem } from '@/logging/mealFields'

// Local dates are plain YYYY-MM-DD strings, so UTC arithmetic avoids any time zone shift.
function utc(date: string) {
  const [year, month, day] = date.split('-').map(Number)
  const value = new Date(0)
  value.setUTCFullYear(year, month - 1, day)
  return value
}

export function addDays(date: string, days: number) {
  const value = utc(date)
  value.setUTCDate(value.getUTCDate() + days)
  return value.toISOString().slice(0, 10)
}

const weekdays = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']

function weekdayIndex(date: string) {
  return (utc(date).getUTCDay() + 6) % 7
}

export function mondayOf(date: string) {
  return addDays(date, -weekdayIndex(date))
}

export function dayName(date: string) {
  return `${weekdays[weekdayIndex(date)]} ${formatDate(date)}`
}

export function weekUrl(date: string) {
  return `/mas/semana?semana=${encodeURIComponent(mondayOf(date))}`
}

export function suggestionsUrl(date: string, slot?: string) {
  const query = new URLSearchParams({ fecha: date })
  if (slot) query.set('turno', slot)
  return `/sugerencias?${query}`
}

const percentFormat = new Intl.NumberFormat('es-AR', { style: 'percent', maximumFractionDigits: 0 })

/** A share always carries its numerator and denominator, and none is shown for an empty denominator. */
export function ratio(numerator: number, denominator: number, noun: string) {
  const counts = `${numerator} de ${denominator} ${noun}`
  return denominator > 0 ? `${counts} (${percentFormat.format(numerator / denominator)})` : counts
}

export function plural(count: number, singular: string, pluralForm: string) {
  return `${count} ${count === 1 ? singular : pluralForm}`
}

export const dayStates = {
  complete: 'Completo',
  partial: 'Parcial',
  without_information: 'Sin información',
  future: 'Todavía no llegó',
  no_plan: 'Sin plan activo',
} satisfies Record<Schema['DayLogState'], string>

export const directionLabels = {
  below: 'por debajo del objetivo',
  above: 'por encima del objetivo',
} satisfies Record<Schema['PatternDirection'], string>

/** Rebuilds the API's English statement in es-AR from the same counts. It names a fact and no cause. */
export function patternStatement(pattern: Schema['PatternView'], slotLabel: string) {
  return `${pattern.block} ${directionLabels[pattern.direction]} en ${pattern.count} de ${pattern.evaluable} comidas evaluables de ${slotLabel}`
}

/** Rebuilds the API's English reason in es-AR from the engine's comparison. */
export function suggestionReason(option: Schema['SuggestionView'], slotLabel: string) {
  const prescribed = option.comparison.filter(({ target }) => target !== null)
  const within = prescribed.filter(({ state }) => state === 'within').map(({ block }) => block)
  const below = prescribed.filter(({ state, deficit }) => state === 'below' && deficit !== null)
    .map(({ block, deficit }) => `${block} (faltan ${formatDecimal(deficit ?? '0')})`)
  const parts = [`${plural(option.items.length, 'equivalencia', 'equivalencias')} de tu tabla`]
  if (within.length) parts.push(`dentro del objetivo de ${slotLabel} en ${within.join(', ')}`)
  if (below.length) parts.push(`por debajo en ${below.join(', ')}`)
  return `${parts.join(' · ')}.`
}

export type SuggestionPrefill = {
  userId: string
  date: string
  slot: string
  noOil: boolean
  entries: ListedItem[]
}

export function prefillFrom(option: Schema['SuggestionView'], userId: string, date: string, slot: string): SuggestionPrefill {
  return {
    userId, date, slot, noOil: option.added_oil === 'none',
    entries: option.items.map(({ item, name }, index) => ({
      key: `suggested-${index}`,
      name,
      item: {
        kind: 'equivalence', equivalence_version_id: item.equivalence_version_id, role: item.role,
        evidence: item.evidence, leftovers: false, quantity: { amount: item.quantity.amount, unit: item.quantity.unit },
      },
    })),
  }
}

export function readPrefill(state: unknown, userId: string, date: string, slot: string | null): SuggestionPrefill | undefined {
  if (!state || typeof state !== 'object' || !('suggestion' in state)) return undefined
  const suggestion = state.suggestion as SuggestionPrefill | undefined
  return suggestion?.userId === userId && suggestion.date === date && suggestion.slot === slot && Array.isArray(suggestion.entries) ? suggestion : undefined
}
