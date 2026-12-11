import { lazy, Suspense, useState, type ReactNode } from 'react'
import { CalendarDays, ChevronRight, Ellipsis, NotebookPen, PanelsTopLeft } from 'lucide-react'
import { Link, NavLink, Navigate, Outlet, Route, Routes, useLocation } from 'react-router'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { SessionProvider } from '@/session/SessionProvider'
import { useSession } from '@/session/session-context'
import { copy } from '@/strings'
import { PageTitle } from '@/components/PageTitle'
import { ActivePlanScreen, PlanEditorScreen, PlanVersionScreen } from '@/setup/PlanScreens'
import { CalendarScreen } from '@/setup/CalendarScreen'
import { EquivalenceDetailScreen, EquivalenceEditorScreen, EquivalencesScreen } from '@/setup/EquivalenceScreens'
import { ProfileSettings } from '@/setup/ProfileSettings'
import { Loading } from '@/setup/SetupUI'

const DayScreen = lazy(() => import('@/logging/DayScreen').then(({ DayScreen }) => ({ default: DayScreen })))
const LoggingScreen = lazy(() => import('@/logging/LoggingScreen').then(({ LoggingScreen }) => ({ default: LoggingScreen })))
const MealScreen = lazy(() => import('@/logging/MealScreen').then(({ MealScreen }) => ({ default: MealScreen })))

const WeekScreen = lazy(() => import('@/summaries/WeekScreen').then(({ WeekScreen }) => ({ default: WeekScreen })))
const SuggestionsScreen = lazy(() => import('@/summaries/SuggestionsScreen').then(({ SuggestionsScreen }) => ({ default: SuggestionsScreen })))

const DevSignInForm = import.meta.env.DEV
  ? lazy(() => import('@/session/DevSignInForm').then(({ DevSignInForm }) => ({ default: DevSignInForm })))
  : null

const tabs = [
  { to: '/hoy', label: copy.today.title, Icon: CalendarDays },
  { to: '/registrar', label: copy.log.title, Icon: NotebookPen },
  { to: '/plan', label: copy.plan.title, Icon: PanelsTopLeft },
  { to: '/mas', label: copy.more.title, Icon: Ellipsis },
]

