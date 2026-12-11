import { useCallback } from 'react'
import { useSearchParams } from 'react-router'
import { responseData } from '@/api/client'
import { useSession } from '@/session/session-context'
import { localDate } from '@/setup/fields'
import { useResource } from '@/setup/useResource'

function dateInZone(timeZone: string) {
  const parts = new Intl.DateTimeFormat('en', { timeZone, year: 'numeric', month: '2-digit', day: '2-digit' })
    .formatToParts(new Date())
  return ['year', 'month', 'day'].map((part) => parts.find(({ type }) => type === part)?.value).join('-')
}

/** The account's local today, from the profile time zone. Empty while the profile loads. */
export function useToday() {
  const { setup: { client } } = useSession()
  const load = useCallback(async (signal: AbortSignal) =>
    responseData(await client.GET('/api/v1/profile', { signal })), [client])
  const profile = useResource(load)
  const today = profile.state.status === 'ready'
    ? dateInZone(profile.state.data.timezone ?? 'America/Argentina/Buenos_Aires') : ''
  return { today, profile }
}

export function useDiaryDate() {
  const [search, setSearch] = useSearchParams()
  const { today, profile } = useToday()
  const requested = localDate.safeParse(search.get('fecha'))
  return {
    date: requested.success ? requested.data : today,
    today,
    setDate: (date: string) => {
      if (localDate.safeParse(date).success) setSearch((current) => {
        const next = new URLSearchParams(current)
        next.set('fecha', date)
        next.delete('turno')
        return next
      })
    },
    profile,
  }
}

export function useDay(date: string) {
  const { setup: { client } } = useSession()
  const load = useCallback(async (signal: AbortSignal) => date
    ? responseData(await client.GET('/api/v1/days/{date}', { params: { path: { date } }, signal }))
    : null, [client, date])
  return useResource(load)
}
