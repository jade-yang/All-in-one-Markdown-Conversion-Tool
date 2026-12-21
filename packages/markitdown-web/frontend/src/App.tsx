import { useState, useEffect, useCallback } from 'react';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { HelmetProvider } from 'react-helmet-async';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Toaster } from 'react-hot-toast';
import { Loader2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Layout } from './components/Layout';
import { HomePage } from './pages/HomePage';
import { DashboardPage } from './pages/DashboardPage';
import { ResultPage } from './pages/ResultPage';
import { HistoryPage } from './pages/HistoryPage';
import { AuthPage } from './pages/AuthPage';
import { PrivacyPage } from './pages/PrivacyPage';
import { HelpDrawer } from './components/HelpDrawer';
import { ThemeProvider } from './components/ThemeProvider';
import { AuthProvider } from './auth/AuthProvider';
import { useAuth } from './auth/useAuth';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: 1,
    },
  },
});

function AppContent() {
  const { t, i18n } = useTranslation();
  const { status, refresh } = useAuth();
  const [helpOpen, setHelpOpen] = useState(false);
  const closeHelp = useCallback(() => setHelpOpen(false), []);

  const handleKeyDown = useCallback((e: KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'o') {
      e.preventDefault();
      const input = document.querySelector('input[type="file"]') as HTMLInputElement;
      input?.click();
    }
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      const btn = document.querySelector('[data-convert-btn]') as HTMLButtonElement;
      if (btn && !btn.disabled) btn.click();
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'l') {
      e.preventDefault();
      const next = i18n.language?.startsWith('zh') ? 'en' : 'zh';
      void i18n.changeLanguage(next);
    }
  }, [i18n]);

  useEffect(() => {
    if (status !== 'authenticated') return;
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [status, handleKeyDown]);

  if (status === 'loading') {
    return (
      <div className="flex min-h-screen items-center justify-center text-primary">
        <Loader2 className="animate-spin" size={28} />
        <span className="sr-only">{t('common.loading')}</span>
      </div>
    );
  }

  if (status === 'error') {
    return (
      <div className="flex min-h-screen items-center justify-center px-4">
        <div className="max-w-sm rounded-2xl border border-gray-100 bg-surface p-8 text-center shadow-xl dark:border-gray-800">
          <h1 className="text-lg font-bold text-gray-900 dark:text-gray-100">{t('common.error')}</h1>
          <p className="mt-2 text-sm text-gray-500 dark:text-gray-400">{t('auth.sessionExpired')}</p>
          <button
            type="button"
            onClick={() => void refresh()}
            className="mt-5 rounded-xl gradient-primary px-5 py-2 text-sm font-semibold text-white"
          >
            {t('auth.retry')}
          </button>
        </div>
      </div>
    );
  }

  if (status === 'anonymous') return <AuthPage />;

  return (
    <>
      <a href="#main-content" className="skip-link">{t('common.skipToContent')}</a>
      <Layout onHelpOpen={() => setHelpOpen(true)}>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/result/:taskId" element={<ResultPage />} />
          <Route path="/history" element={<HistoryPage />} />
          <Route path="/privacy" element={<PrivacyPage />} />
          <Route path="*" element={
            <div className="max-w-md mx-auto px-4 py-24 text-center">
              <h1 className="text-6xl font-extrabold text-gray-300 dark:text-gray-700 mb-4">404</h1>
              <p className="text-gray-500 dark:text-gray-400 mb-6">{t('common.pageNotFound')}</p>
              <a href="/" className="inline-block px-6 py-2.5 rounded-xl text-sm font-semibold btn-primary gradient-primary">{t('common.backHome')}</a>
            </div>
          } />
        </Routes>
      </Layout>
      <HelpDrawer open={helpOpen} onClose={closeHelp} />
    </>
  );
}

export default function App() {
  return (
    <HelmetProvider>
      <ThemeProvider>
        <QueryClientProvider client={queryClient}>
          <AuthProvider>
            <BrowserRouter>
              <AppContent />
            </BrowserRouter>
          </AuthProvider>
          <Toaster
            position="top-right"
            toastOptions={{
              duration: 4000,
              style: {
                borderRadius: '10px',
                background: '#1E293B',
                color: '#F1F5F9',
                fontSize: '14px',
              },
            }}
          />
        </QueryClientProvider>
      </ThemeProvider>
    </HelmetProvider>
  );
}
