import { useEffect, useRef, useState, type ReactNode } from 'react'
import { endSession, readSession } from '@/api/session'
import { SessionContext, type SessionState } from './session-context'

export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<SessionState>({ status: 'checking' })
  const [attempt, setAttempt] = useState(0)
  const signOutRequest = useRef<Promise<void> | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    void readSession(controller.signal).then(
      (session) => {
        if (controller.signal.aborted) return
        setState(session ? { status: 'signed-in', session } : { status: 'signed-out' })
      },
      () => {
        if (!controller.signal.aborted) setState({ status: 'unavailable' })
      },
    )
    return () => controller.abort()
  }, [attempt])

  function retry() {
    setState({ status: 'checking' })
    setAttempt((previous) => previous + 1)
  }

  async function refreshAfterSignIn() {
    const session = await readSession()
    if (!session) throw new Error('Sign-in did not establish a session')
    setState({ status: 'signed-in', session })
  }

  async function signOut() {
    if (state.status !== 'signed-in') return
    if (signOutRequest.current) return signOutRequest.current

    const request = endSession(state.session.csrfToken).then(() => {
      setState({ status: 'signed-out' })
    }).finally(() => {
      signOutRequest.current = null
    })
    signOutRequest.current = request
    return request
  }

  return (
    <SessionContext.Provider value={{ state, retry, refreshAfterSignIn, signOut }}>
      {children}
    </SessionContext.Provider>
  )
}
