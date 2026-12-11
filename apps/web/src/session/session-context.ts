import { createContext, useContext } from 'react'
import type { Session } from '@/api/session'

export type SessionState =
  | { status: 'checking' | 'signed-out' | 'unavailable' }
  | { status: 'signed-in'; session: Session }

export const SessionContext = createContext<{
  state: SessionState
  retry: () => void
  refreshAfterSignIn: () => Promise<void>
  signOut: () => Promise<void>
} | null>(null)

export function useSession() {
  const context = useContext(SessionContext)
  if (!context) throw new Error('useSession requires a SessionProvider')
  return context
}
