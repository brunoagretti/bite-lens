import { zodResolver } from '@hookform/resolvers/zod'
import { useCallback, useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { ApiError } from '@/api/http'
import { Button } from '@/components/ui/button'
import { responseData, type Schema } from '@/api/client'
import { Card, CardContent } from '@/components/ui/card'
import { useSession } from '@/session/session-context'
import { formatDate, localDate, saveError, variantLabels, variants } from './fields'
import { CheckField, FormError, LoadError, Loading, SaveButton, SelectField, SetupPage, TextField } from './SetupUI'
import { useResource } from './useResource'
import { VariantPreview } from './VariantPreview'

const weekdays = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'] as const
const weekdayLabels = {
  monday: 'Lunes', tuesday: 'Martes', wednesday: 'Miércoles', thursday: 'Jueves',
  friday: 'Viernes', saturday: 'Sábado', sunday: 'Domingo',
} satisfies Record<Schema['Weekday'], string>
const weekForm = z.object({ training: z.record(z.enum(weekdays), z.boolean()) })
const overrideForm = z.object({ choice: z.enum(['weekly', ...variants]) })

function WeeklyPattern({ calendar, onSaved }: { calendar: Schema['CalendarView']; onSaved: () => void }) {
  const { setup: { client, write } } = useSession()
  const [saved, setSaved] = useState(false)
  const { register, handleSubmit, setError, reset, formState: { errors, isSubmitting, isDirty } } = useForm<z.input<typeof weekForm>>({
    resolver: zodResolver(weekForm),
    defaultValues: { training: Object.fromEntries(weekdays.map((day) => [day, calendar.training_weekdays.includes(day)])) },
  })

  async function save(values: z.output<typeof weekForm>) {
    setSaved(false)
    try {
      await client.PUT('/api/v1/training-calendar', {
        ...write(), body: { training_weekdays: weekdays.filter((day) => values.training[day]) },
      })
      setSaved(true)
      reset(values)
      onSaved()
    } catch (error) {
      setError('root', { message: saveError(error) })
    }
  }

  return <form noValidate className="grid gap-4" onSubmit={handleSubmit(save)}>
    <fieldset disabled={isSubmitting} className="grid gap-x-4 sm:grid-cols-2">
      <legend className="mb-2 font-medium">Marcá los días que entrenás</legend>
      {weekdays.map((day) => <CheckField key={day} label={weekdayLabels[day]} {...register(`training.${day}`)} />)}
    </fieldset>
    <FormError message={errors.root?.message} />
    <SaveButton busy={isSubmitting} saved={saved && !isDirty} label="Guardar semana" />
  </form>
}

export function OverrideForm({ day, onSaved }: { day: Schema['DayVariantView']; onSaved?: () => void }) {
  const { setup: { client, write } } = useSession()
  const [savedDay, setSavedDay] = useState(day)
  const [saved, setSaved] = useState(false)
  const [review, setReview] = useState<{ preview: Schema['ReEvaluationPreview']; labels: Record<string, string> }>()
  const { register, handleSubmit, setError, reset, formState: { errors, isSubmitting, isDirty } } = useForm<z.input<typeof overrideForm>>({
    resolver: zodResolver(overrideForm),
    defaultValues: { choice: day.overridden ? day.variant : 'weekly' },
  })

  async function selectedVariant(variant: Schema['Variant'] | null) {
    if (variant) return variant
    const calendar = responseData(await client.GET('/api/v1/training-calendar'))
    const weekday = weekdays[(new Date(`${day.date}T00:00:00Z`).getUTCDay() + 6) % 7]
    return calendar.training_weekdays.includes(weekday) ? 'training' : 'rest'
  }

  async function save({ choice }: z.output<typeof overrideForm>) {
    setSaved(false)
    const variant = choice === 'weekly' ? null : choice
    const path = { date: day.date }
    try {
      if (review && await selectedVariant(variant) !== review.preview.proposed_variant) {
        setReview(undefined)
        setError('root', { message: 'El patrón semanal cambió. Volvé a guardar para revisar la nueva variante.' })
        return
      }
      const updated = responseData(await client.PUT('/api/v1/days/{date}/variant', {
        params: { ...write().params, path },
        body: { variant, re_evaluate: !!review },
      }))
      setSavedDay(updated)
      setSaved(true)
      setReview(undefined)
      reset({ choice: updated.overridden ? updated.variant : 'weekly' })
      onSaved?.()
    } catch (error) {
      if (error instanceof ApiError && error.status === 409 && error.fields.re_evaluate === 'required') {
        try {
          const proposed = await selectedVariant(variant)
          const [preview, status] = await Promise.all([
            client.GET('/api/v1/days/{date}/re-evaluation', {
              params: { path, query: { variant: proposed } },
            }).then(responseData),
            client.GET('/api/v1/days/{date}', { params: { path } }).then(responseData),
          ])
          setReview({ preview, labels: Object.fromEntries(status.slots.map((slot) => [slot.key, slot.label])) })
        } catch {
          setError('root', { message: 'No pudimos cargar la vista previa. Volvé a intentar.' })
        }
      } else {
        setError('root', { message: saveError(error) })
      }
    }
  }

  return <form className="grid gap-4" noValidate onSubmit={handleSubmit(save)}>
    <p>{formatDate(day.date)} · {variantLabels[savedDay.variant]} · {savedDay.overridden ? 'Excepción' : 'Patrón semanal'}</p>
    <SelectField label="Variante para esta fecha" disabled={isSubmitting || !!review} {...register('choice')}>
      <option value="weekly">Seguir el patrón semanal</option>
      {variants.map((variant) => <option key={variant} value={variant}>{variantLabels[variant]}</option>)}
    </SelectField>
    {review && <>
      <VariantPreview preview={review.preview} labels={review.labels} />
      <div><Button type="button" variant="outline" disabled={isSubmitting} onClick={() => setReview(undefined)}>Cancelar reevaluación</Button></div>
    </>}
    <FormError message={errors.root?.message} />
    <SaveButton busy={isSubmitting} saved={saved && !isDirty} label={review ? 'Confirmar cambio y reevaluar' : 'Guardar variante'} />
  </form>
}

function DayOverride({ weekRevision }: { weekRevision: number }) {
  const [date, setDate] = useState('')
  const { setup: { client } } = useSession()
  const valid = localDate.safeParse(date).success
  const load = useCallback(async (signal: AbortSignal) => {
    if (!valid) return null
    return responseData(await client.GET('/api/v1/days/{date}/variant', {
      params: { path: { date } }, signal,
    }))
  }, [client, date, valid])
  const { state, retry } = useResource(load, weekRevision)

  return <div className="grid gap-4">
    <TextField label="Fecha de la excepción" type="date" value={date}
      error={date && !valid ? 'Ingresá una fecha válida.' : undefined}
      onChange={(event) => setDate(event.target.value)} />
    {valid && state.status === 'loading' && <Loading />}
    {valid && state.status === 'error' && <LoadError error={state.error} retry={retry} />}
    {state.status === 'ready' && state.data && <OverrideForm day={state.data} />}
  </div>
}

export function CalendarScreen() {
  const { setup: { client } } = useSession()
  const [weekRevision, setWeekRevision] = useState(0)
  const load = useCallback(async (signal: AbortSignal) => responseData(await client.GET('/api/v1/training-calendar', { signal })), [client])
  const { state, retry } = useResource(load)

  return <SetupPage title="Calendario de entrenamiento" back={{ to: '/plan', label: 'Volver al plan' }}>
    <Card><CardContent className="grid gap-4">
      <h2 className="text-xl font-semibold">Semana habitual</h2>
      {state.status === 'loading' && <Loading />}
      {state.status === 'error' && <LoadError error={state.error} retry={retry} />}
      {state.status === 'ready' && <WeeklyPattern calendar={state.data} onSaved={() => setWeekRevision((value) => value + 1)} />}
    </CardContent></Card>
    <Card><CardContent className="grid gap-4">
      <h2 className="text-xl font-semibold">Excepción por fecha</h2>
      <DayOverride weekRevision={weekRevision} />
    </CardContent></Card>
  </SetupPage>
}
