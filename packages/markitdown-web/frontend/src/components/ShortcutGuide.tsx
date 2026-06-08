import { Command } from 'lucide-react';

interface Shortcut {
  keys: string[];
  label: string;
  global?: boolean;
}

interface ShortcutGuideProps {
  shortcuts: Shortcut[];
}

export function ShortcutGuide({ shortcuts }: ShortcutGuideProps) {
  return (
    <div className="space-y-2">
      {shortcuts.map((s, i) => (
        <div key={i} className="flex items-center justify-between py-1.5 px-3 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-800/50 transition-colors">
          <span className="text-xs text-gray-600 dark:text-gray-400">{s.label}</span>
          <div className="flex items-center gap-1">
            {s.global && <Command size={11} className="text-gray-400" />}
            {s.keys.map((k, j) => (
              <span key={j}>
                <kbd className="px-1.5 py-0.5 rounded text-[10px] font-mono font-medium bg-gray-100 dark:bg-gray-800 text-gray-600 dark:text-gray-300 border border-gray-200 dark:border-gray-700">
                  {k}
                </kbd>
                {j < s.keys.length - 1 && <span className="text-gray-400 mx-0.5 text-[10px]">+</span>}
              </span>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
