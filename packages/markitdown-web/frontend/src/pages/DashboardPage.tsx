import { useEffect, useState, useRef } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import {
  FileText, ArrowUpRight, Zap, TrendingUp,
  BarChart3, Clock, Activity, Target,
} from 'lucide-react';
import { getDashboardStats } from '../api/client';
import { SEOHead } from '../components/SEOHead';

function AnimatedNumber({ value, suffix = '' }: { value: number; suffix?: string }) {
  const [display, setDisplay] = useState(0);
  const ref = useRef<HTMLSpanElement>(null);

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

  return <span ref={ref}>{display.toLocaleString()}{suffix}</span>;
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

function HourlyChart({ data }: { data: { hour: string; cnt: number }[] }) {
  const max = Math.max(...data.map(d => d.cnt), 1);
  return (
    <div className="flex items-end gap-1 h-20">
      {data.map((d, i) => (
        <div key={i} className="flex-1 flex flex-col items-center gap-1 group">
          <div
            className="w-full rounded-t-md bg-gradient-to-t from-primary to-accent opacity-80 hover:opacity-100 transition-all duration-200 group-hover:from-[#6366F1] group-hover:to-[#EC4899]"
            style={{ height: `${Math.max((d.cnt / max) * 80, 6)}%`, transition: 'height 0.5s cubic-bezier(0.16, 1, 0.3, 1)' }}
            title={`${d.hour}:00 — ${d.cnt} conversions`}
          />
        </div>
      ))}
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

  const hourlyData = Array.from({ length: 24 }, (_, i) => {
    const hour = String(i).padStart(2, '0');
    const found = data.hourly.find((h: { hour: string; cnt: number }) => h.hour === hour);
    return { hour, cnt: found ? found.cnt : 0 };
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
          <div className="flex justify-between mt-2 text-[10px] text-gray-400">
            <span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>23:00</span>
          </div>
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
            {data.recent.map((item) => (
              <Link key={item.task_id} to={`/result/${item.task_id}`}
                className="flex items-center gap-3 p-2 -mx-2 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-800/50 transition-colors group">
                <div className={`w-8 h-8 rounded-lg flex items-center justify-center ${
                  item.status === 'completed' ? 'bg-green-50 dark:bg-green-900/30 text-green-600' : 'bg-red-50 dark:bg-red-900/30 text-red-500'
                }`}>
                  <FileText size={14} />
                </div>
                <div className="flex-1 min-w-0">
                  <p className="text-xs font-medium text-gray-900 dark:text-gray-100 truncate">{item.filename || 'URL Conversion'}</p>
                  <p className="text-[10px] text-gray-400">{item.detected_format?.replace('.', '').toUpperCase()} · {item.markdown_length.toLocaleString()} {t('history.chars')}</p>
                </div>
                <span className={`text-[10px] px-1.5 py-0.5 rounded-full font-medium ${
                  item.status === 'completed' ? 'bg-green-50 dark:bg-green-900/30 text-green-600' : 'bg-red-50 dark:bg-red-900/30 text-red-500'
                }`}>
                  {item.status === 'completed' ? t('dashboard.completed') : t('dashboard.failed')}
                </span>
              </Link>
            ))}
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
