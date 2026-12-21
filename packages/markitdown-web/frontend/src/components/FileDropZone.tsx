import { useCallback } from 'react';
import { useDropzone } from 'react-dropzone';
import { useTranslation } from 'react-i18next';
import toast from 'react-hot-toast';
import { Upload, FileText, X, Files } from 'lucide-react';

const MAX_BATCH_FILES = 20;
const MAX_FILE_SIZE = 50 * 1024 * 1024;

// Mirrors backend ALLOWED_EXTENSIONS so unsupported files are rejected up front
// with a clear message instead of failing one-by-one during submission.
const ALLOWED_EXTENSIONS = new Set([
  '.pdf', '.docx', '.xlsx', '.xls', '.pptx', '.txt', '.md', '.json',
  '.jsonl', '.html', '.htm', '.csv', '.epub', '.ipynb', '.zip', '.msg',
  '.rss', '.jpg', '.jpeg', '.png', '.wav', '.mp3', '.m4a', '.mp4',
]);

function fileExtension(name: string): string {
  const index = name.lastIndexOf('.');
  return index >= 0 ? name.slice(index).toLowerCase() : '';
}

interface FileDropZoneProps {
  files: File[];
  onFilesSelect: (files: File[]) => void;
}

export function FileDropZone({ files, onFilesSelect }: FileDropZoneProps) {
  const { t } = useTranslation();

  const onDrop = useCallback(
    (accepted: File[]) => {
      if (accepted.length === 0) return;

      const valid: File[] = [];
      const invalidType: string[] = [];
      const tooLarge: string[] = [];

      for (const file of accepted) {
        if (!ALLOWED_EXTENSIONS.has(fileExtension(file.name))) {
          invalidType.push(file.name);
          continue;
        }
        if (file.size === 0) {
          invalidType.push(file.name);
          continue;
        }
        if (file.size > MAX_FILE_SIZE) {
          tooLarge.push(file.name);
          continue;
        }
        valid.push(file);
      }

      if (invalidType.length > 0) {
        toast.error(t('home.invalidFileType', { files: invalidType.join(', ') }));
      }
      if (tooLarge.length > 0) {
        toast.error(t('home.fileTooLarge', {
          files: tooLarge.join(', '),
          max: MAX_FILE_SIZE / (1024 * 1024),
        }));
      }
      if (valid.length === 0) return;

      let combined = [...files];
      for (const file of valid) {
        const duplicate = combined.some(
          (existing) => existing.name === file.name && existing.size === file.size
        );
        if (!duplicate && combined.length < MAX_BATCH_FILES) combined.push(file);
      }
      if (files.length + valid.length > MAX_BATCH_FILES) {
        toast.error(t('home.maxFiles', { count: MAX_BATCH_FILES }));
        combined = combined.slice(0, MAX_BATCH_FILES);
      }
      onFilesSelect(combined);
    },
    [files, onFilesSelect, t]
  );

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    multiple: true,
  });

  const formatSize = (bytes: number) => {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  };

  const getFormatStyle = (filename: string) => {
    const ext = filename.split('.').pop()?.toLowerCase();
    const map: Record<string, string> = {
      pdf: 'bg-red-50 text-red-600 dark:bg-red-900/30 dark:text-red-400',
      docx: 'bg-blue-50 text-blue-600 dark:bg-blue-900/30 dark:text-blue-400',
      xlsx: 'bg-green-50 text-green-600 dark:bg-green-900/30 dark:text-green-400',
      pptx: 'bg-orange-50 text-orange-600 dark:bg-orange-900/30 dark:text-orange-400',
      json: 'bg-amber-50 text-amber-600 dark:bg-amber-900/30 dark:text-amber-400',
      html: 'bg-teal-50 text-teal-600 dark:bg-teal-900/30 dark:text-teal-400',
      csv: 'bg-green-50 text-green-600 dark:bg-green-900/30 dark:text-green-400',
    };
    return map[ext || ''] || 'bg-gray-50 text-gray-600 dark:bg-gray-800 dark:text-gray-400';
  };

  if (files.length > 0) {
    return (
      <div className="space-y-3 animate-scale-in">
        {/* Multi-file header */}
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Files size={16} className="text-primary" />
            <span className="text-xs font-medium text-gray-500 dark:text-gray-400">
              {t('home.filesSelected', { count: files.length })}
            </span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="text-[10px] text-gray-400">{t('home.maxFiles', { count: MAX_BATCH_FILES })}</span>
            <button
              onClick={() => onFilesSelect([])}
              className="text-[11px] text-gray-400 hover:text-danger transition-colors"
            >
              {t('home.removeAll')}
            </button>
          </div>
        </div>

        {/* File list */}
        {files.map((f, i) => (
          <div key={`${f.name}-${i}`} className="border border-gray-200 dark:border-gray-700 rounded-xl p-3 flex items-center gap-3 bg-white/50 dark:bg-gray-900/50 hover:border-primary/30 transition-colors animate-float-up" style={{ animationDelay: `${i * 50}ms` }}>
            <div className={`w-9 h-9 rounded-lg flex items-center justify-center shrink-0 ${getFormatStyle(f.name)}`}>
              <FileText size={17} />
            </div>
            <div className="flex-1 min-w-0">
              <p className="text-xs font-medium text-gray-900 dark:text-gray-100 truncate">{f.name}</p>
              <p className="text-[10px] text-gray-400">{formatSize(f.size)}</p>
            </div>
            <button
              onClick={(e) => {
                e.stopPropagation();
                onFilesSelect(files.filter((_, j) => j !== i));
              }}
              className="p-1 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800 text-gray-400 hover:text-danger transition-colors"
              aria-label={`${t('home.remove')} ${f.name}`}
            >
              <X size={14} />
            </button>
          </div>
        ))}

        {/* Add more button */}
        <div
          {...getRootProps()}
          className="border-2 border-dashed border-gray-200 dark:border-gray-700 rounded-xl p-3 text-center cursor-pointer hover:border-primary/40 hover:bg-primary/[0.02] transition-all duration-200"
        >
          <input {...getInputProps()} />
          <p className="text-xs text-gray-400 dark:text-gray-500">{t('home.addMore')}</p>
        </div>
      </div>
    );
  }

  return (
    <div
      {...getRootProps()}
      className={`border-2 border-dashed rounded-xl p-10 text-center cursor-pointer transition-all duration-300 ${
        isDragActive
          ? 'border-primary bg-primary/[0.05] scale-[1.01] shadow-lg shadow-primary/10'
          : 'border-gray-200 dark:border-gray-700 hover:border-primary/40 hover:bg-primary/[0.02]'
      }`}
      role="button"
      aria-label={t('home.dropFile')}
    >
      <input {...getInputProps()} />
      <div className={`w-14 h-14 mx-auto mb-3 rounded-2xl bg-primary/10 flex items-center justify-center transition-all duration-300 ${isDragActive ? 'scale-110 bg-primary/20' : ''}`}>
        <Upload size={24} className="text-primary" />
      </div>
      <p className="text-sm font-medium text-gray-700 dark:text-gray-300">
        {isDragActive ? t('home.dropActive') : t('home.dropFile')}
      </p>
      <p className="text-xs text-gray-400 dark:text-gray-500 mt-2">
        {t('home.supportedFormats')}
      </p>
      {isDragActive && (
        <div className="mt-3 inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-primary/10 text-primary text-[11px] font-medium animate-fade-in">
          <Upload size={11} />
          {t('home.dropMultipleHint')}
        </div>
      )}
    </div>
  );
}
