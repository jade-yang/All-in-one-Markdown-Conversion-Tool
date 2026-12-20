import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { ArrowRight, Loader2, LockKeyhole, Mail, UserPlus } from 'lucide-react';
import { useAuth } from '../auth/useAuth';
import { BrandLogo } from '../components/BrandLogo';
import { LanguageToggle } from '../components/LanguageToggle';
import { ThemeToggle } from '../components/ThemeToggle';

function messageFromError(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
}

export function AuthPage() {
  const { t } = useTranslation();
  const { login, register } = useAuth();
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [tenantName, setTenantName] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const isRegister = mode === 'register';

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (isRegister && password.length < 12) {
      setError(t('auth.passwordHint'));
      return;
    }
    setSubmitting(true);
    try {
      if (isRegister) {
        await register(email.trim(), password, displayName.trim(), tenantName.trim());
        setMode('login');
        setNotice(t('auth.registrationSubmitted'));
      } else {
        await login(email.trim(), password);
      }
    } catch (cause) {
      setError(messageFromError(cause, t('common.error')));
    } finally {
      setSubmitting(false);
    }
  };

  const switchMode = () => {
    setMode(isRegister ? 'login' : 'register');
    setError(null);
    setNotice(null);
  };

  return (
    <div className="min-h-screen px-4 py-6 sm:px-6 lg:px-8">
      <div className="mx-auto flex min-h-[calc(100vh-3rem)] max-w-6xl items-center">
        <div className="grid w-full overflow-hidden rounded-3xl border border-white/60 bg-surface/80 shadow-2xl shadow-slate-900/10 backdrop-blur-xl dark:border-white/10 dark:bg-surface/80 lg:grid-cols-[1.05fr_0.95fr]">
          <section className="relative hidden overflow-hidden bg-slate-950 p-12 text-white lg:flex lg:flex-col lg:justify-between">
            <div className="absolute -left-24 -top-24 h-80 w-80 rounded-full bg-primary/30 blur-3xl" />
            <div className="absolute -bottom-32 -right-20 h-96 w-96 rounded-full bg-accent/20 blur-3xl" />
            <div className="relative flex items-center gap-3 text-lg font-bold">
              <BrandLogo size={40} className="rounded-xl" />
              MarkItDown
            </div>
            <div className="relative max-w-md">
              <p className="mb-4 text-xs font-semibold uppercase tracking-[0.25em] text-primary-light">
                Secure document workspace
              </p>
              <h1 className="text-4xl font-black leading-tight tracking-tight">
                {t('auth.title')}
              </h1>
              <p className="mt-4 text-base leading-7 text-slate-300">
                {t('auth.subtitle')}
              </p>
            </div>
            <p className="relative text-xs text-slate-400">{t('common.poweredBy')}</p>
          </section>

          <section className="p-7 sm:p-10 lg:p-12">
            <div className="mb-8 flex items-center justify-between lg:hidden">
              <div className="flex items-center gap-2 font-bold text-gray-900 dark:text-gray-100">
                <BrandLogo size={36} className="rounded-xl" />
                MarkItDown
              </div>
              <div className="flex items-center gap-1">
                <LanguageToggle />
                <ThemeToggle />
              </div>
            </div>

            <div className="mb-8 hidden justify-end gap-1 lg:flex">
              <LanguageToggle />
              <ThemeToggle />
            </div>

            <div className="mx-auto max-w-sm">
              <div className="mb-6">
                <h2 className="text-2xl font-bold tracking-tight text-gray-900 dark:text-gray-100">
                  {isRegister ? t('auth.registerTitle') : t('auth.loginTitle')}
                </h2>
                <p className="mt-2 text-sm text-gray-500 dark:text-gray-400">
                  {t('auth.subtitle')}
                </p>
              </div>

              <form onSubmit={submit} className="space-y-4">
                {isRegister && (
                  <label className="block">
                    <span className="mb-1.5 block text-sm font-medium text-gray-700 dark:text-gray-300">
                      {t('auth.displayName')}
                    </span>
                    <input
                      value={displayName}
                      onChange={(event) => setDisplayName(event.target.value)}
                      required
                      maxLength={80}
                      autoComplete="name"
                      className="w-full rounded-xl border border-gray-200 bg-white px-3.5 py-2.5 text-sm text-gray-900 outline-none transition focus:border-primary focus:ring-2 focus:ring-primary/20 dark:border-gray-700 dark:bg-gray-900 dark:text-gray-100"
                    />
                  </label>
                )}

                <label className="block">
                  <span className="mb-1.5 block text-sm font-medium text-gray-700 dark:text-gray-300">
                    {t('auth.email')}
                  </span>
                  <div className="relative">
                    <Mail className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" size={16} />
                    <input
                      type="email"
                      value={email}
                      onChange={(event) => setEmail(event.target.value)}
                      required
                      maxLength={254}
                      autoComplete="email"
                      className="w-full rounded-xl border border-gray-200 bg-white py-2.5 pl-10 pr-3 text-sm text-gray-900 outline-none transition focus:border-primary focus:ring-2 focus:ring-primary/20 dark:border-gray-700 dark:bg-gray-900 dark:text-gray-100"
                    />
                  </div>
                </label>

                <label className="block">
                  <span className="mb-1.5 block text-sm font-medium text-gray-700 dark:text-gray-300">
                    {t('auth.password')}
                  </span>
                  <div className="relative">
                    <LockKeyhole className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" size={16} />
                    <input
                      type="password"
                      value={password}
                      onChange={(event) => setPassword(event.target.value)}
                      required
                      minLength={isRegister ? 12 : 1}
                      maxLength={128}
                      autoComplete={isRegister ? 'new-password' : 'current-password'}
                      className="w-full rounded-xl border border-gray-200 bg-white py-2.5 pl-10 pr-3 text-sm text-gray-900 outline-none transition focus:border-primary focus:ring-2 focus:ring-primary/20 dark:border-gray-700 dark:bg-gray-900 dark:text-gray-100"
                    />
                  </div>
                  {isRegister && (
                    <span className="mt-1.5 block text-xs text-gray-400">{t('auth.passwordHint')}</span>
                  )}
                </label>

                {isRegister && (
                  <label className="block">
                    <span className="mb-1.5 block text-sm font-medium text-gray-700 dark:text-gray-300">
                      {t('auth.tenantName')}{' '}
                      <span className="font-normal text-gray-400">({t('auth.tenantOptional')})</span>
                    </span>
                    <input
                      value={tenantName}
                      onChange={(event) => setTenantName(event.target.value)}
                      maxLength={80}
                      autoComplete="organization"
                      className="w-full rounded-xl border border-gray-200 bg-white px-3.5 py-2.5 text-sm text-gray-900 outline-none transition focus:border-primary focus:ring-2 focus:ring-primary/20 dark:border-gray-700 dark:bg-gray-900 dark:text-gray-100"
                    />
                  </label>
                )}

                {notice && (
                  <div role="status" className="rounded-xl border border-primary/20 bg-primary/10 px-3 py-2 text-sm text-primary">
                    {notice}
                  </div>
                )}

                {error && (
                  <div role="alert" className="rounded-xl border border-danger/20 bg-danger/10 px-3 py-2 text-sm text-danger">
                    {error}
                  </div>
                )}

                <button
                  type="submit"
                  disabled={submitting}
                  className="flex w-full items-center justify-center gap-2 rounded-xl gradient-primary px-4 py-2.5 text-sm font-semibold text-white transition hover:-translate-y-0.5 hover:shadow-lg hover:shadow-primary/25 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {submitting ? (
                    <Loader2 size={16} className="animate-spin" />
                  ) : isRegister ? (
                    <UserPlus size={16} />
                  ) : (
                    <ArrowRight size={16} />
                  )}
                  {submitting ? t('common.loading') : isRegister ? t('auth.submitRegister') : t('auth.submitLogin')}
                </button>
              </form>

              <button
                type="button"
                onClick={switchMode}
                className="mt-6 w-full text-center text-sm font-medium text-primary hover:text-primary-hover"
              >
                {isRegister ? t('auth.switchToLogin') : t('auth.switchToRegister')}
              </button>
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
