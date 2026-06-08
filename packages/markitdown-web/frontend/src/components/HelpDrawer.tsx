import { useState, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import {
  X, Search, Zap, BookOpen, MessageCircleQuestion,
  Keyboard, Upload, Download, Eye, Settings,
  FileUp, Files, FileArchive, CheckCircle, Sparkles
} from 'lucide-react';
import { FAQAccordion } from './FAQAccordion';
import { ShortcutGuide } from './ShortcutGuide';
import { HelpChecklist } from './HelpChecklist';

interface HelpDrawerProps {
  open: boolean;
  onClose: () => void;
}

export function HelpDrawer({ open, onClose }: HelpDrawerProps) {
  const { t } = useTranslation();
  const [activeSection, setActiveSection] = useState<string>('quickstart');
  const [searchQuery, setSearchQuery] = useState('');
  const [isMobile, setIsMobile] = useState(false);

  useEffect(() => {
    const check = () => setIsMobile(window.innerWidth < 640);
    check();
    window.addEventListener('resize', check);
    return () => window.removeEventListener('resize', check);
  }, []);

  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && open) onClose();
      if (e.ctrlKey && e.key === 'l') {
        e.preventDefault();
        // Language toggle handled by Layout
      }
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [open, onClose]);

  // Close drawer on route change
  useEffect(() => {
    const handlePopstate = () => onClose();
    window.addEventListener('popstate', handlePopstate);
    return () => window.removeEventListener('popstate', handlePopstate);
  }, [onClose]);

  const faqItems = [
    { q: t('help.faqConvertFail'), a: t('help.faqConvertFailAnswer') },
    { q: t('help.faqBlank'), a: t('help.faqBlankAnswer') },
    { q: t('help.faqUploadFail'), a: t('help.faqUploadFailAnswer') },
    { q: t('help.faqPdfFormat'), a: t('help.faqPdfFormatAnswer') },
  ];

  const shortcuts = [
    { keys: ['Ctrl', 'O'], label: t('help.shortcutSelectFile') },
    { keys: ['Ctrl', 'Enter'], label: t('help.shortcutConvert') },
    { keys: ['Ctrl', 'L'], label: t('help.shortcutLanguage') },
    { keys: ['Esc'], label: t('help.shortcutClose') },
  ];

  const checklistItems = [
    { id: 'upload', label: t('help.checklistUpload') },
    { id: 'convert', label: t('help.checklistConvert') },
    { id: 'download', label: t('help.checklistDownload') },
  ];

  const quickSteps = [
    { icon: FileUp, title: t('help.stepUpload'), desc: t('help.stepUploadDesc') },
    { icon: Settings, title: t('help.stepSettings'), desc: t('help.stepSettingsDesc') },
    { icon: Zap, title: t('help.stepConvert'), desc: t('help.stepConvertDesc') },
    { icon: Download, title: t('help.stepDownload'), desc: t('help.stepDownloadDesc') },
  ];

  const sections = [
    { id: 'quickstart', icon: Zap, label: t('help.sectionQuickStart') },
    { id: 'features', icon: Sparkles, label: t('help.sectionFeatures') },
    { id: 'faq', icon: MessageCircleQuestion, label: t('help.sectionFAQ') },
    { id: 'shortcuts', icon: Keyboard, label: t('help.sectionShortcuts') },
    { id: 'checklist', icon: CheckCircle, label: t('help.sectionChecklist') },
    { id: 'feedback', icon: BookOpen, label: t('help.sectionFeedback') },
  ];

  if (!open) return null;

  return (
    <>
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-black/20 backdrop-blur-sm z-40 animate-fade-in"
        onClick={onClose}
        aria-hidden="true"
      />

      {/* Drawer */}
      <aside
        className={`fixed z-50 bg-white dark:bg-gray-900 shadow-2xl border-l border-gray-200 dark:border-gray-800 flex flex-col ${
          isMobile
            ? 'inset-x-0 bottom-0 h-[85vh] rounded-t-2xl animate-slide-up'
            : 'right-0 top-0 h-screen w-[380px] animate-slide-right'
        }`}
        role="dialog"
        aria-modal="true"
        aria-label={t('help.title')}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-gray-100 dark:border-gray-800 shrink-0">
          <h2 className="text-sm font-bold text-gray-900 dark:text-gray-100 flex items-center gap-2">
            <BookOpen size={16} className="text-primary" />
            {t('help.title')}
          </h2>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800 text-gray-400 transition-colors"
            aria-label={t('common.close')}
          >
            <X size={16} />
          </button>
        </div>

        {/* Search */}
        <div className="px-4 py-3 border-b border-gray-100 dark:border-gray-800 shrink-0">
          <div className="relative">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={t('help.searchPlaceholder')}
              className="w-full pl-9 pr-3 py-2 rounded-xl bg-gray-50 dark:bg-gray-800 text-xs text-gray-900 dark:text-gray-100 placeholder:text-gray-400 outline-none border border-gray-100 dark:border-gray-700 focus:border-primary transition-colors"
              aria-label={t('help.searchPlaceholder')}
            />
          </div>
        </div>

        {/* Section Tabs */}
        <div className="flex overflow-x-auto gap-1 px-4 py-2 border-b border-gray-100 dark:border-gray-800 shrink-0 scrollbar-none">
          {sections.map((s) => (
            <button
              key={s.id}
              onClick={() => setActiveSection(s.id)}
              className={`flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-[11px] font-medium whitespace-nowrap transition-colors ${
                activeSection === s.id
                  ? 'bg-primary/10 text-primary'
                  : 'text-gray-500 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-800'
              }`}
            >
              <s.icon size={12} />
              {s.label}
            </button>
          ))}
        </div>

        {/* Content */}
        <div className="flex-1 overflow-auto px-4 py-4">
          {/* Quick Start */}
          {activeSection === 'quickstart' && (
            <div className="space-y-2">
              <h3 className="text-xs font-semibold text-gray-500 dark:text-gray-400 uppercase tracking-wider mb-3">
                {t('help.sectionQuickStart')}
              </h3>
              {quickSteps.map((step, i) => (
                <div
                  key={i}
                  className="flex items-start gap-3 p-3 rounded-xl border border-gray-100 dark:border-gray-800 hover:border-primary/30 hover:bg-primary/[0.02] transition-all duration-200"
                >
                  <div className="w-8 h-8 rounded-lg bg-primary/10 flex items-center justify-center shrink-0">
                    <step.icon size={16} className="text-primary" />
                  </div>
                  <div>
                    <p className="text-xs font-semibold text-gray-900 dark:text-gray-100">
                      Step {i + 1} — {step.title}
                    </p>
                    <p className="text-[11px] text-gray-500 dark:text-gray-400 mt-0.5">{step.desc}</p>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Features */}
          {activeSection === 'features' && (
            <div className="space-y-3">
              <h3 className="text-xs font-semibold text-gray-500 dark:text-gray-400 uppercase tracking-wider">
                {t('help.sectionFeatures')}
              </h3>
              <div className="flex flex-wrap gap-2">
                {['DOCX', 'PDF', 'XLSX', 'PPTX', 'TXT', 'MD', 'HTML', 'CSV', 'EPUB', 'ZIP', 'JPG', 'PNG', 'MP3'].map(
                  (fmt) => (
                    <span
                      key={fmt}
                      className="px-2 py-1 rounded-md text-[10px] font-semibold bg-primary/5 text-primary border border-primary/10"
                    >
                      {fmt}
                    </span>
                  )
                )}
              </div>
              <div className="space-y-1.5 mt-2">
                {[
                  { icon: Files, text: t('help.featureBatch') },
                  { icon: FileArchive, text: t('help.featureZip') },
                  { icon: Eye, text: t('help.featurePreview') },
                  { icon: Upload, text: t('help.featureDrag') },
                ].map(({ icon: Icon, text }, i) => (
                  <div key={i} className="flex items-center gap-2 py-1.5 px-3 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-800/50 text-xs text-gray-600 dark:text-gray-400">
                    <Icon size={14} className="text-primary" />
                    {text}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* FAQ */}
          {activeSection === 'faq' && (
            <div>
              <h3 className="text-xs font-semibold text-gray-500 dark:text-gray-400 uppercase tracking-wider mb-3">
                {t('help.sectionFAQ')}
              </h3>
              <FAQAccordion items={faqItems} filter={searchQuery} />
            </div>
          )}

          {/* Shortcuts */}
          {activeSection === 'shortcuts' && (
            <div>
              <h3 className="text-xs font-semibold text-gray-500 dark:text-gray-400 uppercase tracking-wider mb-3">
                {t('help.sectionShortcuts')}
              </h3>
              <ShortcutGuide shortcuts={shortcuts} />
            </div>
          )}

          {/* Checklist */}
          {activeSection === 'checklist' && (
            <div>
              <h3 className="text-xs font-semibold text-gray-500 dark:text-gray-400 uppercase tracking-wider mb-3">
                {t('help.sectionChecklist')}
              </h3>
              <HelpChecklist items={checklistItems} />
            </div>
          )}

          {/* Feedback */}
          {activeSection === 'feedback' && (
            <div>
              <h3 className="text-xs font-semibold text-gray-500 dark:text-gray-400 uppercase tracking-wider mb-3">
                {t('help.sectionFeedback')}
              </h3>
              <div className="space-y-3">
                <p className="text-xs text-gray-500 dark:text-gray-400">{t('help.feedbackDesc')}</p>
                <a
                  href="https://github.com/microsoft/markitdown/issues"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="block w-full text-center px-4 py-2.5 rounded-xl text-xs font-semibold bg-primary text-white hover:bg-primary-hover transition-colors"
                >
                  {t('help.sendFeedback')}
                </a>
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-4 py-3 border-t border-gray-100 dark:border-gray-800 text-center text-[10px] text-gray-400 shrink-0">
          MarkItDown Playground · v0.1.0
        </div>
      </aside>
    </>
  );
}
