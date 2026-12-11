import { useEffect, useRef, useState, type ReactNode } from 'react'
import { createSetupClient } from '@/api/client'
import { endSession, readSession, type Session } from '@/api/session'
import { SessionContext, type SessionState } from './session-context'

export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<SessionState>({ status: 'checking' })
  const [attempt, setAttempt] = useState(0)
  const [{ setup, setCurrentSession }] = useState(() => {
    let current: Session | null = null
    return {
      setup: createSetupClient(() => current, (session) => {
        if (session !== current) return
        current = null
        setState({ status: 'signed-in', session, expired: true })
      }),
      setCurrentSession: (session: Session | null) => { current = session },
    }
  })
  const signOutRequest = useRef<Promise<void> | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    void readSession(controller.signal).then(
      (session) => {
        if (controller.signal.aborted) return
        setCurrentSession(session)
        setState(session ? { status: 'signed-in', session } : { status: 'signed-out' })
      },
      () => {
        if (!controller.signal.aborted) setState({ status: 'unavailable' })
      },
    )
    return () => controller.abort()
  }, [attempt, setCurrentSession])

  function retry() {
    setState({ status: 'checking' })
    setAttempt((previous) => previous + 1)
  }

  async function refreshAfterSignIn() {
    const session = await readSession()
    if (!session) throw new Error('Sign-in did not establish a session')
    setCurrentSession(session)
    setState({ status: 'signed-in', session })
  }

  async function signOut() {
    if (state.status !== 'signed-in') return
    if (signOutRequest.current) return signOutRequest.current

    const request = endSession(state.session.csrfToken).then(() => {
      setCurrentSession(null)
      setState({ status: 'signed-out' })
    }).finally(() => {
      signOutRequest.current = null
    })
    signOutRequest.current = request
    return request
  }

  return (
    <SessionContext.Provider value={{ state, setup, retry, refreshAfterSignIn, signOut }}>
      {children}
    </SessionContext.Provider>
  )
}
