import { z } from 'zod'
import { ApiError } from '@/api/http'
import type { Schema } from '@/api/client'

export const blocks = ['PROT', 'CHO', 'VEG_A', 'VEG_B', 'FAT', 'FRUIT'] as const satisfies readonly Schema['Block'][]
export const variants = ['training', 'rest'] as const
export const variantLabels = { training: 'Entrenamiento', rest: 'Descanso' }
export const shortText = z.string().trim().min(1, 'Completá este campo.').max(200, 'Usá hasta 200 caracteres.')
export const localDate = z.iso.date('Ingresá una fecha válida.')
export const decimal = z.string().trim().regex(/^\d{1,14}(?:[.,]\d{1,12})?$/, 'Ingresá un número desde 0 con hasta 14 enteros y 12 decimales.')
  .transform((value) => value.replace(',', '.'))

function decimalUnits(value: string) {
  const [whole, fraction = ''] = value.split('.')
  return BigInt(whole + fraction.padEnd(12, '0'))
}

export function decimalGreater(left: string, right: string) {
  return decimalUnits(left) > decimalUnits(right)
}

export const positiveDecimal = decimal.refine((value) => decimalGreater(value, '0'), 'Ingresá un número mayor que 0.')
export const optionalDecimal = z.union([z.literal(''), decimal])
export const formatDecimal = (value: string) => value.replace(/(\.\d*?[1-9])0+$|\.0+$/, '$1').replace('.', ',')
export const formatDate = (value: string) => value.slice(0, 10).split('-').reverse().join('/')

export function saveError(error: unknown, conflict = 'Los datos cambiaron. Revisá la versión actual antes de guardar.') {
  if (error instanceof ApiError) {
    if (error.status === 401) return 'Tu sesión venció. Volvé a ingresar y guardá otra vez.'
    if (error.status === 403) return 'No pudimos autorizar el cambio. Volvé a ingresar e intentá de nuevo.'
    if (error.status === 404) return 'No encontramos el recurso. Revisá si todavía está disponible.'
    if (error.status === 409) return conflict
    if (error.status === 422) return 'Revisá los datos que ingresaste y volvé a intentar.'
  }
  return 'No pudimos guardar los cambios. Revisá la conexión y volvé a intentar.'
}
