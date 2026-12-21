import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  FileText, Trash2, Eye, Clock, ChevronLeft, ChevronRight, Archive,
  CheckCircle2, XCircle, Loader2, Globe,
} from 'lucide-react';
import toast from 'react-hot-toast';
import { getHistory, deleteHistory } from '../api/client';
import { SEOHead } from '../components/SEOHead';
import type { HistoryItem } from '../types';
import { useNow } from '../hooks/useNow';
import { getHostname } from '../utils/url';

export function HistoryPage() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [page, setPage] = useState(1);
  const now = useNow();

  const { data, isLoading } = useQuery({
    queryKey: ['history', page],
    queryFn: () => getHistory(page, 20),
  });

  const deleteMutation = useMutation({
    mutationFn: deleteHistory,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['history'] });
      toast.success(t('toast.deleted'));
    },
    onError: () => toast.error(t('toast.deleteFailed')),
  });

  const formatTime = (iso: string) => {
    if (now === null) return new Date(iso).toLocaleDateString();
    const diff = now - new Date(iso).getTime();
    if (diff < 60000) return t('time.justNow');
    if (diff < 3600000) return t('time.minutesAgo', { n: Math.floor(diff / 60000) });
    if (diff < 86400000) return t('time.hoursAgo', { n: Math.floor(diff / 3600000) });
    return new Date(iso).toLocaleDateString();
  };

  const formatSize = (bytes: number) => {
    if (!bytes) return '';
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  };

  const getFormatStyle = (fmt?: string, isUrl?: boolean) => {
    const ext = fmt?.replace('.', '');
    const colors: Record<string, string> = {
      pdf: 'bg-red-50 text-red-600 dark:bg-red-900/30 dark:text-red-400',
      docx: 'bg-blue-50 text-blue-600 dark:bg-blue-900/30 dark:text-blue-400',
      xlsx: 'bg-green-50 text-green-600 dark:bg-green-900/30 dark:text-green-400',
      pptx: 'bg-orange-50 text-orange-600 dark:bg-orange-900/30 dark:text-orange-400',
      json: 'bg-amber-50 text-amber-600 dark:bg-amber-900/30 dark:text-amber-400',
      html: 'bg-teal-50 text-teal-600 dark:bg-teal-900/30 dark:text-teal-400',
      csv: 'bg-green-50 text-green-600 dark:bg-green-900/30 dark:text-green-400',
    };
    if (colors[ext || '']) return colors[ext || ''];
    if (isUrl) return 'bg-indigo-50 text-indigo-600 dark:bg-indigo-900/30 dark:text-indigo-400';
    return 'bg-gray-50 text-gray-600 dark:bg-gray-800 dark:text-gray-400';
  };

  const getSourceFormat = (item: HistoryItem) => {
    if (item.detected_format) return item.detected_format.replace('.', '').toUpperCase();
    if (item.source_url) return t('history.webPage');
    return t('history.unknownFormat');
  };

  const getTitle = (item: HistoryItem) => {
    if (item.filename) return item.filename;
    if (item.page_title) return item.page_title;
    const hostname = getHostname(item.source_url);
    if (hostname) return hostname;
    return item.source_url ? t('history.urlConversion') : t('history.unknownSource');
  };

  return (
    <div className="max-w-3xl mx-auto px-4 py-6 sm:py-8">
      <SEOHead
        title={t('seo.historyTitle')}
        description={t('seo.historyDesc')}
        path="/history"
      />
      <div className="mb-6 sm:mb-8 animate-float-up">
        <h1 className="text-xl sm:text-2xl font-bold bg-gradient-to-r from-primary to-accent bg-clip-text text-transparent">
          {t('history.title')}
        </h1>
        <p className="text-sm text-gray-400 dark:text-gray-500 mt-1">{t('history.subtitle')}</p>
      </div>

      {isLoading ? (
        <div className="space-y-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className="glass rounded-2xl p-5 shimmer h-[88px]" />
          ))}
        </div>
      ) : data && data.items.length > 0 ? (
        <>
          <div className="space-y-2.5 animate-stagger">
            {data.items.map((item: HistoryItem) => {
              const isUrl = Boolean(item.source_url);
              const isFailed = item.status === 'failed';
              const isCompleted = item.status === 'completed';
              const isProcessing = !isFailed && !isCompleted;
              const hostname = getHostname(item.source_url);
              return (
                <div
                  key={item.task_id}
                  className="glass rounded-2xl overflow-hidden card-hover"
                >
                  {/* Row: Info + Actions */}
                  <div className="flex items-center gap-3 p-3 sm:p-4">
                    {/* Format icon */}
                    <div className={`w-9 h-9 sm:w-10 sm:h-10 rounded-xl flex items-center justify-center shrink-0 ${getFormatStyle(item.detected_format, isUrl)}`}>
                      {isUrl && !item.detected_format ? <Globe size={17} /> : <FileText size={17} />}
                    </div>

                    {/* File info */}
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-semibold text-gray-900 dark:text-gray-100 truncate">
                        {getTitle(item)}
                      </p>
                      <div className="flex flex-wrap items-center gap-1.5 mt-1">
                        <span className={`inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded font-medium ${
                          isCompleted
                            ? 'bg-green-50 text-green-700 dark:bg-green-900/30 dark:text-green-400'
                            : isFailed
                            ? 'bg-red-50 text-red-600 dark:bg-red-900/30 dark:text-red-400'
                            : 'bg-amber-50 text-amber-700 dark:bg-amber-900/30 dark:text-amber-400'
                        }`}>
                          {isCompleted && <CheckCircle2 size={10} />}
                          {isFailed && <XCircle size={10} />}
                          {isProcessing && <Loader2 size={10} className="animate-spin" />}
                          {isCompleted
                            ? t('history.statusCompleted')
                            : isFailed
                            ? t('history.statusFailed')
                            : t('history.statusProcessing')}
                        </span>
                        <span className="text-[10px] px-1.5 py-0.5 rounded font-medium text-gray-500 dark:text-gray-400 bg-gray-100 dark:bg-gray-800">
                          {getSourceFormat(item)}
                        </span>
                        {isCompleted && (
                          <span className="text-[10px] px-1.5 py-0.5 rounded font-medium text-primary bg-primary/10">
                            {t('history.outputFormat')}
                          </span>
                        )}
                        {hostname && (
                          <span className="text-[11px] text-gray-400 truncate max-w-[160px] sm:max-w-[220px]" title={item.source_url}>
                            {hostname}
                          </span>
                        )}
                        <span className="text-[11px] text-gray-400 hidden sm:inline">
                          {formatSize(item.file_size || 0)}
                          {formatSize(item.file_size || 0) ? ' · ' : ''}
                          {isCompleted
                            ? `${(item.markdown_length ?? 0).toLocaleString()} ${t('history.chars')}`
                            : isFailed
                            ? (item.error_code || t('history.failedNoOutput'))
                            : t('history.processingHint')}
                        </span>
                        <span className="text-[11px] text-gray-400 flex items-center gap-1">
                          <Clock size={10} />
                          {formatTime(item.created_at)}
                        </span>
                      </div>
                      {isFailed && (
                        <p className="mt-1 text-[11px] text-red-600 dark:text-red-400 break-words">
                          {item.error_message || t('history.unknownFailure')}
                          {item.error_stage ? (
                            <span className="text-gray-400 dark:text-gray-500"> · {t('history.failedStage')}: {item.error_stage}</span>
                          ) : null}
                        </p>
                      )}
                    </div>

                    {/* Action buttons — always visible */}
                    <div className="flex items-center gap-1.5 shrink-0">
                      <Link
                        to={`/result/${item.task_id}`}
                        className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-primary/10 text-primary hover:bg-primary/20 transition-colors"
                        title={t('history.view')}
                      >
                        <Eye size={13} />
                        <span className="hidden sm:inline">{t('history.view')}</span>
                      </Link>
                      <button
                        onClick={() => {
                          if (window.confirm(t('history.confirmDelete'))) {
                            deleteMutation.mutate(item.task_id);
                          }
                        }}
                        className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-gray-100 dark:bg-gray-800 text-gray-500 dark:text-gray-400 hover:bg-red-50 dark:hover:bg-red-900/30 hover:text-danger transition-colors"
                        title={t('history.delete')}
                      >
                        <Trash2 size={13} />
                        <span className="hidden sm:inline">{t('history.delete')}</span>
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          {data.total > 20 && (
            <div className="flex items-center justify-center gap-4 mt-6 animate-fade-in">
              <button
                onClick={() => setPage(p => Math.max(1, p - 1))}
                disabled={page === 1}
                className="p-2 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800 disabled:opacity-30 transition-colors"
              >
                <ChevronLeft size={18} />
              </button>
              <span className="text-sm text-gray-400 font-medium">
                {page} / {Math.ceil(data.total / 20)}
              </span>
              <button
                onClick={() => setPage(p => p + 1)}
                disabled={page * 20 >= data.total}
                className="p-2 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800 disabled:opacity-30 transition-colors"
              >
                <ChevronRight size={18} />
              </button>
            </div>
          )}
        </>
      ) : (
        <div className="glass rounded-2xl p-12 text-center animate-scale-in">
          <div className="w-14 h-14 mx-auto mb-3 rounded-2xl bg-gray-100 dark:bg-gray-800 flex items-center justify-center">
            <Archive size={24} className="text-gray-300 dark:text-gray-600" />
          </div>
          <p className="text-sm text-gray-500 dark:text-gray-400">{t('history.empty')}</p>
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 mt-4 text-sm text-primary hover:text-primary-hover font-medium"
          >
            {t('history.startFirst')}
            <ChevronRight size={14} />
          </Link>
        </div>
      )}
    </div>
  );
}
