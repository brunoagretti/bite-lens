import { zodResolver } from '@hookform/resolvers/zod'
import { useFieldArray, useForm, useWatch, type UseFormReturn } from 'react-hook-form'
import type { z } from 'zod'
import type { Schema } from '@/api/client'
import { Button } from '@/components/ui/button'
import { blocks, formatDate, saveError, variantLabels, variants } from './fields'
import { CheckField, FormError, SaveButton, SelectField, TextAreaField, TextField } from './SetupUI'
import { newSlot, planDefaults, planForm, planPayload, type PlanDraft } from './planForm'

type PlanForm = UseFormReturn<PlanDraft, unknown, z.output<typeof planForm>>
type TargetPath = `slots.${number}.targets.${Schema['Variant']}.${Schema['Block']}`

function TargetFields({ form, name, block }: {
  form: PlanForm
  name: TargetPath
  block: Schema['Block']
}) {
  const mode = useWatch({ control: form.control, name: `${name}.mode` })
  const numericFields = ['min', 'max', 'weight'] as const
  const labels = { min: 'Mínimo', max: 'Máximo', weight: 'Peso' }

  return <fieldset className="grid min-w-0 gap-3 border-t py-3">
    <legend className="px-1 font-semibold">{block}</legend>
    <SelectField label={`Objetivo ${block}`} {...form.register(`${name}.mode`)}>
      <option value="pending">Pendiente de cargar</option>
      <option value="unprescribed">No prescrito</option>
      <option value="range">Rango o cero explícito</option>
    </SelectField>
    {mode === 'range' && <div className="grid min-w-0 gap-3 sm:grid-cols-3">
      {numericFields.map((field) => {
        const path = `${name}.${field}` as const
        return <TextField key={field} label={`${labels[field]} ${block}`} inputMode="decimal" required
          error={form.getFieldState(path, form.formState).error?.message} {...form.register(path)} />
      })}
    </div>}
  </fieldset>
}

export function PlanEditor({ version, onSave }: {
  version?: Schema['PlanVersionView']
  onSave: (payload: Schema['PlanVersionInput']) => Promise<void>
}) {
  const form = useForm<PlanDraft, unknown, z.output<typeof planForm>>({
    resolver: zodResolver(planForm),
    defaultValues: planDefaults(version),
  })
  const { register, control, handleSubmit, setError, formState } = form
  const { errors, isSubmitting } = formState
  const { fields, append, remove } = useFieldArray({ control, name: 'slots' })

  async function save(values: z.output<typeof planForm>) {
    try {
      await onSave(planPayload(values))
    } catch (error) {
      setError('root', { message: saveError(error, version
        ? 'Revisá la fecha de inicio. Tiene que ser posterior a la última versión y no puede estar en el pasado.'
        : 'Revisá la fecha de inicio y si ya cargaste un plan en esta cuenta.') })
    }
  }

  return <form noValidate className="grid min-w-0 gap-5" onSubmit={handleSubmit(save)}>
    <fieldset disabled={isSubmitting} className="grid min-w-0 gap-5">
      <TextField label="Fecha de inicio" type="date" hint={version
        ? `Última versión desde el ${formatDate(version.effective_from)}. Si dejás la fecha vacía, el sistema propone la próxima fecha según tus registros.`
        : 'Dejá la fecha vacía para que el sistema elija el primer día disponible.'}
        error={errors.effective_from?.message} {...register('effective_from')} />
      <SelectField label="Origen del plan" {...register('source')}>
        <option value="professional">Profesional</option>
        <option value="self_defined">Propio</option>
      </SelectField>
      <TextAreaField label="Indicaciones" rows={3} error={errors.instructions?.message} {...register('instructions')} />
      <h2 className="text-xl font-semibold">Comidas y objetivos</h2>
      <p className="text-sm text-muted-foreground">Para indicar un límite de cero bloques, cargá 0 como mínimo y máximo. El servidor guarda los objetivos pendientes como no prescritos. El peso permite darle más importancia a un bloque.</p>
      {fields.map((slot, index) => <fieldset key={slot.id} className="grid min-w-0 gap-3 rounded-lg border bg-card p-3 sm:p-4">
        <legend className="px-1 font-semibold">Comida {index + 1}</legend>
        <TextField label="Nombre de la comida" required error={errors.slots?.[index]?.label?.message} {...register(`slots.${index}.label`)} />
        <TextField label="Horario" type="time" step="any" required error={errors.slots?.[index]?.local_time?.message} {...register(`slots.${index}.local_time`)} />
        <CheckField label="Comida obligatoria (desmarcá si es condicional)" {...register(`slots.${index}.required`)} />
        {variants.map((variant) => <details key={variant} open={errors.slots?.[index]?.targets?.[variant] ? true : undefined} className="rounded-md border px-2 sm:px-3">
          <summary className="min-h-[44px] cursor-pointer py-3 font-medium">{variantLabels[variant]}</summary>
          <div className="grid gap-3 pb-3">
            {blocks.map((block) => <TargetFields key={block} form={form} name={`slots.${index}.targets.${variant}.${block}`} block={block} />)}
          </div>
        </details>)}
        <div><Button type="button" variant="outline" disabled={fields.length <= 1} aria-label={`Quitar comida ${index + 1}`} onClick={() => remove(index)}>Quitar comida</Button></div>
      </fieldset>)}
      <FormError message={errors.slots?.root?.message ?? errors.slots?.message} />
      <div><Button type="button" variant="outline" disabled={fields.length >= 30} onClick={() => {
        append(newSlot(`slot_${crypto.randomUUID().replaceAll('-', '')}`), { focusName: `slots.${fields.length}.label` })
      }}>Agregar comida</Button></div>
    </fieldset>
    <FormError message={errors.root?.message ?? (Object.keys(errors).length ? 'Revisá los campos marcados antes de guardar.' : undefined)} />
    <SaveButton busy={isSubmitting} label={version ? 'Guardar nueva versión' : 'Crear plan'} />
  </form>
}
