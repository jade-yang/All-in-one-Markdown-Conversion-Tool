import { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { FileText, Clock, LayoutDashboard, Menu } from 'lucide-react';
import { LanguageToggle } from './LanguageToggle';
import { ThemeToggle } from './ThemeToggle';
import { HelpButton } from './HelpButton';
import { UserMenu } from './UserMenu';
import { BrandLogo } from './BrandLogo';

export function Layout({ children, onHelpOpen }: { children: React.ReactNode; onHelpOpen: () => void }) {
  const { t } = useTranslation();
  const location = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);

  const navItems = [
    { to: '/', label: t('nav.convert'), icon: FileText },
    { to: '/dashboard', label: t('nav.dashboard'), icon: LayoutDashboard },
    { to: '/history', label: t('nav.history'), icon: Clock },
  ];

  return (
    <div className="min-h-screen flex flex-col">
      <header className="glass-strong sticky top-0 z-50">
        <div className="max-w-6xl mx-auto px-4 h-14 flex items-center justify-between">
          <Link to="/" className="flex items-center gap-2.5 font-bold text-lg text-gray-900 dark:text-gray-100 group">
            <BrandLogo
              size={32}
              className="rounded-lg transition-transform duration-200 group-hover:scale-110"
            />
            <span className="bg-gradient-to-r from-primary to-accent bg-clip-text text-transparent">
              MarkItDown
            </span>
          </Link>

          <div className="flex items-center gap-3">
            <nav className="hidden sm:flex items-center gap-1">
              {navItems.map(({ to, label, icon: Icon }) => {
                const active = location.pathname === to;
                return (
                  <Link
                    key={to}
                    to={to}
                    className={`flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-sm font-medium transition-all duration-200 ${
                      active
                        ? 'bg-primary/10 text-primary shadow-sm'
                        : 'text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 hover:bg-gray-100/50 dark:hover:bg-gray-800/50'
                    }`}
                  >
                    <Icon size={16} />
                    {label}
                  </Link>
                );
              })}
            </nav>

            <UserMenu />
            <LanguageToggle />
            <ThemeToggle />
            <HelpButton onOpen={onHelpOpen} />

            <button
              className="sm:hidden p-2 rounded-xl hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
              onClick={() => setMobileOpen(!mobileOpen)}
            >
              <Menu size={20} className="text-gray-600 dark:text-gray-400" />
            </button>
          </div>
        </div>

        {mobileOpen && (
          <div className="sm:hidden border-t border-gray-100 dark:border-gray-800 px-4 py-2 space-y-1 animate-float-up">
            {navItems.map(({ to, label }) => (
              <Link
                key={to}
                to={to}
                onClick={() => setMobileOpen(false)}
                className={`block px-3 py-2 rounded-xl text-sm font-medium transition-colors ${
                  location.pathname === to
                    ? 'bg-primary/10 text-primary'
                    : 'text-gray-500 dark:text-gray-400 hover:bg-gray-50 dark:hover:bg-gray-800/50'
                }`}
              >
                {label}
              </Link>
            ))}
          </div>
        )}
      </header>

      <main id="main-content" className="flex-1">
        {children}
      </main>

      <footer className="glass border-t border-gray-100 dark:border-gray-800/50 py-4 text-center text-xs text-gray-400 dark:text-gray-600">
        <span>{t('common.poweredBy')}</span>
        <span className="mx-2" aria-hidden="true">·</span>
        <Link to="/privacy" className="hover:text-primary transition-colors underline-offset-2 hover:underline">
          {t('nav.privacy')}
        </Link>
      </footer>
    </div>
  );
}
