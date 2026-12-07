import React, { useEffect, useRef, useState } from 'react';
import { BookOpen, Check, FileText, Search, Upload } from 'lucide-react';
import type { Dictionary } from '../i18n';
import { transport } from '../lib/transport';
import type { LibraryFileRecord } from '../types/crivo';

interface LibraryAttachModalProps {
  t: Dictionary;
  reviewId: string;
  articleId: string;
  onClose: () => void;
  onAttached: () => Promise<void> | void;
}

export const LibraryAttachModal: React.FC<LibraryAttachModalProps> = ({
  t,
  reviewId,
  articleId,
  onClose,
  onAttached,
}) => {
  const [files, setFiles] = useState<LibraryFileRecord[]>([]);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const uploadInputRef = useRef<HTMLInputElement | null>(null);

  const loadFiles = async (q = search) => {
    setLoading(true);
    setError(null);
    try {
      const list = await transport.listLibraryFiles(q, 100, 0);
      setFiles(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load library.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadFiles('');
  }, []);

  const handleAttach = async (fileId: string) => {
    setBusy(true);
    setError(null);
    try {
      await transport.attachLibraryFile(fileId, reviewId, articleId);
      await onAttached();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Attach failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleUploadAndAttach = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const uploaded = await transport.uploadLibraryFile(file);
      await transport.attachLibraryFile(uploaded.file.id, reviewId, articleId);
      await onAttached();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed.');
    } finally {
      setBusy(false);
      if (uploadInputRef.current) uploadInputRef.current.value = '';
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
      <div className="w-full max-w-xl rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-4 shadow-xl text-xs">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <BookOpen className="w-4 h-4 text-emerald-500" />
            <h3 className="text-sm font-bold">{t.libAttachModalTitle}</h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-xs text-[var(--crivo-text-tertiary)] hover:text-[var(--crivo-text-primary)] cursor-pointer"
          >
            {t.close}
          </button>
        </div>

        {error && (
          <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-rose-500">
            {error}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void loadFiles(search);
            }}
            className="relative flex-1 min-w-[200px]"
          >
            <Search className="w-3.5 h-3.5 absolute left-2.5 top-2.5 text-[var(--crivo-text-tertiary)]" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t.libSearchPlaceholder}
              className="w-full pl-8 pr-3 py-1.5 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] text-xs"
            />
          </form>

          <input
            ref={uploadInputRef}
            type="file"
            accept=".pdf,application/pdf"
            onChange={handleUploadAndAttach}
            className="hidden"
          />
          <button
            type="button"
            disabled={busy}
            onClick={() => uploadInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-3 py-1.5 font-semibold cursor-pointer"
          >
            <Upload className="w-3.5 h-3.5" />
            {t.libUploadBtn}
          </button>
        </div>

        {loading ? (
          <div className="py-8 text-center text-[var(--crivo-text-secondary)]">{t.loading}</div>
        ) : files.length === 0 ? (
          <div className="py-8 text-center text-[var(--crivo-text-secondary)]">
            {t.libFilesEmpty}
          </div>
        ) : (
          <div className="max-h-72 overflow-y-auto space-y-2 pr-1">
            {files.map((f) => (
              <div
                key={f.id}
                className="flex items-center justify-between gap-2 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2"
              >
                <div className="min-w-0 flex-1 space-y-0.5">
                  <div className="flex items-center gap-1.5 font-medium truncate">
                    <FileText className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                    <span className="truncate">{f.display_name}</span>
                  </div>
                  <div className="text-[11px] font-mono text-[var(--crivo-text-tertiary)] truncate">
                    {f.page_count}p · {(f.size_bytes / 1024).toFixed(1)} KB
                    {f.detected_doi ? ` · DOI: ${f.detected_doi}` : ''}
                  </div>
                </div>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleAttach(f.id)}
                  className="inline-flex items-center gap-1 rounded-md bg-teal-700 hover:bg-teal-600 text-white px-2.5 py-1 text-[11px] font-semibold cursor-pointer shrink-0"
                >
                  <Check className="w-3 h-3" />
                  {t.confirm}
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
