import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { ThemeProvider } from './context/ThemeContext';
import { AppStoreProvider } from './store/AppStoreContext';
import { ErrorBoundary } from './shared/components/ErrorBoundary';
import { Layout } from './components/Layout';
import { Login } from './pages/Login';
import { Dashboard } from './pages/Dashboard';
import { PosBilling } from './pages/PosBilling';
import { Customers } from './pages/Customers';
import { Items } from './pages/Items';
import { Stock } from './pages/Stock';
import { CashBook } from './pages/CashBook';
import { Reports } from './pages/Reports';
import { Settings } from './pages/Settings';
import { Subscription } from './pages/Subscription';
import { Setup } from './pages/Setup';

export const App: React.FC = () => {
  return (
    <ErrorBoundary>
      <ThemeProvider>
        <AppStoreProvider>
          <BrowserRouter>
            <Routes>
              <Route path="/login" element={<Login initialMode="LOGIN" />} />
              <Route path="/signup" element={<Login initialMode="SIGNUP" />} />
              <Route path="/" element={<Layout />}>
                <Route index element={<Dashboard />} />
                <Route path="pos" element={<PosBilling />} />
                <Route path="customers" element={<Customers />} />
                <Route path="items" element={<Items />} />
                <Route path="stock" element={<Stock />} />
                <Route path="cashbook" element={<CashBook />} />
                <Route path="reports" element={<Reports />} />
                <Route path="settings" element={<Settings />} />
                <Route path="subscription" element={<Subscription />} />
                <Route path="setup" element={<Setup />} />
              </Route>
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </BrowserRouter>
        </AppStoreProvider>
      </ThemeProvider>
    </ErrorBoundary>
  );
};

export default App;
