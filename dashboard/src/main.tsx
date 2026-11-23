import { StrictMode, lazy, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
const App = lazy(() => import('./App.tsx'));
const UpiCheckout = lazy(() => import('./pages/UpiCheckout.tsx'));
const isCheckout = window.location.pathname.startsWith('/pay/');
// Ops Board (Telegram Mini App + web): its own lazy shell, without the admin providers and bundle.
const OpsApp = lazy(() => import('./ops/OpsApp.tsx'));
const isOps = /^\/ops(\/|$)/.test(window.location.pathname);

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Suspense fallback={isOps ? null : <div className="p-8 text-center">Loading…</div>}>
      {isCheckout ? <UpiCheckout /> : isOps ? <OpsApp /> : <App />}
    </Suspense>
  </StrictMode>,
)
