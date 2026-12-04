import React, { useRef, useState } from 'react';
import {
  ArchiveRestore,
  Download,
  Eye,
  EyeOff,
  FileText,
  FolderOpen,
  Plus,
  Trash2,
  Users,
} from 'lucide-react';
import type { Dictionary } from '../i18n';
import { transport, type SurfaceMode } from '../lib/transport';
import type { ProtocolFramework, ReviewSummary } from '../types/crivo';

interface ReviewDashboardProps {
  t: Dictionary;
  surfaceMode: SurfaceMode;
  reviews: ReviewSummary[];
  loading: boolean;
  onRefresh: () => Promise<void>;
  onSelectReview: (reviewId: string) => void;
}

export const ReviewDashboard: React.FC<ReviewDashboardProps> = ({
  t,
  surfaceMode,
  reviews,
  loading,
  onRefresh,
  onSelectReview,
}) => {
  const [showCreate, setShowCreate] = useState(false);
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [framework, setFramework] = useState<ProtocolFramework>('PICO');
  const [quorum, setQuorum] = useState(2);
  const [blindMode, setBlindMode] = useState(true);
  const [attachAgent, setAttachAgent] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const [restoreTitle, setRestoreTitle] = useState('');
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const restoreInputRef = useRef<HTMLInputElement | null>(null);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const created = await transport.createReview({
        title,
        description,
        framework,
        blind_mode: blindMode,
        required_reviewers: quorum,
        attach_agent: attachAgent,
      });
      setShowCreate(false);
      setTitle('');
      setDescription('');
      await onRefresh();
      onSelectReview(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create review.');
    } finally {
      setBusy(false);
    }
  };

  const handleBackupDownload = async (
    reviewId: string,
    format: 'zip' | 'json'
  ) => {
    setError(null);
    try {
      const blob = await transport.downloadBackupBlob(reviewId, format);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download =
        format === 'zip'
          ? `crivo_backup_${reviewId}.zip`
          : `crivo_backup_${reviewId}.crivo.json`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Backup download failed.');
    }
  };

  const handleRestoreFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setError(null);
    setStatusMsg(null);
    try {
      const summary = await transport.restoreBackupFile(file, restoreTitle);
      setRestoreTitle('');
      setStatusMsg(
        `Restored "${summary.title}" (${summary.articles_restored} articles, ${summary.pdfs_restored} PDFs).`
      );
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Backup restore failed.');
    } finally {
      setBusy(false);
      if (restoreInputRef.current) restoreInputRef.current.value = '';
    }
  };

  const handleDelete = async (reviewId: string) => {
    setConfirmDeleteId(null);
    setError(null);
    try {
      await transport.deleteReview(reviewId);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Delete failed.');
    }
  };

  return (
    <div className="max-w-6xl mx-auto px-4 py-6 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight">{t.dashTitle}</h2>
          <p className="text-sm text-[var(--crivo-text-secondary)]">{t.dashSubtitle}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {surfaceMode === 'web' && (
            <>
              <input
                type="text"
                value={restoreTitle}
                onChange={(e) => setRestoreTitle(e.target.value)}
                placeholder={t.dashRestoreTitleOverride}
                className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-3 py-2 text-xs w-64 sm:w-72 focus:outline-none focus:ring-2 focus:ring-emerald-500"
              />
              <input
                ref={restoreInputRef}
                type="file"
                accept=".zip,.json,.crivo.json"
                onChange={handleRestoreFile}
                className="hidden"
              />
              <button
                type="button"
                disabled={busy}
                onClick={() => restoreInputRef.current?.click()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-3 py-2 text-xs font-medium hover:border-emerald-500 transition-colors cursor-pointer"
              >
                <ArchiveRestore className="w-4 h-4 text-emerald-500" />
                {t.dashRestoreBackup}
              </button>
            </>
          )}
          <button
            type="button"
            onClick={() => setShowCreate(true)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 hover:bg-teal-800 dark:bg-teal-600 dark:hover:bg-teal-500 text-white px-4 py-2 text-xs font-semibold transition-colors cursor-pointer"
          >
            <Plus className="w-4 h-4" />
            {t.dashNewReview}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-500">
          {error}
        </div>
      )}
      {statusMsg && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-500">
          {statusMsg}
        </div>
      )}

      {showCreate && (
        <form
          onSubmit={handleCreate}
          className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-4 shadow-sm"
        >
          <div className="flex items-center justify-between">
            <h3 className="font-semibold text-sm">{t.createTitle}</h3>
            <button
              type="button"
              onClick={() => setShowCreate(false)}
              className="text-xs text-[var(--crivo-text-tertiary)] hover:text-[var(--crivo-text-primary)] cursor-pointer"
            >
              {t.cancel}
            </button>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-medium text-[var(--crivo-text-secondary)] mb-1">
                {t.createFieldTitle}
              </label>
              <input
                type="text"
                required
                minLength={2}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-[var(--crivo-text-secondary)] mb-1">
                  {t.createFieldFramework}
                </label>
                <select
                  value={framework}
                  onChange={(e) => setFramework(e.target.value as ProtocolFramework)}
                  className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-sm"
                >
                  <option value="PICO">PICO (Health)</option>
                  <option value="PICOC">PICOC (Kitchenham SE)</option>
                  <option value="PECO">PECO (Exposure)</option>
                  <option value="SPIDER">SPIDER (Qualitative)</option>
                  <option value="FREE">FREE (Scoping)</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-[var(--crivo-text-secondary)] mb-1">
                  {t.createFieldQuorum}
                </label>
                <input
                  type="number"
                  min={1}
                  max={20}
                  value={quorum}
                  onChange={(e) => setQuorum(Number(e.target.value) || 2)}
                  className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-sm"
                />
              </div>
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-[var(--crivo-text-secondary)] mb-1">
              {t.createFieldDesc}
            </label>
            <textarea
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-sm"
            />
          </div>

          <div className="flex flex-wrap gap-6 text-xs">
            <label className="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={blindMode}
                onChange={(e) => setBlindMode(e.target.checked)}
                className="rounded accent-emerald-600"
              />
              {t.createFieldBlind}
            </label>
            <label className="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={attachAgent}
                onChange={(e) => setAttachAgent(e.target.checked)}
                className="rounded accent-emerald-600"
              />
              {t.createFieldAgent}
            </label>
          </div>

          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowCreate(false)}
              className="rounded-lg border border-[var(--crivo-border)] px-4 py-2 text-xs font-medium cursor-pointer"
            >
              {t.cancel}
            </button>
            <button
              type="submit"
              disabled={busy}
              className="rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-4 py-2 text-xs font-semibold cursor-pointer"
            >
              {busy ? t.loading : t.save}
            </button>
          </div>
        </form>
      )}

      {loading ? (
        <div className="py-12 text-center text-sm text-[var(--crivo-text-secondary)]">
          {t.loading}
        </div>
      ) : reviews.length === 0 ? (
        <div className="rounded-xl border border-dashed border-[var(--crivo-border)] p-12 text-center text-sm text-[var(--crivo-text-secondary)]">
          {t.dashEmpty}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {reviews.map((rev) => (
            <div
              key={rev.id}
              className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 flex flex-col justify-between gap-4 hover:border-emerald-500/60 transition-colors"
            >
              <div className="space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <h3 className="font-semibold text-base leading-snug">{rev.title}</h3>
                  <span className="shrink-0 rounded-md bg-emerald-500/15 text-emerald-500 px-2 py-0.5 text-[11px] font-semibold">
                    {rev.framework}
                  </span>
                </div>
                {rev.description && (
                  <p className="text-xs text-[var(--crivo-text-secondary)] line-clamp-2">
                    {rev.description}
                  </p>
                )}

                <div className="flex flex-wrap items-center gap-3 pt-1 text-xs text-[var(--crivo-text-tertiary)]">
                  <span className="inline-flex items-center gap-1">
                    <FileText className="w-3.5 h-3.5" />
                    {rev.total_articles} {t.dashArticles}
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <Users className="w-3.5 h-3.5" />
                    {rev.member_count} {t.dashMembers}
                  </span>
                  <span
                    className={`inline-flex items-center gap-1 font-medium ${
                      rev.blind_mode ? 'text-amber-500' : 'text-emerald-500'
                    }`}
                  >
                    {rev.blind_mode ? (
                      <EyeOff className="w-3.5 h-3.5" />
                    ) : (
                      <Eye className="w-3.5 h-3.5" />
                    )}
                    {rev.blind_mode ? t.dashBlindOn : t.dashBlindOff}
                  </span>
                  <span>
                    {t.dashQuorum}: {rev.required_reviewers}
                  </span>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-[var(--crivo-border)]">
                <div className="flex items-center gap-1.5">
                  {surfaceMode === 'web' && (
                    <>
                      <button
                        type="button"
                        onClick={() => handleBackupDownload(rev.id, 'zip')}
                        title={t.dashBackupZip}
                        aria-label={t.dashBackupZip}
                        className="inline-flex items-center gap-1 rounded-md border border-[var(--crivo-border)] px-2 py-1 text-[11px] hover:border-emerald-500 cursor-pointer"
                      >
                        <Download className="w-3 h-3" />
                        .ZIP
                      </button>
                      <button
                        type="button"
                        onClick={() => handleBackupDownload(rev.id, 'json')}
                        title={t.dashBackupJson}
                        aria-label={t.dashBackupJson}
                        className="inline-flex items-center gap-1 rounded-md border border-[var(--crivo-border)] px-2 py-1 text-[11px] hover:border-emerald-500 cursor-pointer"
                      >
                        <Download className="w-3 h-3" />
                        .JSON
                      </button>
                      {rev.my_role === 'owner' && (
                        confirmDeleteId === rev.id ? (
                          <div className="inline-flex items-center gap-1">
                            <button
                              type="button"
                              onClick={() => void handleDelete(rev.id)}
                              className="rounded-md bg-rose-600 hover:bg-rose-500 text-white px-2 py-1 text-[11px] font-semibold cursor-pointer"
                            >
                              {t.confirm}
                            </button>
                            <button
                              type="button"
                              onClick={() => setConfirmDeleteId(null)}
                              className="rounded-md border border-[var(--crivo-border)] px-2 py-1 text-[11px] cursor-pointer"
                            >
                              {t.cancel}
                            </button>
                          </div>
                        ) : (
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteId(rev.id)}
                            title={t.delete}
                            aria-label={t.delete}
                            className="p-1.5 rounded-md border border-[var(--crivo-border)] text-rose-500 hover:bg-rose-500/10 cursor-pointer"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )
                      )}
                    </>
                  )}
                </div>

                <button
                  type="button"
                  onClick={() => onSelectReview(rev.id)}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 hover:bg-teal-800 dark:bg-teal-600 dark:hover:bg-teal-500 text-white px-3.5 py-1.5 text-xs font-semibold cursor-pointer"
                >
                  <FolderOpen className="w-3.5 h-3.5" />
                  {t.dashOpenReview}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
