import { useEffect, useRef } from 'react'
import { useLocation } from 'react-router'
import { useSession } from '@/session/session-context'
import { copy } from '@/strings'

export function PageTitle({ children }: { children: string }) {
  const title = useRef<HTMLHeadingElement>(null)
  const { pathname } = useLocation()
  const { state } = useSession()
  const expired = state.status === 'signed-in' && state.expired

  useEffect(() => {
    if (title.current?.closest('[hidden]')) return
    document.title = `${children} | ${copy.brand}`
    title.current?.focus()
  }, [children, pathname, expired])

  return <h1 ref={title} tabIndex={-1} className="text-3xl font-bold tracking-tight">{children}</h1>
}

