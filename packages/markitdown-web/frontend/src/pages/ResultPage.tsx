import { useState, useEffect, useCallback, useRef } from 'react';
import { useParams, Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { ArrowLeft, Download, Copy, Check, FileText, AlertCircle, Loader2, WifiOff, Upload, Cpu, CheckCircle, RefreshCw } from 'lucide-react';
import toast from 'react-hot-toast';
import { getTask, getContentSlice, downloadMarkdown } from '../api/client';
import { useWebSocket } from '../hooks/useWebSocket';
import { TableOfContents } from '../components/TableOfContents';
import { getHostname } from '../utils/url';
import type { TaskResponse, WSEvent } from '../types';

// Characters fetched per request. The full document (tens of MB for large
// EPUBs) is never downloaded or rendered at once — only bounded pages are,
// so the browser never has to lay out a multi-megabyte text node.
const PAGE_SIZE = 200_000;
// Hard cap on how much text is kept in the DOM. Beyond this the user is
// directed to download the file instead.
const MAX_DISPLAY_CHARS = 2_000_000;

export function ResultPage() {
  const { t, i18n } = useTranslation();
  const { taskId } = useParams<{ taskId: string }>();
  const [task, setTask] = useState<TaskResponse | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [progressMsg, setProgressMsg] = useState('');
  const [progress, setProgress] = useState(0);
  const [phase, setPhase] = useState<'upload' | 'process' | 'complete' | 'error'>('upload');
  const [copied, setCopied] = useState(false);
  const [wsDisconnected, setWsDisconnected] = useState(false);
  // Paginated content state — only a bounded slice is ever in memory/DOM.
  const [content, setContent] = useState('');
  const [contentOffset, setContentOffset] = useState(0);
  const [contentByteOffset, setContentByteOffset] = useState(0);
  const [totalChars, setTotalChars] = useState(0);
  const [loadingContent, setLoadingContent] = useState(false);
  const loadingContentRef = useRef(false);
  const contentLengthRef = useRef(0);
  const pollRef = useRef<ReturnType<typeof setInterval> | undefined>(undefined);

  const fetchSlice = useCallback(async (offset: number, append: boolean) => {
    if (!taskId || loadingContentRef.current) return;
    loadingContentRef.current = true;
    setLoadingContent(true);
    try {
      const slice = await getContentSlice(taskId, offset, PAGE_SIZE);
      setTotalChars(slice.total);
      setContentByteOffset(slice.next_offset);
      contentLengthRef.current = (append ? contentLengthRef.current : 0) + slice.content.length;
      setContentOffset(contentLengthRef.current);
      setContent(prev => (append ? prev + slice.content : slice.content));
    } catch {
      // Keep whatever was already loaded; the UI offers a retry button.
      toast.error(t('toast.contentLoadFailed'));
    } finally {
      loadingContentRef.current = false;
      setLoadingContent(false);
    }
  }, [taskId, t]);

  const refreshTask = useCallback(async () => {
    if (!taskId) return;
    try {
      const data = await getTask(taskId);
      setLoadError(null);
      // Stop polling as soon as the compact status response reaches a terminal state.
      // Loading a large result may take longer than the polling interval.
      if (data.status !== 'processing' && pollRef.current) {
        clearInterval(pollRef.current);
        pollRef.current = undefined;
      }
      setTask(data);
      if (data.status === 'completed') {
        await fetchSlice(0, false);
      }
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : t('result.unknownError');
      setLoadError(message);
    }
  }, [taskId, fetchSlice, t]);

  const handleWSEvent = useCallback((event: WSEvent) => {
    setProgressMsg(event.message || event.event);
    if (event.event === 'started') { setProgress(5); setPhase('upload'); }
    if (event.event === 'detecting') { setProgress(20); setPhase('process'); }
    if (event.event === 'converting') { setProgress(40); setPhase('process'); }
    if (event.event === 'progress' || event.event === 'connected') { setProgress(65); setPhase('process'); }
    if (event.event === 'completed') { setProgress(100); setPhase('complete'); refreshTask(); }
    if (event.event === 'failed') { setProgress(100); setPhase('error'); refreshTask(); }
  }, [refreshTask]);

  // Polling fallback — only for in-progress tasks
  useEffect(() => {
    if (!task || task.status === 'processing') {
      pollRef.current = setInterval(refreshTask, 2000);
    } else {
      if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = undefined; }
    }
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [refreshTask, task]);

  // Only connect WS for in-progress tasks (skip for completed/cached)
  useWebSocket({
    taskId: taskId && task?.status === 'processing' ? taskId : null,
    onEvent: handleWSEvent,
    onDisconnect: () => setWsDisconnected(true),
  });

  const loadMore = useCallback(() => {
    if (contentOffset >= totalChars) return;
    if (content.length >= MAX_DISPLAY_CHARS) return;
    fetchSlice(contentByteOffset, true);
  }, [contentByteOffset, contentOffset, totalChars, content.length, fetchSlice]);

  const handleDownload = async () => {
    if (!taskId) return;
    try {
      const blob = await downloadMarkdown(taskId);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${task?.filename?.split('.')[0] || 'converted'}.md`;
      a.click();
      URL.revokeObjectURL(url);
      toast.success(t('toast.downloadSuccess'));
    } catch { toast.error(t('toast.downloadFailed')); }
  };

  const handleCopy = async () => {
    if (!content) return;
    try {
      await navigator.clipboard.writeText(content);
      setCopied(true);
      toast.success(t('toast.copied'));
      if (contentOffset < totalChars) toast(t('result.copyPreviewNotice'));
      setTimeout(() => setCopied(false), 2000);
    } catch { toast.error(t('toast.copyFailed')); }
  };

  const locale = i18n.language?.startsWith('zh') ? 'zh-CN' : 'en-US';
  const sourceHost = getHostname(task?.source_url);
  const taskTitle =
    task?.page_title ||
    task?.filename ||
    sourceHost ||
    (task?.source_url ? t('history.urlConversion') : t('result.untitled'));
  const sourceFormat = task?.detected_format
    ? task.detected_format.replace('.', '').toUpperCase()
    : task?.source_url
    ? t('history.webPage')
    : '';
  const outputFilename = task?.filename
    ? `${task.filename.replace(/\.[^.]+$/, '')}.md`
    : task?.page_title
    ? `${task.page_title}.md`
    : 'output.md';
  const isProcessing = !task || task.status === 'processing';

  return (
    <div className="max-w-4xl mx-auto px-4 py-8">
      <Link
        to="/"
        className="inline-flex items-center gap-1.5 text-sm text-gray-400 dark:text-gray-500 hover:text-gray-600 dark:hover:text-gray-300 transition-colors mb-6 icon-hover"
      >
        <ArrowLeft size={16} />
        {t('result.back')}
      </Link>

      {!task && loadError ? (
        <div className="glass rounded-2xl p-12 text-center animate-scale-in">
          <div className="w-16 h-16 mx-auto mb-5 rounded-2xl bg-red-50 dark:bg-red-900/20 flex items-center justify-center">
            <AlertCircle size={32} className="text-danger" />
          </div>
          <h2 className="text-lg font-semibold text-gray-900 dark:text-gray-100 mb-2">{t('result.loadFailed')}</h2>
          <p className="text-sm text-gray-500 dark:text-gray-400 max-w-md mx-auto whitespace-pre-wrap mb-2">
            {loadError}
          </p>
          <p className="text-xs text-gray-400 dark:text-gray-500 mb-6">{t('result.retryAdvice')}</p>
          <div className="flex items-center justify-center gap-3">
            <button
              onClick={() => { setLoadError(null); void refreshTask(); }}
              className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-xl text-sm font-semibold btn-primary gradient-primary"
            >
              <RefreshCw size={14} />
              {t('result.retryLoad')}
            </button>
            <Link
              to="/"
              className="inline-block px-5 py-2.5 rounded-xl text-sm font-medium text-gray-500 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
            >
              {t('result.back')}
            </Link>
          </div>
        </div>
      ) : isProcessing ? (
        <div className="glass rounded-2xl p-12 text-center animate-scale-in">
          <div className="w-16 h-16 mx-auto mb-5 rounded-2xl bg-primary/10 flex items-center justify-center">
            <Loader2 size={32} className="text-primary animate-spin" />
          </div>
          <h2 className="text-lg font-semibold text-gray-900 dark:text-gray-100 mb-2">{t('result.converting')}</h2>
          <p className="text-sm text-gray-500 dark:text-gray-400 mb-6">{progressMsg}</p>
          {wsDisconnected && (
            <div className="inline-flex items-center gap-1.5 text-xs text-amber-600 dark:text-amber-400 bg-amber-50 dark:bg-amber-900/20 px-3 py-1 rounded-full mb-6">
              <WifiOff size={12} />
              {t('result.realtimeDisconnected')}
            </div>
          )}

          {/* Phase indicators */}
          <div className="flex items-center justify-center gap-2 mb-5">
            {[
              { key: 'upload', icon: Upload, label: t('result.phaseUpload') },
              { key: 'process', icon: Cpu, label: t('result.phaseProcess') },
              { key: 'complete', icon: CheckCircle, label: t('result.phaseDone') },
            ].map(({ key, icon: Icon, label }) => {
              const phases: Record<string, boolean> = { upload: phase === 'upload' || phase === 'process' || phase === 'complete', process: phase === 'process' || phase === 'complete', complete: phase === 'complete' };
              const isActive = phases[key];
              return (
                <div key={key} className="flex flex-col items-center gap-1.5">
                  <div className={`w-8 h-8 rounded-full flex items-center justify-center transition-all duration-500 ${
                    isActive ? 'bg-primary text-white' : 'bg-gray-100 dark:bg-gray-800 text-gray-400'
                  } ${key === phase ? 'animate-glow' : ''}`}>
                    <Icon size={14} />
                  </div>
                  <span className={`text-[9px] font-medium ${isActive ? 'text-primary' : 'text-gray-400'}`}>
                    {label}
                  </span>
                </div>
              );
            })}
          </div>

          <div className="max-w-xs mx-auto">
            <div className="h-2 bg-gray-100 dark:bg-gray-800 rounded-full overflow-hidden">
              <div
                className="h-full progress-gradient rounded-full transition-all duration-700 ease-out"
                style={{ width: `${progress}%` }}
              />
            </div>
            <p className="text-xs text-gray-400 mt-2">{progress}%</p>
          </div>
        </div>
      ) : task.status === 'failed' ? (
        <div className="glass rounded-2xl p-12 text-center animate-scale-in">
          <div className="w-16 h-16 mx-auto mb-5 rounded-2xl bg-red-50 dark:bg-red-900/20 flex items-center justify-center">
            <AlertCircle size={32} className="text-danger" />
          </div>
          <h2 className="text-lg font-semibold text-gray-900 dark:text-gray-100 mb-2">{t('result.failed')}</h2>
          <p className="text-sm text-gray-700 dark:text-gray-300 max-w-md mx-auto whitespace-pre-wrap mb-3">
            {task.error_message || t('result.unknownError')}
          </p>
          <div className="flex flex-wrap items-center justify-center gap-2 mb-3 text-[11px]">
            {task.error_code && (
              <span className="px-2 py-0.5 rounded-md bg-red-50 dark:bg-red-900/20 text-red-600 dark:text-red-400 font-mono">
                {task.error_code}
              </span>
            )}
            {task.error_stage && (
              <span className="px-2 py-0.5 rounded-md bg-gray-100 dark:bg-gray-800 text-gray-500 dark:text-gray-400">
                {t('result.failedStage')}: {task.error_stage}
              </span>
            )}
            {task.http_status && (
              <span className="px-2 py-0.5 rounded-md bg-gray-100 dark:bg-gray-800 text-gray-500 dark:text-gray-400">
                HTTP {task.http_status}
              </span>
            )}
            {typeof task.duration_ms === 'number' && (
              <span className="px-2 py-0.5 rounded-md bg-gray-100 dark:bg-gray-800 text-gray-500 dark:text-gray-400">
                {(task.duration_ms / 1000).toFixed(1)}s
              </span>
            )}
          </div>
          {task.source_url && (
            <p className="text-xs text-gray-400 dark:text-gray-500 max-w-md mx-auto truncate mb-3" title={task.source_url}>
              {task.source_url}
            </p>
          )}
          <p className="text-xs text-gray-400 dark:text-gray-500 max-w-md mx-auto mb-6">
            {t('result.retryAdvice')}
          </p>
          <Link
            to="/"
            className="inline-block px-6 py-2.5 rounded-xl text-sm font-semibold btn-primary gradient-primary"
          >
            {t('result.retry')}
          </Link>
        </div>
      ) : (
        <div className="animate-float-up">
          {/* Header */}
          <div className="mb-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div>
              <h1 className="text-xl font-bold text-gray-900 dark:text-gray-100 flex items-center gap-2.5">
                <div className="w-8 h-8 rounded-lg gradient-primary flex items-center justify-center">
                  <FileText size={16} className="text-white" />
                </div>
                {taskTitle}
              </h1>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 mt-1.5">
                {sourceFormat && (
                  <span className="text-xs px-2 py-0.5 rounded-md bg-primary/10 text-primary font-medium">
                    {sourceFormat}
                  </span>
                )}
                <span className="text-xs px-2 py-0.5 rounded-md bg-gray-100 dark:bg-gray-800 text-gray-500 dark:text-gray-400 font-medium">
                  → Markdown (.md)
                </span>
                {sourceHost && (
                  <a
                    href={task.source_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-xs text-gray-400 dark:text-gray-500 hover:text-primary truncate max-w-[220px]"
                    title={task.source_url}
                  >
                    {sourceHost}
                  </a>
                )}
                <span className="text-xs text-gray-400 dark:text-gray-500">
                  {(task.markdown_length ?? 0).toLocaleString()} {t('history.chars')}
                </span>
                {typeof task.duration_ms === 'number' && (
                  <span className="text-xs text-gray-400 dark:text-gray-500">
                    {(task.duration_ms / 1000).toFixed(1)}s
                  </span>
                )}
                {task.completed_at && (
                  <span className="text-xs text-gray-400 dark:text-gray-500">
                    {new Date(task.completed_at).toLocaleString(locale)}
                  </span>
                )}
              </div>
            </div>

            <div className="flex items-center gap-2">
              <button
                onClick={handleCopy}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-sm font-medium text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-800 transition-all card-hover"
              >
                {copied ? <Check size={16} className="text-success" /> : <Copy size={16} />}
                {copied ? t('result.copied') : t('result.copy')}
              </button>
              <button
                onClick={handleDownload}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-sm font-semibold btn-primary gradient-primary"
              >
                <Download size={16} />
                {t('result.download')}
              </button>
            </div>
          </div>

          {/* Content */}
          <div className="glass rounded-2xl overflow-hidden card-hover">
            <div className="px-5 py-3 border-b border-gray-100 dark:border-gray-800/50 bg-gray-50/50 dark:bg-gray-800/20 flex items-center gap-2">
              <div className="flex gap-1.5">
                <div className="w-3 h-3 rounded-full bg-red-400/70" />
                <div className="w-3 h-3 rounded-full bg-amber-400/70" />
                <div className="w-3 h-3 rounded-full bg-green-400/70" />
              </div>
              <span className="text-xs text-gray-400 dark:text-gray-500 ml-2 font-mono">
                {outputFilename}
              </span>
            </div>
            <div className="p-6">
              <TableOfContents markdown={content} />
              <div className="max-h-[55vh] overflow-auto">
                {loadingContent && !content ? (
                  <div className="flex items-center justify-center gap-2 py-12 text-gray-400">
                    <Loader2 size={16} className="animate-spin" />
                    <span className="text-sm">{t('common.loading')}</span>
                  </div>
                ) : (
                  <pre className="text-sm text-gray-800 dark:text-gray-200 font-mono leading-relaxed whitespace-pre-wrap break-words">
                    {content || t('result.emptyResult')}
                  </pre>
                )}
              </div>

              {/* Pagination / status footer */}
              <div className="mt-4 flex flex-col items-center gap-2">
                {task.status === 'completed' && !content && !loadingContent && (
                  <button
                    onClick={() => fetchSlice(0, false)}
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-sm font-medium text-primary hover:bg-primary/10 transition-all"
                  >
                    <RefreshCw size={14} />
                    {t('result.retryLoad')}
                  </button>
                )}

                {content && contentOffset < totalChars && content.length < MAX_DISPLAY_CHARS && (
                  <>
                    <p className="text-xs text-gray-400 dark:text-gray-500">
                      {t('result.truncatedNotice', {
                        shown: content.length.toLocaleString(),
                        total: totalChars.toLocaleString(),
                      })}
                    </p>
                    <button
                      onClick={loadMore}
                      disabled={loadingContent}
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-sm font-semibold btn-primary gradient-primary disabled:opacity-60"
                    >
                      {loadingContent ? (
                        <>
                          <Loader2 size={14} className="animate-spin" />
                          {t('common.loading')}
                        </>
                      ) : (
                        <>
                          <Download size={14} />
                          {t('result.loadMore')}
                        </>
                      )}
                    </button>
                  </>
                )}

                {content && content.length >= MAX_DISPLAY_CHARS && contentOffset < totalChars && (
                  <p className="text-xs text-gray-400 dark:text-gray-500">
                    {t('result.previewCapNotice')}
                  </p>
                )}

                {content && contentOffset >= totalChars && totalChars > 0 && (
                  <p className="text-xs text-gray-400 dark:text-gray-500">
                    {t('result.allLoaded')}
                  </p>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
