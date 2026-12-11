import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { ApiError } from '@/api/http'
import { devLogin } from '@/api/dev-login'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { copy } from '@/strings'
import { useSession } from './session-context'

const handleForm = z.object({
  handle: z.string().trim().min(1, copy.session.handleRequired)
    .regex(/^[a-z][a-z0-9_-]{0,39}$/, copy.session.handleInvalid),
})

export function DevSignInForm() {
  const { refreshAfterSignIn } = useSession()
  const { register, handleSubmit, setError, formState: { errors, isSubmitting } } = useForm({
    resolver: zodResolver(handleForm),
    defaultValues: { handle: '' },
  })

  async function submit({ handle }: z.infer<typeof handleForm>) {
    try {
      await devLogin(handle)
      await refreshAfterSignIn()
    } catch (error) {
      if (error instanceof ApiError && error.status === 422) {
        setError('handle', { message: copy.session.handleRejected }, { shouldFocus: true })
        return
      }
      setError('root', { message: copy.session.genericError })
    }
  }

  return (
    <form className="grid gap-4" noValidate onSubmit={handleSubmit(submit)}>
      <div className="grid gap-2">
        <Label htmlFor="handle">{copy.session.handle}</Label>
        <Input
          id="handle"
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          required
          aria-invalid={!!errors.handle}
          aria-describedby={errors.handle ? 'handle-error' : undefined}
          {...register('handle')}
        />
        {errors.handle && <p id="handle-error" role="alert" className="text-sm text-destructive">{errors.handle.message}</p>}
      </div>
      {errors.root && <Alert variant="destructive"><AlertDescription>{errors.root.message}</AlertDescription></Alert>}
      <Button type="submit" disabled={isSubmitting}>
        {isSubmitting ? copy.session.submitting : copy.session.submit}
      </Button>
      <span role="status" className="sr-only">{isSubmitting ? copy.session.submitting : ''}</span>
    </form>
  )
}
