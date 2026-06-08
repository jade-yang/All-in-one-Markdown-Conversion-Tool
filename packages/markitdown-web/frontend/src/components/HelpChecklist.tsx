import { useState, useEffect } from 'react';
import { CheckCircle, Circle } from 'lucide-react';

const CHECKLIST_KEY = 'mid_checklist';

interface ChecklistItem {
  id: string;
  label: string;
}

interface Props {
  items: ChecklistItem[];
  onAllDone?: () => void;
}

export function HelpChecklist({ items, onAllDone }: Props) {
  const [checked, setChecked] = useState<Set<string>>(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(CHECKLIST_KEY) || '[]');
      return new Set(saved);
    } catch {
      return new Set();
    }
  });

  useEffect(() => {
    localStorage.setItem(CHECKLIST_KEY, JSON.stringify([...checked]));
    if (checked.size === items.length && onAllDone) {
      onAllDone();
    }
  }, [checked, items.length, onAllDone]);

  const toggle = (id: string) => {
    setChecked((prev) => {
      const next = new Set(prev);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  };

  const allDone = checked.size === items.length;

  return (
    <div className="space-y-1">
      {allDone && (
        <div className="text-center text-xs text-success font-medium py-1 mb-1 animate-fade-in">
          🎉 All steps completed!
        </div>
      )}
      {items.map((item) => {
        const done = checked.has(item.id);
        return (
          <button
            key={item.id}
            onClick={() => toggle(item.id)}
            className="w-full flex items-center gap-2 px-3 py-2 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-800/50 text-left text-xs transition-colors"
          >
            {done ? (
              <CheckCircle size={15} className="text-success shrink-0" />
            ) : (
              <Circle size={15} className="text-gray-300 dark:text-gray-600 shrink-0" />
            )}
            <span className={done ? 'text-gray-400 line-through' : 'text-gray-700 dark:text-gray-300'}>
              {item.label}
            </span>
          </button>
        );
      })}
    </div>
  );
}
