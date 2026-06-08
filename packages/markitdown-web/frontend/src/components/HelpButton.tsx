import { useState, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { CircleHelp } from 'lucide-react';

interface HelpButtonProps {
  onOpen: () => void;
}

export function HelpButton({ onOpen }: HelpButtonProps) {
  const { t } = useTranslation();
  const [showBadge, setShowBadge] = useState(false);

  useEffect(() => {
    const seen = localStorage.getItem('help_seen');
    if (!seen) {
      setShowBadge(true);
    }
  }, []);

  const handleClick = () => {
    if (showBadge) {
      localStorage.setItem('help_seen', 'true');
      setShowBadge(false);
    }
    onOpen();
  };

  return (
    <div className="relative">
      <button
        onClick={handleClick}
        className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white/80 dark:bg-white/10 backdrop-blur border border-gray-200 dark:border-gray-700 hover:bg-white dark:hover:bg-white/[0.15] hover:shadow-md transition-all duration-200 text-sm font-medium text-gray-600 dark:text-gray-300"
        aria-label={t('help.title')}
      >
        <CircleHelp size={16} />
        <span className="hidden sm:inline">{t('help.title')}</span>
      </button>
      {showBadge && (
        <span className="absolute -top-1 -right-1 w-3 h-3 bg-danger rounded-full border-2 border-white dark:border-gray-900 animate-pulse" />
      )}
    </div>
  );
}
