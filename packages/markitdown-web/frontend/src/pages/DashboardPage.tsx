import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import {
  FileText, ArrowUpRight, Zap, TrendingUp,
  BarChart3, Clock, Activity, Target, Globe, CheckCircle2, XCircle, Loader2,
} from 'lucide-react';
import { getDashboardStats } from '../api/client';
import { SEOHead } from '../components/SEOHead';
import { getHostname } from '../utils/url';

function AnimatedNumber({ value, suffix = '' }: { value: number; suffix?: string }) {
  const [display, setDisplay] = useState(0);

  useEffect(() => {
    const target = value;
    const duration = 1200;
    const steps = 30;
    const increment = target / steps;
    let current = 0;
    let step = 0;

    const timer = setInterval(() => {
      step++;
      current += increment;
      if (step >= steps) { setDisplay(target); clearInterval(timer); }
      else { setDisplay(Math.floor(current)); }
    }, duration / steps);

    return () => clearInterval(timer);
  }, [value]);

  return <span>{display.toLocaleString()}{suffix}</span>;
}

function StatCard({
  title, value, suffix = '', icon: Icon, gradient, delay,
}: {
  title: string; value: number; suffix?: string; icon: React.ElementType; gradient: string; delay: number;
}) {
  return (
    <div className="stat-card glass rounded-2xl p-5 card-hover animate-scale-in" style={{ animationDelay: `${delay}ms` }}>
      <div className="flex items-start justify-between mb-3">
        <div className={`w-10 h-10 rounded-xl ${gradient} flex items-center justify-center`}>
          <Icon size={20} className="text-white" />
        </div>
        <TrendingUp size={14} className="text-gray-300 dark:text-gray-600" />
      </div>
      <p className="text-2xl font-bold text-gray-900 dark:text-gray-100 mb-1 tracking-tight">
        <AnimatedNumber value={value} suffix={suffix} />
      </p>
      <p className="text-xs text-gray-500 dark:text-gray-400 font-medium">{title}</p>
    </div>
  );
}

interface HourPoint {
  hour: string;
  cnt: number;
  start?: string;
  label?: string;
}

function HourlyChart({ data }: { data: HourPoint[] }) {
  const { t } = useTranslation();
  const max = Math.max(...data.map((d) => d.cnt), 1);
  const total = data.reduce((sum, d) => sum + d.cnt, 0);

  // Show a handful of readable x-axis labels rather than all 24 cramped hours.
  const tickIndexes = new Set(
    [0, Math.floor(data.length / 6), Math.floor(data.length / 2), Math.floor((data.length * 5) / 6), data.length - 1]
  );
  const shortLabel = (d: HourPoint) => d.label || `${d.hour}:00`;

  return (
    <div>
      <div className="flex items-baseline justify-between mb-3">
        <p className="text-xs text-gray-400 dark:text-gray-500">
          {t('dashboard.hourlyTotal', { count: total })}
        </p>
        <p className="text-[11px] text-gray-400 dark:text-gray-500">
          {t('dashboard.hourlyPeak', { count: total === 0 ? 0 : max })}
        </p>
      </div>
      <div className="relative h-36" role="img" aria-label={t('dashboard.hourlyActivity')}>
        {/* Reference gridlines */}
        <div className="absolute inset-x-0 top-0 border-t border-dashed border-gray-200/70 dark:border-gray-700/60" />
        <div className="absolute inset-x-0 top-1/2 border-t border-dashed border-gray-200/50 dark:border-gray-700/40" />
        <div className="absolute inset-x-0 bottom-0 border-t border-gray-200 dark:border-gray-700" />

        <div className="absolute inset-0 flex items-end gap-1 pb-0.5">
          {data.map((d, i) => (
            <div key={d.start || `${d.hour}-${i}`} className="relative flex-1 h-full flex items-end group">
              <div
                className="w-full rounded-t-md bg-gradient-to-t from-primary to-accent opacity-80 group-hover:opacity-100 transition-all duration-200"
                style={{ height: `${d.cnt > 0 ? Math.max((d.cnt / max) * 100, 8) : 0}%` }}
                title={t('dashboard.chartTooltip', { time: shortLabel(d), count: d.cnt })}
              />
              {(d.cnt > 0 || data.length <= 12) && (
                <span className="pointer-events-none absolute -top-6 left-1/2 -translate-x-1/2 whitespace-nowrap rounded-md bg-gray-900 px-1.5 py-0.5 text-[10px] font-medium text-white opacity-0 shadow-lg transition-opacity group-hover:opacity-100 dark:bg-gray-100 dark:text-gray-900">
                  {d.cnt}
                </span>
              )}
            </div>
          ))}
        </div>
      </div>
      <div className="relative mt-2 h-4 text-[10px] text-gray-400 dark:text-gray-500">
        {data.map((d, i) =>
          tickIndexes.has(i) ? (
            <span
              key={d.start || `${d.hour}-${i}`}
              className="absolute -translate-x-1/2 whitespace-nowrap"
              style={{
                left: `${((i + 0.5) / data.length) * 100}%`,
                transform:
                  i === 0
                    ? 'translateX(0)'
                    : i === data.length - 1
                    ? 'translateX(-100%)'
                    : 'translateX(-50%)',
              }}
            >
              {shortLabel(d)}
            </span>
          ) : null
        )}
      </div>
    </div>
  );
}

