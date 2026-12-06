import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { FileText, Trash2, Eye, Clock, ChevronLeft, ChevronRight, Archive } from 'lucide-react';
import toast from 'react-hot-toast';
import { getHistory, deleteHistory } from '../api/client';
import { SEOHead } from '../components/SEOHead';
import type { HistoryItem } from '../types';
import { useNow } from '../hooks/useNow';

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

  const getFormatStyle = (fmt?: string) => {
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
    return colors[ext || ''] || 'bg-gray-50 text-gray-600 dark:bg-gray-800 dark:text-gray-400';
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
            {data.items.map((item: HistoryItem) => (
              <div
                key={item.task_id}
                className="glass rounded-2xl overflow-hidden card-hover"
              >
                {/* Row: Info + Actions */}
                <div className="flex items-center gap-3 p-3 sm:p-4">
                  {/* Format icon */}
                  <div className={`w-9 h-9 sm:w-10 sm:h-10 rounded-xl flex items-center justify-center shrink-0 ${getFormatStyle(item.detected_format)}`}>
                    <FileText size={17} />
                  </div>

                  {/* File info */}
                  <div className="flex-1 min-w-0">
                    <p className="text-sm font-semibold text-gray-900 dark:text-gray-100 truncate">
                      {item.filename || 'URL Conversion'}
                    </p>
                    <div className="flex items-center gap-2 mt-0.5">
                      <span className="text-[10px] px-1.5 py-0.5 rounded font-medium text-gray-500 dark:text-gray-400 bg-gray-100 dark:bg-gray-800">
                        {item.detected_format?.replace('.', '').toUpperCase() || '?'}
                      </span>
                      <span className="text-[11px] text-gray-400 hidden sm:inline">
                        {formatSize(item.file_size || 0)} · {item.markdown_length?.toLocaleString()} {t('history.chars')}
                      </span>
                      <span className="text-[11px] text-gray-400 flex items-center gap-1">
                        <Clock size={10} />
                        {formatTime(item.created_at)}
                      </span>
                    </div>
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
            ))}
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
