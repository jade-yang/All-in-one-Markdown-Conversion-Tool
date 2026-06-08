import { useTranslation } from 'react-i18next';
import { Globe } from 'lucide-react';

export function LanguageToggle() {
  const { i18n } = useTranslation();

  const toggle = () => {
    const next = i18n.language === 'zh' || i18n.language === 'zh-CN' ? 'en' : 'zh';
    i18n.changeLanguage(next);
  };

  const isZh = i18n.language === 'zh' || i18n.language === 'zh-CN';

  return (
    <button
      onClick={toggle}
      className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl text-xs font-medium text-gray-500 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-800 hover:text-gray-700 dark:hover:text-gray-200 transition-all duration-200"
      title={isZh ? 'Switch to English' : '切换到中文'}
    >
      <Globe size={14} />
      <span className="tabular-nums">{isZh ? 'EN' : '中'}</span>
    </button>
  );
}