function Frame({ navigation = false, children }: { navigation?: boolean; children: ReactNode }) {
  return (
    <div className="grid h-dvh grid-rows-[auto_minmax(0,1fr)_auto] pr-[env(safe-area-inset-right)] pl-[env(safe-area-inset-left)]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-10 focus:grid focus:min-h-[44px] focus:items-center focus:rounded-md focus:bg-card focus:px-3"
      >
        {copy.skipLink}
      </a>
      <header className="border-b bg-card pt-[env(safe-area-inset-top)]">
        <div className="mx-auto flex min-h-16 max-w-2xl items-center gap-3 px-4 sm:px-6">
          <img alt="" width="32" height="32" className="rounded-lg" src="/icons/bite-lens.svg" />
          <span className="text-lg font-bold tracking-tight">{copy.brand}</span>
        </div>
      </header>
      <main id="main-content" tabIndex={-1} className="overflow-y-auto scroll-py-4 focus-visible:outline-offset-[-2px]">
        <div className="mx-auto max-w-2xl px-4 py-7 sm:px-6 sm:py-10">{children}</div>
      </main>
      {navigation && (
        <nav aria-label={copy.navigation} className="border-t bg-card pb-[env(safe-area-inset-bottom)]">
          <ul className="mx-auto grid max-w-2xl grid-cols-4 gap-1 p-2">
            {tabs.map(({ to, label, Icon }) => (
              <li key={to} className="min-w-0">
                <NavLink
                  to={to}
                  className="flex min-h-[52px] min-w-[44px] flex-col items-center justify-center gap-0.5 rounded-lg px-1 text-center text-xs font-semibold text-muted-foreground [overflow-wrap:anywhere] hover:bg-accent aria-[current=page]:bg-accent aria-[current=page]:text-accent-foreground"
                >
                  <Icon aria-hidden="true" className="size-5 shrink-0" />
                  {label}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
      )}
    </div>
  )
}

function SessionGate() {
  const { state, retry } = useSession()

  if (state.status === 'checking') {
    return (
      <Frame>
        <p role="status" className="text-muted-foreground">{copy.session.checking}</p>
        <Skeleton className="mt-3 h-14" aria-hidden="true" />
      </Frame>
    )
  }
  if (state.status === 'unavailable') {
    return (
      <Frame>
        <Alert variant="destructive">
          <AlertDescription>{copy.session.failed}</AlertDescription>
        </Alert>
        <Button className="mt-4" onClick={retry}>{copy.retry}</Button>
      </Frame>
    )
  }

  return <Outlet />
}

function PrivateLayout() {
  const { state } = useSession()
  const { pathname, search, hash } = useLocation()
  if (state.status !== 'signed-in') {
    return <Navigate to="/ingresar" state={{ from: { pathname, search, hash } }} replace />
  }
  return (
    <Frame key={state.session.user.id} navigation={!state.expired}>
      {state.expired && (
        <Card className="mx-auto max-w-md">
          <CardHeader><PageTitle>{copy.session.signIn}</PageTitle></CardHeader>
          <CardContent className="grid gap-4">
            <p role="status">Tu sesión venció. Ingresá con la misma cuenta para seguir.</p>
            {DevSignInForm ? <Suspense fallback={<Skeleton className="h-28" aria-hidden="true" />}>
              <DevSignInForm />
            </Suspense> : <p>{copy.session.unavailable}</p>}
          </CardContent>
        </Card>
      )}
      <div hidden={state.expired}><Suspense fallback={<Loading />}><Outlet /></Suspense></div>
    </Frame>
  )
}

function SignInScreen() {
  const { state } = useSession()
  const { state: locationState } = useLocation()
  if (state.status === 'signed-in') {
    return <Navigate to={locationState?.from ?? '/hoy'} replace />
  }

  return (
    <Frame>
      <Card className="mx-auto max-w-md">
        <CardHeader className="gap-2">
          <PageTitle>{copy.session.signIn}</PageTitle>
          <p className="text-muted-foreground">{copy.session.intro}</p>
        </CardHeader>
        <CardContent className="grid gap-4">
          {DevSignInForm ? (
            <>
              <p className="text-sm text-muted-foreground">{copy.session.devIntro}</p>
              <Suspense fallback={<Skeleton className="h-28" aria-hidden="true" />}>
                <DevSignInForm />
              </Suspense>
            </>
          ) : <p>{copy.session.unavailable}</p>}
        </CardContent>
      </Card>
    </Frame>
  )
}

function SectionLink({ to, children }: { to: string; children: ReactNode }) {
  return (
    <Link
      to={to}
      className="flex min-h-[44px] items-center justify-between gap-3 rounded-md px-3 py-2 font-medium text-primary hover:bg-accent"
    >
      {children}
      <ChevronRight aria-hidden="true" className="size-4 shrink-0" />
    </Link>
  )
}

function MoreScreen() {
  return (
    <div className="grid gap-5">
      <PageTitle>{copy.more.title}</PageTitle>
      <Card>
        <CardContent>
          <ul>
            <li><SectionLink to="/mas/historial">{copy.history.title}</SectionLink></li>
            <li><SectionLink to="/mas/configuracion">{copy.settings.title}</SectionLink></li>
          </ul>
        </CardContent>
      </Card>
    </div>
  )
}

function SettingsScreen() {
  const { signOut } = useSession()
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState(false)

  async function handleSignOut() {
    setBusy(true)
    setFailed(false)
    try {
      await signOut()
    } catch {
      setFailed(true)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="grid gap-5">
      <PageTitle>{copy.settings.title}</PageTitle>
      <ProfileSettings />
      <Card>
        <CardContent className="grid justify-items-start gap-3">
          <Button variant="outline" disabled={busy} onClick={handleSignOut}>
            {busy ? copy.session.signingOut : copy.session.signOut}
          </Button>
          <span role="status" className="sr-only">{busy ? copy.session.signingOut : ''}</span>
          {failed && <Alert variant="destructive"><AlertDescription>{copy.session.signOutFailed}</AlertDescription></Alert>}
        </CardContent>
      </Card>
    </div>
  )
}

function NotFound() {
  return (
    <div className="grid justify-items-start gap-4">
      <PageTitle>{copy.notFound.title}</PageTitle>
      <Button asChild><Link to="/hoy">{copy.notFound.return}</Link></Button>
    </div>
  )
}

export default function App() {
  return (
    <SessionProvider>
      <Routes>
        <Route element={<SessionGate />}>
          <Route path="/ingresar" element={<SignInScreen />} />
          <Route element={<PrivateLayout />}>
            <Route index element={<Navigate to="/hoy" replace />} />
            <Route path="/hoy" element={<DayScreen />} />
            <Route path="/sugerencias" element={<SuggestionsScreen />} />
            <Route path="/registrar" element={<LoggingScreen />} />
            <Route path="/comidas/:mealId" element={<MealScreen />} />
            <Route path="/plan" element={<ActivePlanScreen />} />
            <Route path="/plan/nuevo" element={<PlanEditorScreen />} />
            <Route path="/plan/:planId/nueva-version" element={<PlanEditorScreen />} />
            <Route path="/plan/:planId/versiones/:versionId" element={<PlanVersionScreen />} />
            <Route path="/plan/calendario" element={<CalendarScreen />} />
            <Route path="/plan/equivalencias" element={<EquivalencesScreen />} />
            <Route path="/plan/equivalencias/nueva" element={<EquivalenceEditorScreen />} />
            <Route path="/plan/equivalencias/:id" element={<EquivalenceDetailScreen />} />
            <Route path="/plan/equivalencias/:id/nueva-version" element={<EquivalenceEditorScreen />} />
            <Route path="/plan/equivalencias/:id/versiones/:versionId" element={<EquivalenceDetailScreen />} />
            <Route path="/mas" element={<MoreScreen />} />
            <Route path="/mas/historial" element={<DayScreen history />} />
            <Route path="/mas/semana" element={<WeekScreen />} />
            <Route path="/mas/configuracion" element={<SettingsScreen />} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Route>
      </Routes>
    </SessionProvider>
  )
}
