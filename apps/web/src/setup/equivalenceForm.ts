import { z } from 'zod'
import type { Schema } from '@/api/client'
import { blocks, optionalDecimal, positiveDecimal, shortText } from './fields'

export const unitLabels = { g: 'g', ml: 'ml', unit: 'Unidad', household: 'Medida casera' } satisfies Record<Schema['ReferenceUnit'], string>
export const scalingLabels = { linear: 'Lineal', discrete: 'Discreta' } satisfies Record<Schema['Scaling'], string>
export const methodLabels = {
  not_compound: 'Alimento simple',
  direct_equivalence: 'Plato compuesto con bloques directos',
  recipe_ingredients: 'Receta calculada por ingredientes',
} satisfies Record<Schema['CompositeMethod'], string>
export const sourceLabels = { professional: 'Profesional', user_defined: 'Propia' } satisfies Record<Schema['EquivalenceSource'], string>
export const allergenLabels = { unknown: 'Sin revisar', reviewed: 'Revisado' } satisfies Record<Schema['AllergenStatus'], string>
export const oilLabels = { included: 'Incluido en la receta', added: 'Agregado al servir' } satisfies Record<Schema['Oil'], string>
export const nutrientLabels = {
  energy_kcal: 'Energía (kcal)', protein_g: 'Proteínas (g)', carbohydrate_g: 'Carbohidratos (g)',
  fat_g: 'Grasas (g)', fiber_g: 'Fibra (g)', sodium_mg: 'Sodio (mg)',
} satisfies Record<Schema['Nutrient'], string>
export const nutrients = ['energy_kcal', 'protein_g', 'carbohydrate_g', 'fat_g', 'fiber_g', 'sodium_mg'] as const satisfies readonly Schema['Nutrient'][]

const quantity = z.discriminatedUnion('unit', [
  z.object({ unit: z.enum(['g', 'ml', 'unit']), amount: positiveDecimal }),
  z.object({ unit: z.literal('household'), amount: positiveDecimal, household_description: shortText, household_mass_g: positiveDecimal }),
])

const ingredients = z.array(z.object({
  equivalence_version_id: z.guid('Elegí una versión o ingresá su identificador.'),
  quantity: positiveDecimal,
  oil: z.enum(['', 'included', 'added']),
})).min(1, 'Agregá al menos un ingrediente.').max(100, 'Podés agregar hasta 100 ingredientes.')

const composition = z.discriminatedUnion('method', [
  z.object({
    method: z.enum(['not_compound', 'direct_equivalence']),
    choCode: z.enum(['CHO', 'VEG_C']),
    blocks: z.record(z.enum(blocks), optionalDecimal),
  }),
  z.object({ method: z.literal('recipe_ingredients'), ingredients }),
])

const nutrient = z.discriminatedUnion('entered', [
  z.object({ entered: z.literal(false) }),
  z.object({ entered: z.literal(true), amount: optionalDecimal, source: shortText }),
])

export const equivalenceForm = z.object({
  name: shortText,
  preparation: shortText,
  reference_quantity: quantity,
  scaling: z.enum(['linear', 'discrete']),
  composition,
  source: z.enum(['professional', 'user_defined']),
  source_note: z.string().trim().max(4000, 'Usá hasta 4.000 caracteres.'),
  allergen_status: z.enum(['reviewed', 'unknown']),
  nutrients: z.record(z.enum(nutrients), nutrient),
})

export type EquivalenceDraft = z.input<typeof equivalenceForm>

export function equivalenceDefaults(version?: Schema['EquivalenceVersionView']): EquivalenceDraft {
  const reference = version?.reference_quantity
  const entries = Object.fromEntries(nutrients.map((key) => {
    const stored = version?.nutrients_per_100g?.[key]
    return [key, { entered: !!stored, amount: stored?.amount ?? '', source: stored?.source ?? '' }]
  })) as EquivalenceDraft['nutrients']
  const storedBlocks = Object.fromEntries(blocks.map((key) => [key, version?.blocks[key] ?? ''])) as Record<Schema['Block'], string>
  return {
    name: version?.name ?? '',
    preparation: version?.preparation ?? '',
    reference_quantity: reference?.unit === 'household'
      ? { ...reference, unit: 'household', household_description: reference.household_description ?? '', household_mass_g: reference.household_mass_g ?? '' }
      : { unit: reference?.unit ?? 'g', amount: reference?.amount ?? '' },
    scaling: version?.scaling ?? 'discrete',
    composition: version?.composite_method === 'recipe_ingredients' ? {
      method: 'recipe_ingredients',
      ingredients: (version.ingredients ?? []).map((row) => ({ ...row, oil: row.oil ?? '' })),
    } : { method: version?.composite_method ?? 'not_compound', blocks: storedBlocks, choCode: 'CHO' },
    source: version?.source ?? 'professional',
    source_note: version?.source_note ?? '',
    allergen_status: version?.allergen_status ?? 'unknown',
    nutrients: entries,
  }
}

export function equivalencePayload(draft: z.output<typeof equivalenceForm>): Schema['EquivalenceInput'] {
  const { composition, nutrients, source_note, ...details } = draft
  return {
    ...details,
    source_note: source_note || null,
    composite_method: composition.method,
    blocks: composition.method === 'recipe_ingredients' ? null : Object.fromEntries(blocks.map((block) => [
      block === 'CHO' ? composition.choCode : block, composition.blocks[block] || null,
    ])),
    ingredients: composition.method === 'recipe_ingredients'
      ? composition.ingredients.map((row) => ({ ...row, oil: row.oil || null })) : [],
    nutrients_per_100g: Object.fromEntries(Object.entries(nutrients).flatMap(([key, value]) =>
      value.entered ? [[key, { source: value.source, amount: value.amount || null }]] : [],
    )),
  }
}
