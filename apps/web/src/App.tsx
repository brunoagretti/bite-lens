import { useEffect, useState } from 'react'
import { fetchReadiness, type Readiness } from './api/health'

const statusText: Record<Readiness | 'checking', string> = {
  checking: 'Verificando la conexión con el servidor…',
  ok: 'Servidor disponible.',
  unavailable: 'El servidor no está disponible.',
}

export default function App() {
  const [status, setStatus] = useState<Readiness | 'checking'>('checking')

  useEffect(() => {
    const controller = new AbortController()
    fetchReadiness(controller.signal).then(setStatus, () => {})
    return () => controller.abort()
  }, [])

  return (
    <main>
      <h1>Bite Lens</h1>
      <p>Seguí tu plan de alimentación por bloques.</p>
      <p role="status">{statusText[status]}</p>
    </main>
  )
}