export function DashboardPage() {
  const { t } = useTranslation();
  const { data, isLoading } = useQuery({
    queryKey: ['dashboard'],
    queryFn: getDashboardStats,
    refetchInterval: 30000,
  });

  if (isLoading) {
    return (
      <div className="max-w-6xl mx-auto px-4 py-8 space-y-6">
        <div className="h-8 w-48 shimmer rounded-lg bg-gray-200 dark:bg-gray-800" />
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="glass rounded-2xl p-5 h-28 shimmer" />
          ))}
        </div>
      </div>
    );
  }

  if (!data) return null;

  // The backend returns 24 rolling chronological hour buckets (oldest -> newest)
  // with labels. Fall back to the legacy fixed 00..23 shape for older APIs.
  const hourlyData: HourPoint[] =
    Array.isArray(data.hourly) && data.hourly.length > 0 && data.hourly.some((h) => h.start || h.label)
      ? data.hourly.map((h) => ({
          hour: h.hour,
          cnt: h.cnt,
          start: h.start,
          label: h.label || `${h.hour}:00`,
        }))
      : Array.from({ length: 24 }, (_, i) => {
          const hour = String(i).padStart(2, '0');
          const found = data.hourly?.find((h) => h.hour === hour);
          return { hour, cnt: found ? found.cnt : 0, label: `${hour}:00` };
        });

  const stats = [
    { title: t('dashboard.totalConversions'), value: data.total_conversions, icon: Zap, gradient: 'gradient-primary' },
    { title: t('dashboard.todayConversions'), value: data.today_conversions, icon: Activity, gradient: 'gradient-warm' },
    { title: t('dashboard.totalCharacters'), value: data.total_characters, icon: FileText, gradient: 'gradient-cool' },
    { title: t('dashboard.successRate'), value: data.success_rate, suffix: '%', icon: Target, gradient: 'gradient-emerald' },
  ];

  return (
    <div className="max-w-6xl mx-auto px-4 py-8">
      <SEOHead
        title={t('seo.dashboardTitle')}
        description={t('seo.dashboardDesc')}
        path="/dashboard"
      />
      <div className="mb-8 animate-float-up">
        <h1 className="text-3xl font-bold bg-gradient-to-r from-primary via-accent to-primary bg-clip-text text-transparent">
          {t('dashboard.title')}
        </h1>
        <p className="text-sm text-gray-500 dark:text-gray-400 mt-1">{t('dashboard.subtitle')}</p>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        {stats.map((s, i) => <StatCard key={s.title} {...s} delay={i * 80} />)}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="glass rounded-2xl p-5 card-hover animate-scale-in" style={{ animationDelay: '350ms' }}>
          <div className="flex items-center gap-2 mb-4">
            <BarChart3 size={18} className="text-primary" />
            <h2 className="text-sm font-semibold text-gray-900 dark:text-gray-100">{t('dashboard.hourlyActivity')}</h2>
          </div>
          <HourlyChart data={hourlyData} />
        </div>

        <div className="glass rounded-2xl p-5 card-hover animate-scale-in" style={{ animationDelay: '430ms' }}>
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <Clock size={18} className="text-accent" />
              <h2 className="text-sm font-semibold text-gray-900 dark:text-gray-100">{t('dashboard.recentActivity')}</h2>
            </div>
            <Link to="/history" className="text-xs text-primary hover:text-primary-hover flex items-center gap-1 icon-hover">
              {t('dashboard.viewAll')} <ArrowUpRight size={12} />
            </Link>
          </div>

          <div className="space-y-3">
            {data.recent.map((item) => {
              const isCompleted = item.status === 'completed';
              const isFailed = item.status === 'failed';
              const hostname = getHostname(item.source_url);
              const title = item.filename || hostname || t('history.urlConversion');
              const sourceFormat = item.detected_format
                ? item.detected_format.replace('.', '').toUpperCase()
                : item.source_url
                ? t('history.webPage')
                : t('history.unknownFormat');
              return (
                <Link key={item.task_id} to={`/result/${item.task_id}`}
                  className="flex items-center gap-3 p-2 -mx-2 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-800/50 transition-colors group">
                  <div className={`w-8 h-8 rounded-lg flex items-center justify-center ${
                    isCompleted
                      ? 'bg-green-50 dark:bg-green-900/30 text-green-600'
                      : isFailed
                      ? 'bg-red-50 dark:bg-red-900/30 text-red-500'
                      : 'bg-amber-50 dark:bg-amber-900/30 text-amber-600'
                  }`}>
                    {item.source_url && !item.detected_format ? <Globe size={14} /> : <FileText size={14} />}
                  </div>
                  <div className="flex-1 min-w-0">
                    <p className="text-xs font-medium text-gray-900 dark:text-gray-100 truncate">{title}</p>
                    <p className="text-[10px] text-gray-400 truncate">
                      {sourceFormat}
                      {hostname ? ` · ${hostname}` : ''}
                      {isCompleted ? ` · ${(item.markdown_length ?? 0).toLocaleString()} ${t('history.chars')}` : ''}
                    </p>
                  </div>
                  <span className={`inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded-full font-medium ${
                    isCompleted
                      ? 'bg-green-50 dark:bg-green-900/30 text-green-600'
                      : isFailed
                      ? 'bg-red-50 dark:bg-red-900/30 text-red-500'
                      : 'bg-amber-50 dark:bg-amber-900/30 text-amber-600'
                  }`}>
                    {isCompleted && <CheckCircle2 size={10} />}
                    {isFailed && <XCircle size={10} />}
                    {!isCompleted && !isFailed && <Loader2 size={10} className="animate-spin" />}
                    {isCompleted
                      ? t('dashboard.completed')
                      : isFailed
                      ? t('dashboard.failed')
                      : t('history.statusProcessing')}
                  </span>
                </Link>
              );
            })}
            {data.recent.length === 0 && <p className="text-xs text-gray-400 text-center py-4">{t('dashboard.noRecords')}</p>}
          </div>
        </div>
      </div>

      {data.top_format && (
        <div className="mt-4 glass rounded-2xl p-5 card-hover animate-scale-in" style={{ animationDelay: '500ms' }}>
          <div className="flex items-center gap-4">
            <div className="w-12 h-12 rounded-xl gradient-aurora flex items-center justify-center">
              <FileText size={22} className="text-white" />
            </div>
            <div>
              <p className="text-xs text-gray-500 dark:text-gray-400">{t('dashboard.topFormat')}</p>
              <p className="text-lg font-bold text-gray-900 dark:text-gray-100">{data.top_format.replace('.', '').toUpperCase()}</p>
              <p className="text-xs text-gray-400">{t('dashboard.conversionsCount', { count: data.top_format_count })}</p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
