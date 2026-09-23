import { StrictMode, lazy, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
const App = lazy(() => import('./App.tsx'));
const UpiCheckout = lazy(() => import('./pages/UpiCheckout.tsx'));
const isCheckout = window.location.pathname.startsWith('/pay/');

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Suspense fallback={<div className="p-8 text-center">Loading…</div>}>
      {isCheckout ? <UpiCheckout /> : <App />}
    </Suspense>
  </StrictMode>,
)
