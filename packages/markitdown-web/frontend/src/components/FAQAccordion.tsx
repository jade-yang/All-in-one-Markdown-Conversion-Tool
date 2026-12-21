import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronDown } from 'lucide-react';

interface FAQItem {
  q: string;
  a: string;
}

interface FAQAccordionProps {
  items: FAQItem[];
  filter?: string;
}

export function FAQAccordion({ items, filter = '' }: FAQAccordionProps) {
  const { t } = useTranslation();
  const [openIndex, setOpenIndex] = useState<number | null>(null);

  const filtered = filter
    ? items.filter(
        (item) =>
          item.q.toLowerCase().includes(filter.toLowerCase()) ||
          item.a.toLowerCase().includes(filter.toLowerCase())
      )
    : items;

  if (filtered.length === 0) {
    return (
      <p className="text-xs text-gray-400 text-center py-4">{t('help.noResults')}</p>
    );
  }

  return (
    <div className="space-y-1">
      {filtered.map((item, i) => (
        <div key={i} className="border border-gray-100 dark:border-gray-800 rounded-lg overflow-hidden">
          <button
            onClick={() => setOpenIndex(openIndex === i ? null : i)}
            className="w-full flex items-center justify-between px-3 py-2.5 text-left text-xs font-medium text-gray-700 dark:text-gray-300 hover:bg-gray-50 dark:hover:bg-gray-800/50 transition-colors"
          >
            <span className="pr-2">{item.q}</span>
            <ChevronDown
              size={14}
              className={`shrink-0 text-gray-400 transition-transform duration-200 ${
                openIndex === i ? 'rotate-180' : ''
              }`}
            />
          </button>
          {openIndex === i && (
            <div className="px-3 pb-3 text-[11px] text-gray-500 dark:text-gray-400 leading-relaxed animate-slide-down">
              {item.a}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
