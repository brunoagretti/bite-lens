import { useEffect, useState } from 'react'

type LoadState<T> =
  | { status: 'loading' }
  | { status: 'ready'; data: T }
  | { status: 'error'; error: unknown }

export function useResource<T>(load: (signal: AbortSignal) => Promise<T>, revision = 0) {
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState<{ load: typeof load; attempt: number; revision: number; state: LoadState<T> }>()
  const state: LoadState<T> = result?.load === load && result.attempt === attempt && result.revision === revision
    ? result.state : { status: 'loading' }

  useEffect(() => {
    const controller = new AbortController()
    function settle(state: LoadState<T>) {
      if (!controller.signal.aborted) setResult({ load, attempt, revision, state })
    }
    void load(controller.signal).then(
      (data) => settle({ status: 'ready', data }),
      (error) => settle({ status: 'error', error }),
    )
    return () => controller.abort()
  }, [load, attempt, revision])

  return { state, retry: () => setAttempt((previous) => previous + 1) }
}
