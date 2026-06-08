import { useState, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { FileUp, Eye, History, X, ChevronRight, Sparkles } from 'lucide-react';

const STORAGE_KEY = 'mid_onboarding_done';

export function Onboarding() {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState(0);
  const [dismissed, setDismissed] = useState(false);

  useEffect(() => {
    const done = localStorage.getItem(STORAGE_KEY);
    if (!done) {
      const timer = setTimeout(() => setOpen(true), 800);
      return () => clearTimeout(timer);
    }
  }, []);

  if (!open || dismissed) return null;

  const steps = [
    {
      icon: Sparkles,
      title: t('onboarding.welcome_title'),
      desc: t('onboarding.welcome_desc'),
      gradient: 'gradient-primary',
    },
    {
      icon: FileUp,
      title: t('onboarding.upload_title'),
      desc: t('onboarding.upload_desc'),
      gradient: 'gradient-warm',
    },
    {
      icon: Eye,
      title: t('onboarding.result_title'),
      desc: t('onboarding.result_desc'),
      gradient: 'gradient-cool',
    },
    {
      icon: History,
      title: t('onboarding.history_title'),
      desc: t('onboarding.history_desc'),
      gradient: 'gradient-emerald',
    },
  ];

  const currentStep = steps[step];

  const handleNext = () => {
    if (step < steps.length - 1) {
      setStep(step + 1);
    } else {
      handleFinish();
    }
  };

  const handleFinish = () => {
    localStorage.setItem(STORAGE_KEY, '1');
    setOpen(false);
  };

  const handleSkip = () => {
    localStorage.setItem(STORAGE_KEY, '1');
    setDismissed(true);
  };

  return (
    <div className="fixed inset-0 z-[100] flex items-end sm:items-center justify-center p-4" role="dialog" aria-modal="true" aria-label={t('onboarding.welcome_title')}>
      <div className="absolute inset-0 bg-black/40 backdrop-blur-sm animate-fade-in" onClick={handleSkip} />
      <div className="relative glass-strong rounded-2xl max-w-md w-full p-6 animate-float-up shadow-2xl">
        <button
          onClick={handleSkip}
          className="absolute top-3 right-3 p-1.5 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800 text-gray-400 transition-colors"
          aria-label={t('onboarding.skip')}
        >
          <X size={16} />
        </button>

        {/* Step icon */}
        <div className={`w-14 h-14 rounded-2xl ${currentStep.gradient} flex items-center justify-center mb-5 animate-scale-in`}>
          <currentStep.icon size={26} className="text-white" />
        </div>

        {/* Step title & desc */}
        <h2 className="text-lg font-bold text-gray-900 dark:text-gray-100 mb-2">
          {currentStep.title}
        </h2>
        <p className="text-sm text-gray-500 dark:text-gray-400 mb-6 leading-relaxed">
          {currentStep.desc}
        </p>

        {/* Progress dots */}
        <div className="flex items-center justify-center gap-1.5 mb-5">
          {steps.map((_, i) => (
            <div
              key={i}
              className={`w-2 h-2 rounded-full transition-all duration-300 ${
                i === step ? 'bg-primary w-6' : i < step ? 'bg-primary/30' : 'bg-gray-200 dark:bg-gray-700'
              }`}
            />
          ))}
        </div>

        {/* Actions */}
        <div className="flex items-center gap-3">
          <button
            onClick={handleSkip}
            className="flex-1 px-4 py-2.5 rounded-xl text-sm font-medium text-gray-500 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
          >
            {t('onboarding.skip')}
          </button>
          <button
            onClick={handleNext}
            className="flex-1 px-4 py-2.5 rounded-xl text-sm font-semibold btn-primary gradient-primary flex items-center justify-center gap-1.5"
          >
            {step < steps.length - 1 ? t('onboarding.next') : t('onboarding.start')}
            <ChevronRight size={15} />
          </button>
        </div>
      </div>
    </div>
  );
}
