import { useTranslation } from 'react-i18next';
import { Globe } from 'lucide-react';

export function LanguageToggle() {
  const { t, i18n } = useTranslation();

  const isZh = i18n.language === 'zh' || i18n.language === 'zh-CN' || i18n.language.startsWith('zh-');
  const next = isZh ? 'en' : 'zh';
  const label = isZh ? t('nav.switchToEnglish') : t('nav.switchToChinese');

  const toggle = () => {
    void i18n.changeLanguage(next);
  };

  return (
    <button
      type="button"
      onClick={toggle}
      className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl text-xs font-medium text-gray-500 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-800 hover:text-gray-700 dark:hover:text-gray-200 transition-all duration-200"
      title={label}
      aria-label={label}
    >
      <Globe size={14} />
      <span>{label}</span>
    </button>
  );
}
