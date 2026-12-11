import { zodResolver } from '@hookform/resolvers/zod'
import { useCallback, useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { ApiError } from '@/api/http'
import { responseData, type Schema } from '@/api/client'
import { Card, CardContent } from '@/components/ui/card'
import { useSession } from '@/session/session-context'
import { saveError } from './fields'
import { FormError, LoadError, Loading, SaveButton, SelectField, TextField } from './SetupUI'
import { useResource } from './useResource'

const profileForm = z.object({
  timezone: z.string().trim().min(1, 'Ingresá una zona horaria.').max(64, 'Usá hasta 64 caracteres.'),
  locale: z.string().trim().regex(/^[a-z]{2,3}(?:-[A-Z]{2})?$/, 'Usá un código como es-AR.'),
  units: z.enum(['metric', 'imperial']),
})

function ProfileForm({ profile }: { profile: Schema['ProfileView'] }) {
  const { setup: { client, write } } = useSession()
  const [saved, setSaved] = useState(false)
  const { register, handleSubmit, setError, reset, formState: { errors, isSubmitting, isDirty } } = useForm({
    resolver: zodResolver(profileForm),
    defaultValues: profile,
  })

  async function save(body: z.output<typeof profileForm>) {
    setSaved(false)
    try {
      const updated = responseData(await client.PUT('/api/v1/profile', { ...write(), body }))
      setSaved(true)
      reset(updated)
    } catch (error) {
      if (error instanceof ApiError && error.status === 422 && error.fields['body.timezone']) {
        setError('timezone', { message: 'Ingresá una zona horaria válida, por ejemplo America/Argentina/Cordoba.' })
        return
      }
      setError('root', { message: saveError(error) })
    }
  }

  return <form noValidate className="grid min-w-0 gap-4" onSubmit={handleSubmit(save)}>
    <fieldset disabled={isSubmitting} className="grid min-w-0 gap-4">
      <TextField label="Zona horaria" required hint="Ingresá un nombre como America/Argentina/Cordoba."
        error={errors.timezone?.message} {...register('timezone')} />
      <TextField label="Configuración regional" required hint="Por ejemplo, es-AR."
        error={errors.locale?.message} {...register('locale')} />
      <SelectField label="Unidades" {...register('units')}>
        <option value="metric">Métricas</option>
        <option value="imperial">Imperiales</option>
      </SelectField>
    </fieldset>
    <FormError message={errors.root?.message} />
    <SaveButton busy={isSubmitting} saved={saved && !isDirty} label="Guardar perfil" />
  </form>
}

export function ProfileSettings() {
  const { setup: { client } } = useSession()
  const load = useCallback(async (signal: AbortSignal) => responseData(await client.GET('/api/v1/profile', { signal })), [client])
  const { state, retry } = useResource(load)

  return <Card>
    <CardContent className="grid gap-4">
      <h2 className="text-xl font-semibold">Perfil</h2>
      {state.status === 'loading' && <Loading />}
      {state.status === 'error' && <LoadError error={state.error} retry={retry} />}
      {state.status === 'ready' && <ProfileForm profile={state.data} />}
    </CardContent>
  </Card>
}
