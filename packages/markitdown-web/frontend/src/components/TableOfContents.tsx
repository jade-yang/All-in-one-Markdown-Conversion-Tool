import { useMemo } from 'react';
import { List } from 'lucide-react';

interface TocItem {
  id: string;
  level: number;
  text: string;
}

interface Props {
  markdown: string;
}

export function TableOfContents({ markdown }: Props) {
  const items = useMemo<TocItem[]>(() => {
    if (!markdown) return [];
    const headings: TocItem[] = [];
    const lines = markdown.split('\n');
    for (const line of lines) {
      const match = line.match(/^(#{1,3})\s+(.+)/);
      if (match) {
        headings.push({
          id: `toc-${headings.length}`,
          level: match[1].length,
          text: match[2].replace(/[`*_~]/g, '').trim(),
        });
      }
    }
    return headings;
  }, [markdown]);

  if (items.length < 3) return null;

  return (
    <nav className="glass rounded-xl p-4 mb-4 animate-slide-down" aria-label="Table of contents">
      <div className="flex items-center gap-2 mb-3">
        <List size={15} className="text-primary" />
        <h3 className="text-xs font-semibold text-gray-900 dark:text-gray-100">Contents</h3>
        <span className="text-[10px] text-gray-400 ml-auto">{items.length} sections</span>
      </div>
      <ul className="space-y-0.5 max-h-48 overflow-auto">
        {items.map((item) => (
          <li key={item.id}>
            <a
              href={`#${item.id}`}
              className={`block text-[11px] text-gray-500 dark:text-gray-400 hover:text-primary dark:hover:text-primary truncate py-0.5 rounded transition-colors ${
                item.level === 1 ? 'font-medium' : item.level === 2 ? 'pl-3' : 'pl-6'
              }`}
            >
              {item.text}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}
