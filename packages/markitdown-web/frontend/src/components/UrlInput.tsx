import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link2, Video, Globe } from 'lucide-react';

interface UrlInputProps {
  url: string;
  onUrlChange: (url: string) => void;
}

export function UrlInput({ url, onUrlChange }: UrlInputProps) {
  const { t } = useTranslation();
  const [focused, setFocused] = useState(false);

  const detectPlatform = (urlString: string) => {
    if (urlString.includes('youtube.com') || urlString.includes('youtu.be')) return 'youtube';
    if (urlString.includes('wikipedia.org')) return 'wikipedia';
    return null;
  };

  const platform = detectPlatform(url);

  return (
    <div
      className={`border-2 rounded-xl transition-all duration-300 ${
        focused
          ? 'border-primary bg-primary/[0.03] shadow-sm shadow-primary/10'
          : 'border-gray-200 dark:border-gray-700 bg-transparent'
      }`}
    >
      <div className="flex items-center gap-3 px-4 py-3.5">
        <div className={`p-1.5 rounded-lg transition-colors ${
          platform === 'youtube'
            ? 'bg-red-50 dark:bg-red-900/30'
            : platform === 'wikipedia'
            ? 'bg-gray-100 dark:bg-gray-800'
            : 'bg-primary/10'
        }`}>
          {platform === 'youtube' ? (
            <Video size={18} className="text-red-500" />
          ) : platform === 'wikipedia' ? (
            <Globe size={18} className="text-gray-500" />
          ) : (
            <Link2 size={18} className="text-primary" />
          )}
        </div>
        <input
          type="url"
          placeholder={t('home.urlPlaceholder')}
          value={url}
          onChange={(e) => onUrlChange(e.target.value)}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          className="flex-1 bg-transparent text-sm outline-none text-gray-900 dark:text-gray-100 placeholder:text-gray-400"
        />
      </div>
      {platform && (
        <div className="px-4 pb-3 animate-fade-in">
          <span className="inline-flex items-center gap-1 text-xs text-gray-500 dark:text-gray-400">
            {platform === 'youtube' && t('home.youtubeDetected')}
            {platform === 'wikipedia' && t('home.wikipediaDetected')}
          </span>
        </div>
      )}
    </div>
  );
}
