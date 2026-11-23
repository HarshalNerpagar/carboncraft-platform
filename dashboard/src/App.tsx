import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider } from './contexts/AuthContext';
import { WebSocketProvider } from './contexts/WebSocketContext';
import ProtectedRoute from './components/ProtectedRoute';
import Layout from './components/layout/Layout';
import Login from './pages/Login';
import Dashboard from './pages/Dashboard';
import Inbox from './pages/Inbox';
import Customers from './pages/Customers';
import Orders from './pages/Orders';
import Logistics from './pages/Logistics';
import Pickups from './pages/Pickups';
import Products from './pages/Products';
import Payments from './pages/Payments';
import Analytics from './pages/Analytics';
import WebsiteAnalytics from './pages/WebsiteAnalytics';
import Settings from './pages/Settings';
import Agents from './pages/Agents';
import MyPerformance from './pages/MyPerformance';
import Performance from './pages/Performance';
import AgentPerformance from './pages/AgentPerformance';
import Tools from './pages/Tools';
import CommentModeration from './pages/CommentModeration';
import LeadDesk from './pages/LeadDesk';
import AgentPilot from './pages/AgentPilot';
import { lazy, Suspense } from 'react';

// Ops Board: lazy chunk, outside the admin guard (it has its own auth). Full page loads of /ops go through
// main.tsx straight to the ops shell; this route covers in-app navigation from the dashboard.
const OpsEmbedded = lazy(() => import('./ops/OpsApp').then((m) => ({ default: m.OpsEmbedded })));

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Live data arrives via WebSocket + interval polls, so refetching every list
      // on tab/window focus just amplifies request volume (agents flip windows
      // constantly). Disable it to cut redundant load.
      refetchOnWindowFocus: false,
      retry: 1,
    },
  },
});

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <WebSocketProvider>
          <BrowserRouter>
            <Routes>
            {/* Public route */}
            <Route path="/login" element={<Login />} />
            <Route path="/ops/*" element={<Suspense fallback={null}><OpsEmbedded /></Suspense>} />

            {/* Routes accessible by all authenticated users */}
            <Route element={<ProtectedRoute />}>
              <Route element={<Layout />}>
                <Route path="/inbox" element={<Inbox />} />
                <Route path="/inbox/:brandSlug" element={<Inbox />} />
                <Route path="/lead-desk" element={<LeadDesk />} />
                <Route path="/my-performance" element={<MyPerformance />} />
                <Route path="/tools" element={<Tools />} />
              </Route>
            </Route>

            {/* Admin-only routes */}
            <Route element={<ProtectedRoute requireAdmin />}>
              <Route element={<Layout />}>
                <Route path="/" element={<Dashboard />} />
                <Route path="/customers" element={<Customers />} />
                <Route path="/orders" element={<Orders />} />
                <Route path="/logistics" element={<Logistics />} />
                <Route path="/pickups" element={<Pickups />} />
                <Route path="/products" element={<Products />} />
                <Route path="/payments" element={<Payments />} />
                <Route path="/analytics" element={<Analytics />} />
                <Route path="/website-analytics" element={<WebsiteAnalytics />} />
                <Route path="/comments" element={<CommentModeration />} />
                <Route path="/settings" element={<Settings />} />
                <Route path="/agents" element={<Agents />} />
                <Route path="/agent-pilot" element={<AgentPilot />} />
                <Route path="/performance" element={<Performance />} />
                <Route path="/performance/:agentId" element={<AgentPerformance />} />
              </Route>
            </Route>
            </Routes>
          </BrowserRouter>
        </WebSocketProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
}

export default App;
