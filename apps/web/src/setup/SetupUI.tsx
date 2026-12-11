import { useId, type ComponentProps, type ReactNode } from 'react'
import { Link } from 'react-router'
import { ApiError } from '@/api/http'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { PageTitle } from '@/components/PageTitle'
import { copy } from '@/strings'
import { cn } from '@/lib/utils'

const controlClass = 'min-h-[44px] w-full min-w-0 rounded-md border border-input bg-card px-3 py-2 text-base aria-invalid:border-destructive'

export function SetupPage({ title, back, children }: { title: string; back?: { to: string; label: string }; children: ReactNode }) {
  return <div className="grid min-w-0 gap-5 [overflow-wrap:anywhere]">
    <PageTitle>{title}</PageTitle>
    {back && <div><Button variant="outline" asChild><Link to={back.to}>{back.label}</Link></Button></div>}
    {children}
  </div>
}

export function TextField({ label, error, hint, ...props }: ComponentProps<typeof Input> & { label: string; error?: string; hint?: string }) {
  const id = useId()
  return <div className="grid min-w-0 gap-2">
    <Label htmlFor={id}>{label}</Label>
    <Input {...props} id={id} aria-invalid={!!error}
      aria-describedby={[error && `${id}-error`, hint && `${id}-hint`].filter(Boolean).join(' ') || undefined} />
    {error && <p id={`${id}-error`} className="text-sm text-destructive">{error}</p>}
    {hint && <p id={`${id}-hint`} className="text-sm text-muted-foreground">{hint}</p>}
  </div>
}

export function SelectField({ label, error, children, className, ...props }: ComponentProps<'select'> & { label: string; error?: string }) {
  const id = useId()
  return <div className="grid min-w-0 gap-2">
    <Label htmlFor={id}>{label}</Label>
    <select {...props} id={id} className={cn(controlClass, className)} aria-invalid={!!error} aria-describedby={error ? `${id}-error` : undefined}>{children}</select>
    {error && <p id={`${id}-error`} className="text-sm text-destructive">{error}</p>}
  </div>
}

export function TextAreaField({ label, error, ...props }: ComponentProps<'textarea'> & { label: string; error?: string }) {
  const id = useId()
  return <div className="grid min-w-0 gap-2">
    <Label htmlFor={id}>{label}</Label>
    <textarea {...props} id={id} className={controlClass} aria-invalid={!!error} aria-describedby={error ? `${id}-error` : undefined} />
    {error && <p id={`${id}-error`} className="text-sm text-destructive">{error}</p>}
  </div>
}

export function CheckField({ label, ...props }: ComponentProps<'input'> & { label: string }) {
  return <label className="flex min-h-[44px] cursor-pointer items-center gap-3">
    <input {...props} type="checkbox" className="size-5 shrink-0 accent-primary" />
    {label}
  </label>
}

export function LoadError({ retry, error }: { retry: () => void; error: unknown }) {
  const missing = error instanceof ApiError && error.status === 404
  const message = missing ? 'No encontramos estos datos. Revisá si todavía están disponibles.'
    : 'No pudimos cargar los datos. Revisá la conexión y volvé a intentar.'
  return <div className="grid justify-items-start gap-3">
    <FormError message={message} />
    <Button variant="outline" onClick={retry}>{copy.retry}</Button>
  </div>
}

export function Loading() {
  return <p role="status" className="text-muted-foreground">Cargando…</p>
}

export function FormError({ message }: { message?: string }) {
  return message ? <Alert variant="destructive" role="alert"><AlertDescription>{message}</AlertDescription></Alert> : null
}

export function SaveButton({ busy, label = 'Guardar', saved = false }: { busy: boolean; label?: string; saved?: boolean }) {
  return <div className="grid justify-items-start gap-2">
    <Button type="submit" disabled={busy} className="h-auto max-w-full whitespace-normal">{busy ? 'Guardando…' : label}</Button>
    <span role="status" className="text-sm text-muted-foreground">{busy ? 'Guardando…' : saved ? 'Cambios guardados.' : ''}</span>
  </div>
}
