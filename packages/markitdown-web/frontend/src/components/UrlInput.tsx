import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link2, Video, Globe } from 'lucide-react';
import { isSafeUrl, isWikipediaUrl, isYouTubeUrl } from '../utils/url';

interface UrlInputProps {
  url: string;
  onUrlChange: (url: string) => void;
}

// F-02 fix: 客户端 URL 安全校验（纵深防御，不替代后端 V-01 SSRF 防护）
// 仅允许 http/https 协议，阻断 file://、data://、ftp:// 等被提交到后端
export function UrlInput({ url, onUrlChange }: UrlInputProps) {
  const { t } = useTranslation();
  const [focused, setFocused] = useState(false);

  // Platform detection uses parsed hostnames (not substring matching) so
  // look-alike hosts such as "evilwikipedia.org" are not mislabelled.
  const detectPlatform = (urlString: string): 'youtube' | 'wikipedia' | null => {
    if (!isSafeUrl(urlString)) return null;
    if (isYouTubeUrl(urlString)) return 'youtube';
    if (isWikipediaUrl(urlString)) return 'wikipedia';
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
      {url && !isSafeUrl(url) && (
        <div className="px-4 pb-3 animate-fade-in">
          <span className="text-xs text-red-500 dark:text-red-400">
            {t('home.invalidUrl')}
          </span>
        </div>
      )}
    </div>
  );
}
