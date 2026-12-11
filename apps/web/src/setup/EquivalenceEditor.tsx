import { zodResolver } from '@hookform/resolvers/zod'
import { useFieldArray, useForm, useWatch, type UseFormReturn } from 'react-hook-form'
import type { z } from 'zod'
import type { Schema } from '@/api/client'
import { Button } from '@/components/ui/button'
import { blocks, saveError } from './fields'
import {
  allergenLabels, equivalenceDefaults, equivalenceForm, equivalencePayload, methodLabels,
  nutrientLabels, nutrients, oilLabels, scalingLabels, sourceLabels, unitLabels, type EquivalenceDraft,
} from './equivalenceForm'
import { IngredientCatalog, IngredientPicker } from './IngredientPicker'
import { CheckField, FormError, SaveButton, SelectField, TextAreaField, TextField } from './SetupUI'

type EditorForm = UseFormReturn<EquivalenceDraft, unknown, z.output<typeof equivalenceForm>>

function IngredientRow({ form, index, catalog, onRemove }: {
  form: EditorForm
  index: number
  catalog: Schema['EquivalenceSummary'][]
  onRemove: () => void
}) {
  const path = `composition.ingredients.${index}` as const
  const versionPath = `${path}.equivalence_version_id` as const
  const versionId = useWatch({ control: form.control, name: versionPath })
  return <fieldset className="grid min-w-0 gap-3 rounded-lg border p-3">
    <legend className="px-1 font-semibold">Ingrediente {index + 1}</legend>
    <IngredientPicker catalog={catalog} versionId={versionId} onSelect={(value) => {
      form.setValue(versionPath, value, { shouldDirty: true, shouldValidate: form.formState.isSubmitted })
    }} />
    <TextField label="Identificador de la versión" required autoCapitalize="none" spellCheck={false}
      error={form.getFieldState(versionPath, form.formState).error?.message} {...form.register(versionPath)} />
    <TextField label="Cantidad del ingrediente" inputMode="decimal" required hint="Usá la unidad de la versión que elegiste."
      error={form.getFieldState(`${path}.quantity`, form.formState).error?.message} {...form.register(`${path}.quantity`)} />
    <SelectField label="Aceite" {...form.register(`${path}.oil`)}>
      <option value="">Sin indicación</option>
      {Object.entries(oilLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
    </SelectField>
    <div><Button type="button" variant="outline" aria-label={`Quitar ingrediente ${index + 1}`} onClick={onRemove}>Quitar ingrediente</Button></div>
  </fieldset>
}

function Ingredients({ form, excludeId }: { form: EditorForm; excludeId?: string }) {
  const { fields, append, remove } = useFieldArray({ control: form.control, name: 'composition.ingredients' })
  const error = form.getFieldState('composition.ingredients', form.formState).error
  const arrayError = error && ('root' in error ? (error.root as { message?: string })?.message : error.message)
  return <fieldset className="grid min-w-0 gap-3">
    <legend className="mb-2 text-lg font-semibold">Ingredientes de la receta</legend>
    <IngredientCatalog excludeId={excludeId}>{(catalog) => <>
      {fields.map((ingredient, index) => <IngredientRow key={ingredient.id} form={form} index={index}
        catalog={catalog} onRemove={() => remove(index)} />)}
    </>}</IngredientCatalog>
    <FormError message={arrayError} />
    <div><Button type="button" variant="outline" disabled={fields.length >= 100} onClick={() => {
      append({ equivalence_version_id: '', quantity: '', oil: '' })
    }}>Agregar ingrediente</Button></div>
  </fieldset>
}

function NutrientFields({ form, nutrient }: { form: EditorForm; nutrient: Schema['Nutrient'] }) {
  const name = `nutrients.${nutrient}` as const
  const entered = useWatch({ control: form.control, name: `${name}.entered` })
  const label = nutrientLabels[nutrient]
  return <fieldset className="grid min-w-0 gap-3 border-t pt-2 pb-3">
    <legend className="px-1 font-medium">{label}</legend>
    <CheckField label={`Cargar ${label.toLowerCase()}`} {...form.register(`${name}.entered`)} />
    {entered && <>
      <TextField label={`Cantidad de ${label.toLowerCase()}`} inputMode="decimal" hint="Dejá el valor en blanco si es desconocido."
        error={form.getFieldState(`${name}.amount`, form.formState).error?.message} {...form.register(`${name}.amount`)} />
      <TextField label={`Fuente de ${label.toLowerCase()}`} required
        error={form.getFieldState(`${name}.source`, form.formState).error?.message} {...form.register(`${name}.source`)} />
    </>}
  </fieldset>
}

export function EquivalenceEditor({ version, onSave }: {
  version?: Schema['EquivalenceVersionView']
  onSave: (payload: Schema['EquivalenceInput']) => Promise<void>
}) {
  const form = useForm<EquivalenceDraft, unknown, z.output<typeof equivalenceForm>>({
    defaultValues: equivalenceDefaults(version),
    resolver: zodResolver(equivalenceForm),
  })
  const { control, register, handleSubmit, setError, formState } = form
  const { errors, isSubmitting } = formState
  const unit = useWatch({ control, name: 'reference_quantity.unit' })
  const method = useWatch({ control, name: 'composition.method' })
  const compositionMethod = register('composition.method')

  async function save(values: z.output<typeof equivalenceForm>) {
    try {
      await onSave(equivalencePayload(values))
    } catch (error) {
      setError('root', { message: saveError(error, 'Esta equivalencia cambió desde que la abriste. Revisá la versión vigente antes de guardar.') })
    }
  }

  return <form noValidate className="grid min-w-0 gap-5" onSubmit={handleSubmit(save)}>
    <fieldset disabled={isSubmitting} className="grid min-w-0 gap-5">
      <TextField label="Nombre" required error={errors.name?.message} {...register('name')} />
      <TextField label="Preparación" required error={errors.preparation?.message} {...register('preparation')} />
      <fieldset className="grid min-w-0 gap-3 rounded-lg border bg-card p-3 sm:p-4">
        <legend className="px-1 font-semibold">Porción de referencia</legend>
        <TextField label="Cantidad de referencia" inputMode="decimal" required
          error={errors.reference_quantity?.amount?.message} {...register('reference_quantity.amount')} />
        <SelectField label="Unidad de referencia" {...register('reference_quantity.unit')}>
          {Object.entries(unitLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </SelectField>
        {unit === 'household' && <>
          <TextField label="Descripción de la medida casera" required
            error={form.getFieldState('reference_quantity.household_description', formState).error?.message} {...register('reference_quantity.household_description')} />
          <TextField label="Masa de la medida casera (g)" inputMode="decimal" required
            error={form.getFieldState('reference_quantity.household_mass_g', formState).error?.message} {...register('reference_quantity.household_mass_g')} />
        </>}
      </fieldset>
      <SelectField label="Escalado" {...register('scaling')}>
        {Object.entries(scalingLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </SelectField>
      <SelectField label="Composición" {...compositionMethod} onChange={(event) => {
        void compositionMethod.onChange(event)
        if (event.target.value === 'recipe_ingredients' && !form.getValues('composition.ingredients')) {
          form.setValue('composition.ingredients', [])
        }
      }}>
        {Object.entries(methodLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </SelectField>
      {method === 'recipe_ingredients' ? <Ingredients form={form} excludeId={version?.equivalence_id} />
        : <fieldset className="grid min-w-0 gap-3 rounded-lg border bg-card p-3 sm:p-4">
          <legend className="px-1 font-semibold">Bloques por porción</legend>
          <p className="text-sm text-muted-foreground">Cargá 0 si el bloque está ausente. Dejalo en blanco si es desconocido. VEG_C se guarda como CHO.</p>
          <SelectField label="Código de origen para CHO" {...register('composition.choCode')}>
            <option value="CHO">CHO</option>
            <option value="VEG_C">VEG_C</option>
          </SelectField>
          <div className="grid min-w-0 gap-3 sm:grid-cols-2">
            {blocks.map((block) => <TextField key={block} label={block} inputMode="decimal"
              error={form.getFieldState(`composition.blocks.${block}`, formState).error?.message}
              {...register(`composition.blocks.${block}`)} />)}
          </div>
        </fieldset>}
      <SelectField label="Origen" {...register('source')}>
        {Object.entries(sourceLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </SelectField>
      <TextAreaField label="Nota sobre el origen" rows={3} error={errors.source_note?.message} {...register('source_note')} />
      <SelectField label="Estado de alérgenos" {...register('allergen_status')}>
        {Object.entries(allergenLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </SelectField>
      <details open={errors.nutrients ? true : undefined} className="rounded-lg border bg-card px-3">
        <summary className="min-h-[44px] cursor-pointer py-3 font-semibold">Nutrientes por 100 g</summary>
        {nutrients.map((nutrient) => <NutrientFields key={nutrient} form={form} nutrient={nutrient} />)}
      </details>
    </fieldset>
    <FormError message={errors.root?.message ?? (Object.keys(errors).length ? 'Revisá los campos marcados antes de guardar.' : undefined)} />
    <SaveButton busy={isSubmitting} label={version ? 'Guardar nueva versión' : 'Crear equivalencia'} />
  </form>
}
