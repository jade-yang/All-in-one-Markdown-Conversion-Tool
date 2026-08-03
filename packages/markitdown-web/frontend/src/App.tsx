import { useState, useEffect, useCallback } from 'react';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { HelmetProvider } from 'react-helmet-async';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Toaster } from 'react-hot-toast';
import { Layout } from './components/Layout';
import { HomePage } from './pages/HomePage';
import { DashboardPage } from './pages/DashboardPage';
import { ResultPage } from './pages/ResultPage';
import { HistoryPage } from './pages/HistoryPage';
import { HelpDrawer } from './components/HelpDrawer';
import { ThemeProvider } from './components/ThemeProvider';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      // F-05 fix: 从 retry:2 降到 retry:1，降低失败查询对后端的负载放大
      // （api/client.ts 的 fetch 抛 Error 无 status 码，无法精确区分 4xx/5xx，故统一降次数）
      retry: 1,
    },
  },
});

export default function App() {
  const [helpOpen, setHelpOpen] = useState(false);

  // Global keyboard shortcuts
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
  }, []);

  useEffect(() => {
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [handleKeyDown]);

  return (
    <HelmetProvider>
      <ThemeProvider>
        <QueryClientProvider client={queryClient}>
        <BrowserRouter>
        <a href="#main-content" className="skip-link">Skip to content</a>
        <Layout onHelpOpen={() => setHelpOpen(true)}>
          <main id="main-content">
            <Routes>
              <Route path="/" element={<HomePage />} />
              <Route path="/dashboard" element={<DashboardPage />} />
              <Route path="/result/:taskId" element={<ResultPage />} />
              <Route path="/history" element={<HistoryPage />} />
              {/* F-04 fix: catch-all 404，未知路径显示 404 而非空白 */}
              <Route path="*" element={
                <div className="max-w-md mx-auto px-4 py-24 text-center">
                  <h1 className="text-6xl font-extrabold text-gray-300 dark:text-gray-700 mb-4">404</h1>
                  <p className="text-gray-500 dark:text-gray-400 mb-6">页面不存在</p>
                  <a href="/" className="inline-block px-6 py-2.5 rounded-xl text-sm font-semibold btn-primary gradient-primary">返回首页</a>
                </div>
              } />
            </Routes>
          </main>
        </Layout>
        <HelpDrawer open={helpOpen} onClose={() => setHelpOpen(false)} />
      </BrowserRouter>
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
