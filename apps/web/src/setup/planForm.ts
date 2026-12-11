import { z } from 'zod'
import type { Schema } from '@/api/client'
import { blocks, decimal, decimalGreater, localDate, positiveDecimal, shortText, variants } from './fields'

const target = z.discriminatedUnion('mode', [
  z.object({ mode: z.literal('pending') }),
  z.object({ mode: z.literal('unprescribed') }),
  z.object({ mode: z.literal('range'), min: decimal, max: decimal, weight: positiveDecimal }),
]).superRefine((value, context) => {
  if (value.mode === 'range' && decimalGreater(value.min, value.max)) {
    context.addIssue({ code: 'custom', path: ['max'], message: 'El máximo tiene que ser igual o mayor que el mínimo.' })
  }
})

const byBlock = z.record(z.enum(blocks), target)
const slot = z.object({
  key: z.string(),
  label: shortText,
  local_time: z.string().regex(/^(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d{1,6})?)?$/, 'Ingresá un horario válido.'),
  required: z.boolean(),
  targets: z.object({ training: byBlock, rest: byBlock }),
})

export const planForm = z.object({
  effective_from: z.union([z.literal(''), localDate]),
  source: z.enum(['professional', 'self_defined']),
  instructions: z.string().trim().max(10000, 'Usá hasta 10.000 caracteres.'),
  slots: z.array(slot).min(1, 'Agregá al menos una comida.').max(30, 'Podés agregar hasta 30 comidas.'),
})

export type PlanDraft = z.input<typeof planForm>
type SlotDraft = PlanDraft['slots'][number]
type BlockDraft = SlotDraft['targets']['rest'][Schema['Block']]

function blockDefaults(values: Schema['TargetsBySlot-Output'][string] | undefined): SlotDraft['targets']['rest'] {
  const draft: Partial<SlotDraft['targets']['rest']> = {}
  for (const block of blocks) {
    const value = values?.[block]
    const entry: BlockDraft = value === undefined ? { mode: 'pending' } : value === null
      ? { mode: 'unprescribed' }
      : { mode: 'range', min: value.min, max: value.max, weight: value.weight }
    const defaults = { min: '', max: '', weight: '1', ...entry }
    draft[block] = defaults
  }
  // Every canonical block is initialized above.
  return draft as SlotDraft['targets']['rest']
}

export function newSlot(key: string, label = '', local_time = '', required = true): SlotDraft {
  return { key, label, local_time, required, targets: { training: blockDefaults(undefined), rest: blockDefaults(undefined) } }
}

export function planDefaults(version?: Schema['PlanVersionView']): PlanDraft {
  return {
    effective_from: '',
    source: version?.source ?? 'professional',
    instructions: version?.instructions ?? '',
    slots: version ? [...version.meal_slots].sort((a, b) => a.position - b.position).map((slot) => ({
      key: slot.key,
      label: slot.label,
      local_time: slot.local_time,
      required: slot.required,
      targets: {
        training: blockDefaults(version.variants.training.targets_by_slot[slot.key]),
        rest: blockDefaults(version.variants.rest.targets_by_slot[slot.key]),
      },
    })) : [
      newSlot('breakfast', 'Desayuno', '08:00'),
      newSlot('lunch', 'Almuerzo', '13:00'),
      newSlot('afternoon_snack', 'Merienda', '17:00'),
      newSlot('dinner', 'Cena', '21:00'),
      newSlot('dessert', 'Postre', '21:30', false),
    ],
  }
}

export function planPayload(draft: z.output<typeof planForm>): Schema['PlanVersionInput'] {
  const { slots, effective_from, ...details } = draft
  const variantsPayload: Schema['PlanVariants-Input'] = {
    training: { targets_by_slot: {} },
    rest: { targets_by_slot: {} },
  }
  for (const variant of variants) {
    for (const slot of slots) {
      const targets: Schema['TargetsBySlot-Input'][string] = {}
      for (const block of blocks) {
        const target = slot.targets[variant][block]
        if (target.mode === 'pending') continue
        targets[block] = target.mode === 'unprescribed'
          ? null
          : { min: target.min, max: target.max, weight: target.weight }
      }
      variantsPayload[variant].targets_by_slot[slot.key] = targets
    }
  }
  return {
    ...details,
    effective_from: effective_from || null,
    meal_slots: slots.map(({ targets: _targets, ...slot }, position) => ({ ...slot, position })),
    variants: variantsPayload,
  }
}
