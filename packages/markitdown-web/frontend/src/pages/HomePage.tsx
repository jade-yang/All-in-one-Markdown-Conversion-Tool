import { useState, useCallback } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { FileUp, Link2, Zap, ArrowRight, Sparkles } from 'lucide-react';
import toast from 'react-hot-toast';
import { FileDropZone } from '../components/FileDropZone';
import { UrlInput } from '../components/UrlInput';
import { isSafeUrl } from '../utils/url';
import { SEOHead } from '../components/SEOHead';
import { StructuredData } from '../components/StructuredData';
import { uploadFile, convertUrl } from '../api/client';

export function HomePage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [tab, setTab] = useState<'file' | 'url'>('file');
  const [files, setFiles] = useState<File[]>([]);
  const [url, setUrl] = useState('');
  const [loading, setLoading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState({ current: 0, total: 0 });

  const handleConvert = useCallback(async () => {
    if (loading) return;
    setLoading(true);

    try {
      if (tab === 'file' && files.length > 0) {
        // Upload all files sequentially; a failure in one file must not hide
        // the result of files that succeeded, and each failure names its file.
        setUploadProgress({ current: 0, total: files.length });
        const results: string[] = [];
        const failures: string[] = [];

        for (let i = 0; i < files.length; i++) {
          try {
            const result = await uploadFile(files[i]);
            results.push(result.task_id);
          } catch (err: unknown) {
            const message = err instanceof Error && err.message ? err.message : t('toast.conversionFailed');
            failures.push(`${files[i].name}: ${message}`);
          }
          setUploadProgress({ current: i + 1, total: files.length });
        }

        if (results.length > 0) {
          toast.success(t('toast.uploadAllSuccess', { count: results.length }));
          if (failures.length > 0) {
            toast.error(t('toast.partialUploadFailed', { details: failures.join('; ') }), { duration: 6000 });
          }
          navigate(`/result/${results[0]}`);
        } else {
          toast.error(failures.join('; ') || t('toast.conversionFailed'), { duration: 6000 });
        }
      } else if (tab === 'url' && url.trim()) {
        const result = await convertUrl(url.trim());
        toast.success(t('toast.urlSuccess'));
        navigate(`/result/${result.task_id}`);
      }
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : t('toast.conversionFailed');
      toast.error(message || t('toast.conversionFailed'), { duration: 6000 });
    } finally {
      setLoading(false);
      setUploadProgress({ current: 0, total: 0 });
    }
  }, [tab, files, url, loading, navigate, t]);

  // F-02 fix: url tab 额外校验 isSafeUrl，非法协议（file:// 等）禁用提交按钮
  const canConvert =
    (tab === 'file' && files.length > 0) ||
    (tab === 'url' && url.trim() && isSafeUrl(url.trim()));

  return (
    <div>
      <SEOHead
        title={t('seo.homeTitle')}
        description={t('seo.homeDesc')}
        path="/"
      />
      <StructuredData />
      <div className="relative overflow-hidden">
        <div className="absolute inset-0 gradient-aurora opacity-5" />
        <div className="absolute top-20 left-1/4 w-64 h-64 bg-primary/10 rounded-full blur-3xl animate-pulse" />
        <div className="absolute bottom-10 right-1/4 w-48 h-48 bg-accent/10 rounded-full blur-3xl animate-pulse" style={{ animationDelay: '1s' }} />

        <div className="relative max-w-3xl mx-auto px-4 pt-16 pb-12 text-center">
          <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-primary/10 text-primary text-xs font-medium mb-6 animate-fade-in">
            <Sparkles size={12} />
            {t('home.badge')}
          </div>

          <h1 className="text-4xl sm:text-5xl font-extrabold tracking-tight mb-4 animate-float-up">
            <span className="bg-gradient-to-r from-primary via-accent to-primary bg-clip-text text-transparent bg-[length:200%_auto] animate-[gradientShift_3s_ease_infinite]">
              {t('home.title1')}
            </span>
            <br />
            <span className="text-gray-900 dark:text-gray-100">{t('home.title2')}</span>
          </h1>

          <p className="text-base text-gray-500 dark:text-gray-400 max-w-lg mx-auto mb-2 animate-float-up" style={{ animationDelay: '0.1s' }}>
            {t('home.subtitle')}
          </p>
          <p className="text-sm text-gray-400 dark:text-gray-500 mb-8 animate-float-up" style={{ animationDelay: '0.15s' }}>
            {t('home.description')}
          </p>

          <div className="flex items-center justify-center gap-3 animate-float-up" style={{ animationDelay: '0.2s' }}>
            <Link
              to="/dashboard"
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-sm font-medium text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200 transition-colors icon-hover"
            >
              <Zap size={15} />
              {t('home.viewDashboard')}
              <ArrowRight size={14} />
            </Link>
          </div>
        </div>
      </div>

      <div className="max-w-2xl mx-auto px-4 pb-16 animate-float-up" style={{ animationDelay: '0.25s' }}>
        <div className="glass-strong rounded-2xl overflow-hidden card-hover">
          <div className="flex border-b border-gray-100 dark:border-gray-800">
            <button
              onClick={() => setTab('file')}
              className={`flex items-center gap-2 px-6 py-3.5 text-sm font-medium transition-all duration-200 relative ${
                tab === 'file'
                  ? 'text-primary'
                  : 'text-gray-400 dark:text-gray-500 hover:text-gray-600 dark:hover:text-gray-300'
              }`}
            >
              <FileUp size={16} />
              {t('home.uploadFile')}
              {tab === 'file' && (
                <span className="absolute bottom-0 left-4 right-4 h-0.5 bg-gradient-to-r from-primary to-accent rounded-full" />
              )}
            </button>
            <button
              onClick={() => setTab('url')}
              className={`flex items-center gap-2 px-6 py-3.5 text-sm font-medium transition-all duration-200 relative ${
                tab === 'url'
                  ? 'text-primary'
                  : 'text-gray-400 dark:text-gray-500 hover:text-gray-600 dark:hover:text-gray-300'
              }`}
            >
              <Link2 size={16} />
              {t('home.pasteUrl')}
              {tab === 'url' && (
                <span className="absolute bottom-0 left-4 right-4 h-0.5 bg-gradient-to-r from-primary to-accent rounded-full" />
              )}
            </button>
          </div>

          <div className="p-5">
            {tab === 'file' ? (
              <FileDropZone files={files} onFilesSelect={setFiles} />
            ) : (
              <UrlInput url={url} onUrlChange={setUrl} />
            )}
          </div>

          <div className="px-5 pb-5">
            <button
              onClick={handleConvert}
              data-convert-btn
              disabled={!canConvert || loading}
              className={`w-full py-3 rounded-xl text-sm font-semibold transition-all duration-300 ${
                canConvert && !loading
                  ? 'btn-primary gradient-primary'
                  : 'bg-gray-100 dark:bg-gray-800 text-gray-400 dark:text-gray-600 cursor-not-allowed'
              }`}
            >
              {loading ? (
                <span className="flex items-center justify-center gap-2">
                  <svg className="animate-spin h-4 w-4" viewBox="0 0 24 24">
                    <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" fill="none" />
                    <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
                  </svg>
                  {uploadProgress.total > 1
                    ? `${uploadProgress.current} / ${uploadProgress.total}`
                    : t('home.submitting')}
                </span>
              ) : (
                <span className="flex items-center justify-center gap-2">
                  {t('home.convertBtn')}
                  <ArrowRight size={16} />
                </span>
              )}
            </button>
          </div>
        </div>

        <p className="text-center mt-5 text-xs text-gray-400 dark:text-gray-600">
          {t('home.footerPrivacy')}
        </p>
      </div>
    </div>
  );
}
