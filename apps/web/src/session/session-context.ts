import { createContext, useContext } from 'react'
import type { SetupClient } from '@/api/client'
import type { Session } from '@/api/session'

export type SessionState =
  | { status: 'checking' | 'signed-out' | 'unavailable' }
  | { status: 'signed-in'; session: Session; expired?: boolean }

export const SessionContext = createContext<{
  state: SessionState
  setup: SetupClient
  retry: () => void
  refreshAfterSignIn: () => Promise<void>
  signOut: () => Promise<void>
} | null>(null)

export function useSession() {
  const context = useContext(SessionContext)
  if (!context) throw new Error('useSession requires a SessionProvider')
  return context
}
