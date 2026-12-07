import React, { useEffect, useRef, useState } from 'react';
import {
  BookOpen,
  Edit3,
  Eye,
  FileText,
  Link2,
  Plus,
  Search,
  Trash2,
  Upload,
} from 'lucide-react';
import type { Dictionary } from '../i18n';
import { transport, type SurfaceMode } from '../lib/transport';
import type {
  ArticleScreeningView,
  LibraryDeletePreview,
  LibraryFileRecord,
  LibraryItemRecord,
  LibraryQuotaInfo,
  ReviewSummary,
} from '../types/crivo';

interface LibraryViewProps {
  t: Dictionary;
  surfaceMode: SurfaceMode;
  onBack: () => void;
}

export const LibraryView: React.FC<LibraryViewProps> = ({
  t,
  surfaceMode,
  onBack,
}) => {
  const [quota, setQuota] = useState<LibraryQuotaInfo | null>(null);
  const [files, setFiles] = useState<LibraryFileRecord[]>([]);
  const [items, setItems] = useState<LibraryItemRecord[]>([]);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameInput, setRenameInput] = useState('');

  const [previewFile, setPreviewFile] = useState<LibraryFileRecord | null>(null);
  const [previewBlobUrl, setPreviewBlobUrl] = useState<string | null>(null);

  const [deletePreview, setDeletePreview] = useState<LibraryDeletePreview | null>(null);

  const [attachFile, setAttachFile] = useState<LibraryFileRecord | null>(null);
  const [reviews, setReviews] = useState<ReviewSummary[]>([]);
  const [selectedReviewId, setSelectedReviewId] = useState('');
  const [reviewArticles, setReviewArticles] = useState<ArticleScreeningView[]>([]);
  const [selectedArticleId, setSelectedArticleId] = useState('');

  const [showAddItem, setShowAddItem] = useState(false);
  const [itemTitle, setItemTitle] = useState('');
  const [itemAuthors, setItemAuthors] = useState('');
  const [itemYear, setItemYear] = useState('');
  const [itemDoi, setItemDoi] = useState('');
  const [itemNotes, setItemNotes] = useState('');

  const uploadInputRef = useRef<HTMLInputElement | null>(null);

  const loadLibrary = async (q = search) => {
    setLoading(true);
    setError(null);
    try {
      const [qInfo, fList, iList] = await Promise.all([
        transport.getLibraryQuota(),
        transport.listLibraryFiles(q, 200, 0),
        transport.listLibraryItems(q, 200, 0),
      ]);
      setQuota(qInfo);
      setFiles(fList);
      setItems(iList);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load library.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadLibrary('');
  }, []);

  useEffect(() => {
    let cancelled = false;
    let activeUrl: string | null = null;
    if (!previewFile || surfaceMode !== 'web') {
      setPreviewBlobUrl(null);
      return;
    }
    void (async () => {
      try {
        const url = await transport.fetchLibraryFileBlobUrl(previewFile.id);
        if (!url) return;
        if (cancelled) {
          URL.revokeObjectURL(url);
          return;
        }
        activeUrl = url;
        setPreviewBlobUrl(url);
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Failed to preview PDF.');
        }
      }
    })();
    return () => {
      cancelled = true;
      if (activeUrl) URL.revokeObjectURL(activeUrl);
    };
  }, [previewFile?.id, surfaceMode]);

  const handleUploadFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await transport.uploadLibraryFile(file);
      setQuota(res.quota);
      setNotice(
        res.deduplicated
          ? t.libDeduplicatedNotice
          : `${res.file.display_name} (${res.file.page_count}p)`
      );
      await loadLibrary();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed.');
    } finally {
      setBusy(false);
      if (uploadInputRef.current) uploadInputRef.current.value = '';
    }
  };

  const handleSaveRename = async (fileId: string) => {
    if (!renameInput.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await transport.renameLibraryFile(fileId, renameInput.trim());
      setRenamingId(null);
      await loadLibrary();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Rename failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleOpenDelete = async (fileId: string) => {
    setError(null);
    try {
      const prev = await transport.previewLibraryFileDeletion(fileId);
      if (prev.affected_links_count === 0) {
        await transport.deleteLibraryFile(fileId, false);
        await loadLibrary();
      } else {
        setDeletePreview(prev);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Delete failed.');
    }
  };

  const handleConfirmForceDelete = async () => {
    if (!deletePreview) return;
    setBusy(true);
    setError(null);
    try {
      await transport.deleteLibraryFile(deletePreview.file_id, true);
      setDeletePreview(null);
      await loadLibrary();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Delete failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleOpenAttach = async (file: LibraryFileRecord) => {
    setAttachFile(file);
    setError(null);
    try {
      const revs = await transport.listReviews('active');
      setReviews(revs);
      const firstId = revs[0]?.id ?? '';
      setSelectedReviewId(firstId);
      if (firstId) {
        const arts = await transport.queryWorkbench(firstId, { limit: 200 });
        setReviewArticles(arts);
        setSelectedArticleId(arts[0]?.article.id ?? '');
      } else {
        setReviewArticles([]);
        setSelectedArticleId('');
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load reviews.');
    }
  };

  const handleReviewChangeForAttach = async (revId: string) => {
    setSelectedReviewId(revId);
    if (!revId) {
      setReviewArticles([]);
      setSelectedArticleId('');
      return;
    }
    try {
      const arts = await transport.queryWorkbench(revId, { limit: 200 });
      setReviewArticles(arts);
      setSelectedArticleId(arts[0]?.article.id ?? '');
    } catch {
      setReviewArticles([]);
      setSelectedArticleId('');
    }
  };

  const handleConfirmAttach = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!attachFile || !selectedReviewId || !selectedArticleId) return;
    setBusy(true);
    setError(null);
    try {
      await transport.attachLibraryFile(
        attachFile.id,
        selectedReviewId,
        selectedArticleId
      );
      setAttachFile(null);
      await loadLibrary();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Attach failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleCreateItem = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!itemTitle.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await transport.createLibraryItem({
        title: itemTitle.trim(),
        authors: itemAuthors
          .split(';')
          .map((a) => a.trim())
          .filter(Boolean),
        year: itemYear.trim() ? Number(itemYear.trim()) : null,
        doi: itemDoi.trim() || null,
        notes: itemNotes.trim(),
      });
      setShowAddItem(false);
      setItemTitle('');
      setItemAuthors('');
      setItemYear('');
      setItemDoi('');
      setItemNotes('');
      await loadLibrary();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Create item failed.');
    } finally {
      setBusy(false);
    }
  };

  const formatMb = (bytes: number) => `${(bytes / (1024 * 1024)).toFixed(2)} MB`;

  return (
    <div className="max-w-6xl mx-auto px-4 py-6 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <BookOpen className="w-5 h-5 text-emerald-500" />
            <h2 className="text-2xl font-bold tracking-tight">{t.libTitle}</h2>
          </div>
          <p className="text-sm text-[var(--crivo-text-secondary)]">{t.libSubtitle}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onBack}
            className="rounded-lg border border-[var(--crivo-border)] px-3 py-2 text-xs font-medium hover:border-emerald-500 cursor-pointer"
          >
            {t.backToDashboard}
          </button>
          <input
            ref={uploadInputRef}
            type="file"
            accept=".pdf,application/pdf"
            onChange={handleUploadFile}
            className="hidden"
          />
          <button
            type="button"
            disabled={busy}
            onClick={() => uploadInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 hover:bg-teal-600 text-white px-4 py-2 text-xs font-semibold cursor-pointer"
          >
            <Upload className="w-4 h-4" />
            {t.libUploadBtn}
          </button>
        </div>
      </div>

      {quota && (
        <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-4 space-y-2 text-xs">
          <div className="flex items-center justify-between">
            <span className="font-semibold">{t.libQuotaLabel}</span>
            <span className="font-mono text-[var(--crivo-text-secondary)]">
              {formatMb(quota.used_bytes)} / {formatMb(quota.quota_bytes)} ({quota.percent_used}% ·{' '}
              {quota.file_count} files)
            </span>
          </div>
          <div className="h-2 w-full rounded-full bg-[var(--crivo-bg-primary)] overflow-hidden">
            <div
              className="h-full bg-emerald-500 transition-all"
              style={{ width: `${Math.min(100, quota.percent_used)}%` }}
            />
          </div>
        </div>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          void loadLibrary(search);
        }}
        className="relative max-w-md"
      >
        <Search className="w-3.5 h-3.5 absolute left-3 top-2.5 text-[var(--crivo-text-tertiary)]" />
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder={t.libSearchPlaceholder}
          className="w-full pl-9 pr-3 py-2 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] text-xs"
        />
      </form>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-500">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-500">
          {notice}
        </div>
      )}

      {/* Private PDF Files */}
      <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-3">
        <h3 className="font-semibold text-sm">{t.libFilesTitle}</h3>
        {loading ? (
          <p className="text-xs text-[var(--crivo-text-secondary)]">{t.loading}</p>
        ) : files.length === 0 ? (
          <p className="text-xs text-[var(--crivo-text-secondary)]">{t.libFilesEmpty}</p>
        ) : (
          <div className="space-y-3">
            {files.map((f) => (
              <div
                key={f.id}
                className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-3.5 space-y-2 text-xs"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0 flex-1 space-y-1">
                    {renamingId === f.id ? (
                      <div className="flex items-center gap-2">
                        <input
                          type="text"
                          value={renameInput}
                          onChange={(e) => setRenameInput(e.target.value)}
                          className="rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2 py-1 text-xs flex-1"
                        />
                        <button
                          type="button"
                          onClick={() => void handleSaveRename(f.id)}
                          className="rounded bg-emerald-600 text-white px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                        >
                          {t.save}
                        </button>
                        <button
                          type="button"
                          onClick={() => setRenamingId(null)}
                          className="rounded border border-[var(--crivo-border)] px-2 py-1 text-[11px] cursor-pointer"
                        >
                          {t.cancel}
                        </button>
                      </div>
                    ) : (
                      <div className="flex items-center gap-2 font-semibold">
                        <FileText className="w-4 h-4 text-emerald-500 shrink-0" />
                        <span className="truncate">{f.display_name}</span>
                      </div>
                    )}
                    <div className="text-[11px] font-mono text-[var(--crivo-text-tertiary)]">
                      {f.page_count}p · {(f.size_bytes / 1024).toFixed(1)} KB · SHA:{' '}
                      {f.sha256.slice(0, 12)}
                      {f.detected_doi ? ` · DOI: ${f.detected_doi}` : ''}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5">
                    {surfaceMode === 'web' && (
                      <button
                        type="button"
                        onClick={() => setPreviewFile(f)}
                        className="inline-flex items-center gap-1 rounded border border-[var(--crivo-border)] px-2 py-1 text-[11px] hover:border-emerald-500 cursor-pointer"
                      >
                        <Eye className="w-3 h-3" />
                        {t.libPreviewBtn}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => {
                        setRenamingId(f.id);
                        setRenameInput(f.display_name);
                      }}
                      className="inline-flex items-center gap-1 rounded border border-[var(--crivo-border)] px-2 py-1 text-[11px] hover:border-emerald-500 cursor-pointer"
                    >
                      <Edit3 className="w-3 h-3" />
                      {t.libRenameBtn}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleOpenAttach(f)}
                      className="inline-flex items-center gap-1 rounded bg-teal-700 hover:bg-teal-600 text-white px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                    >
                      <Link2 className="w-3 h-3" />
                      {t.libAttachBtn}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleOpenDelete(f.id)}
                      className="p-1 rounded border border-[var(--crivo-border)] text-rose-500 hover:bg-rose-500/10 cursor-pointer"
                      title={t.delete}
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>

                {f.links.length > 0 && (
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    {f.links.map((lk) => (
                      <span
                        key={lk.id}
                        className="rounded-full bg-emerald-500/15 text-emerald-500 px-2.5 py-0.5 text-[11px]"
                      >
                        {lk.review_title} → {lk.article_title}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Personal Bibliographic Items */}
      <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="font-semibold text-sm">{t.libItemsTitle}</h3>
          <button
            type="button"
            onClick={() => setShowAddItem((v) => !v)}
            className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-2.5 py-1 text-xs hover:border-emerald-500 cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            {t.libAddItemTitle}
          </button>
        </div>

        {showAddItem && (
          <form
            onSubmit={handleCreateItem}
            className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-3 grid grid-cols-1 md:grid-cols-2 gap-2 text-xs"
          >
            <input
              type="text"
              required
              value={itemTitle}
              onChange={(e) => setItemTitle(e.target.value)}
              placeholder={t.wbColTitle}
              className="rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2.5 py-1.5"
            />
            <input
              type="text"
              value={itemAuthors}
              onChange={(e) => setItemAuthors(e.target.value)}
              placeholder="Authors (Author A; Author B)"
              className="rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2.5 py-1.5"
            />
            <input
              type="number"
              value={itemYear}
              onChange={(e) => setItemYear(e.target.value)}
              placeholder={t.wbColYear}
              className="rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2.5 py-1.5"
            />
            <input
              type="text"
              value={itemDoi}
              onChange={(e) => setItemDoi(e.target.value)}
              placeholder="DOI (e.g. 10.1000/xyz)"
              className="rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2.5 py-1.5"
            />
            <input
              type="text"
              value={itemNotes}
              onChange={(e) => setItemNotes(e.target.value)}
              placeholder={t.wbNotesPlaceholder}
              className="md:col-span-2 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2.5 py-1.5"
            />
            <div className="md:col-span-2 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowAddItem(false)}
                className="rounded border border-[var(--crivo-border)] px-3 py-1 cursor-pointer"
              >
                {t.cancel}
              </button>
              <button
                type="submit"
                disabled={busy}
                className="rounded bg-emerald-600 text-white px-3 py-1 font-semibold cursor-pointer"
              >
                {t.save}
              </button>
            </div>
          </form>
        )}

        {items.length === 0 ? (
          <p className="text-xs text-[var(--crivo-text-secondary)]">{t.libItemsEmpty}</p>
        ) : (
          <div className="space-y-2">
            {items.map((it) => (
              <div
                key={it.id}
                className="flex items-center justify-between gap-2 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs"
              >
                <div className="min-w-0 flex-1 space-y-0.5">
                  <div className="font-medium truncate">{it.title}</div>
                  <div className="text-[11px] text-[var(--crivo-text-tertiary)] truncate">
                    {it.authors.join('; ')} {it.year ? `(${it.year})` : ''}{' '}
                    {it.doi ? `· ${it.doi}` : ''}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    void transport
                      .deleteLibraryItem(it.id)
                      .then(() => loadLibrary())
                      .catch((err) =>
                        setError(err instanceof Error ? err.message : 'Failed to delete item.')
                      );
                  }}
                  className="p-1 text-rose-500 hover:bg-rose-500/10 rounded cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Preview PDF Modal */}
      {previewFile && previewBlobUrl && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div className="w-full max-w-4xl h-[85vh] rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-4 flex flex-col gap-3">
            <div className="flex items-center justify-between text-xs">
              <span className="font-bold">{previewFile.display_name}</span>
              <button
                type="button"
                onClick={() => setPreviewFile(null)}
                className="rounded border border-[var(--crivo-border)] px-2.5 py-1 cursor-pointer"
              >
                {t.close}
              </button>
            </div>
            <iframe
              src={previewBlobUrl}
              title={previewFile.display_name}
              className="w-full flex-1 rounded border border-[var(--crivo-border)] bg-white"
            />
          </div>
        </div>
      )}

      {/* Delete Warning Modal */}
      {deletePreview && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
          <div className="w-full max-w-md rounded-xl border border-rose-500/40 bg-[var(--crivo-bg-secondary)] p-5 space-y-3 text-xs">
            <h3 className="text-sm font-bold text-rose-500">{deletePreview.display_name}</h3>
            <p className="text-[var(--crivo-text-secondary)]">{t.libDeleteWarning}</p>
            <ul className="space-y-1 max-h-40 overflow-y-auto">
              {deletePreview.affected_links.map((lk) => (
                <li key={lk.id} className="rounded bg-[var(--crivo-bg-primary)] px-2 py-1">
                  {lk.review_title} → {lk.article_title}
                </li>
              ))}
            </ul>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setDeletePreview(null)}
                className="rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 cursor-pointer"
              >
                {t.cancel}
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleConfirmForceDelete()}
                className="rounded-lg bg-rose-600 text-white px-3 py-1.5 font-semibold cursor-pointer"
              >
                {t.confirm}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Attach to Review Modal */}
      {attachFile && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
          <form
            onSubmit={handleConfirmAttach}
            className="w-full max-w-md rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-4 text-xs"
          >
            <h3 className="text-sm font-bold">{attachFile.display_name}</h3>
            <div className="space-y-1">
              <label className="block font-medium text-[var(--crivo-text-secondary)]">
                {t.libSelectReview}
              </label>
              <select
                required
                value={selectedReviewId}
                onChange={(e) => void handleReviewChangeForAttach(e.target.value)}
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2"
              >
                {reviews.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.title}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <label className="block font-medium text-[var(--crivo-text-secondary)]">
                {t.libSelectArticle}
              </label>
              <select
                required
                value={selectedArticleId}
                onChange={(e) => setSelectedArticleId(e.target.value)}
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2"
              >
                {reviewArticles.map((v) => (
                  <option key={v.article.id} value={v.article.id}>
                    {v.article.title}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setAttachFile(null)}
                className="rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 cursor-pointer"
              >
                {t.cancel}
              </button>
              <button
                type="submit"
                disabled={busy || !selectedArticleId}
                className="rounded-lg bg-teal-700 text-white px-3 py-1.5 font-semibold cursor-pointer"
              >
                {t.confirm}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
