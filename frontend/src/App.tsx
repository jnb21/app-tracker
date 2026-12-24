import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation } from 'react-router'
import { auth } from './api/endpoints'
import { CheckInbox } from './auth/CheckInbox'
import { ForgotPassword, ResetPassword } from './auth/Passwords'
import { SignIn } from './auth/SignIn'
import { SignUp } from './auth/SignUp'
import { TokenPage } from './auth/TokenPage'
import { ToastProvider } from './components/Toast'
import { Loading } from './components/States'
import { DeletionPending } from './DeletionPending'
import { SessionProvider, useSession } from './lib/session'
import { AskPage } from './ask/AskPage'
import { Onboarding } from './Onboarding'
import { Settings } from './settings/Settings'
import { Home } from './workspace/Home'
import { SearchPage } from './workspace/SearchPage'
import { Shell } from './workspace/Shell'
import { Link } from 'react-router'

export function App() {
  return (
    <BrowserRouter>
      <SessionProvider>
        <ToastProvider>
          <Routes>
            <Route element={<SignedOutOnly />}>
              <Route path="/sign-in" element={<SignIn />} />
              <Route path="/sign-up" element={<SignUp />} />
              <Route path="/forgot-password" element={<ForgotPassword />} />
            </Route>
            <Route path="/check-inbox" element={<CheckInbox />} />
            <Route path="/reset-password" element={<ResetPassword />} />
            <Route path="/verify-email" element={<VerifyEmail />} />
            <Route path="/confirm-email-change" element={<ConfirmEmailChange />} />

            <Route element={<SignedInOnly />}>
              <Route path="/welcome" element={<Onboarding />} />
              <Route element={<Shell />}>
                <Route index element={<Home />} />
                <Route path="/searches/:searchId" element={<SearchPage />} />
                <Route path="/ask" element={<AskPage />} />
                <Route path="/settings" element={<Settings />} />
              </Route>
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </ToastProvider>
      </SessionProvider>
    </BrowserRouter>
  )
}

/** Pages for signed-in users. Until the welcome survey is answered, it's the only page; while
 * the account is being deleted, only "restore or sign out" is shown. */
function SignedInOnly() {
  const { me } = useSession()
  const location = useLocation()
  if (me === undefined) return <Loading />
  if (me === null) return <Navigate to="/sign-in" replace state={{ from: location.pathname }} />
  if (me.deletion_due_at) return <DeletionPending />
  if (!me.onboarded && location.pathname !== '/welcome') return <Navigate to="/welcome" replace />
  if (me.onboarded && location.pathname === '/welcome') return <Navigate to="/" replace />
  return <Outlet />
}

function SignedOutOnly() {
  const { me } = useSession()
  if (me === undefined) return <Loading />
  if (me) return <Navigate to="/" replace />
  return <Outlet />
}

function VerifyEmail() {
  const { setMe } = useSession()
  return (
    <TokenPage
      title="Confirming your email"
      run={async (token) => {
        setMe(await auth.verifyEmail(token))
        return <Navigate to="/" replace />
      }}
    />
  )
}

function ConfirmEmailChange() {
  return (
    <TokenPage
      title="Changing your email"
      run={async (token) => {
        const { message } = await auth.confirmEmailChange(token)
        return (
          <>
            <p className="alert alert-info" role="status">
              {message}
            </p>
            <Link className="btn btn-primary" to="/">
              Open App Tracker
            </Link>
          </>
        )
      }}
    />
  )
}
