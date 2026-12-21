import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { ArrowLeft, Server, Lock, Clock, ShieldCheck } from 'lucide-react';
import { SEOHead } from '../components/SEOHead';

export function PrivacyPage() {
  const { t } = useTranslation();

  const sections = [
    { icon: Server, title: t('privacy.processingTitle'), body: t('privacy.processingBody') },
    { icon: Lock, title: t('privacy.loginTitle'), body: t('privacy.loginBody') },
    { icon: Clock, title: t('privacy.retentionTitle'), body: t('privacy.retentionBody') },
    { icon: ShieldCheck, title: t('privacy.securityTitle'), body: t('privacy.securityBody') },
  ];

  return (
    <div className="max-w-3xl mx-auto px-4 py-10">
      <SEOHead title={t('privacy.title')} description={t('privacy.subtitle')} path="/privacy" />
      <Link
        to="/"
        className="inline-flex items-center gap-1.5 text-xs font-medium text-gray-500 dark:text-gray-400 hover:text-primary transition-colors mb-6"
      >
        <ArrowLeft size={14} />
        {t('privacy.back')}
      </Link>

      <h1 className="text-2xl font-bold text-gray-900 dark:text-gray-100">{t('privacy.title')}</h1>
      <p className="mt-2 text-sm text-gray-500 dark:text-gray-400">{t('privacy.subtitle')}</p>

      <div className="mt-8 space-y-4">
        {sections.map(({ icon: Icon, title, body }) => (
          <section
            key={title}
            className="glass rounded-2xl p-5 border border-gray-100 dark:border-gray-800"
          >
            <h2 className="flex items-center gap-2 text-sm font-semibold text-gray-900 dark:text-gray-100">
              <Icon size={16} className="text-primary" />
              {title}
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-gray-600 dark:text-gray-400">{body}</p>
          </section>
        ))}
      </div>
    </div>
  );
}
