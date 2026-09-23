import React from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider } from '../../src/contexts/AuthContext';
import Panel from '../../src/components/payments/UpiPaymentPanel';
import '../../src/index.css';
createRoot(document.getElementById('root')!).render(<QueryClientProvider client={new QueryClient()}><AuthProvider><Panel orderId="order" orderNumber="CC-TEST" /></AuthProvider></QueryClientProvider>);
