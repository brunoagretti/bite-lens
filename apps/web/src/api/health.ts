export type Readiness = 'ok' | 'unavailable'

export async function fetchReadiness(signal?: AbortSignal): Promise<Readiness> {
  try {
    const response = await fetch('/health/ready', { signal })
    return response.ok ? 'ok' : 'unavailable'
  } catch (error) {
    if (signal?.aborted) throw error
    return 'unavailable'
  }
}
