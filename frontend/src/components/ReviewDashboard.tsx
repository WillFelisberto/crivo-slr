import React, { useRef, useState } from 'react';
import {
  Archive,
  ArchiveRestore,
  Download,
  Eye,
  EyeOff,
  FileText,
  FolderOpen,
  Plus,
  RotateCcw,
  Trash2,
  Users,
} from 'lucide-react';
import type { Dictionary, Locale } from '../i18n';
import { transport, type SurfaceMode } from '../lib/transport';
import { hasReviewPermission } from '../types/crivo';
import type { ProtocolFramework, ReviewSummary } from '../types/crivo';
import { ReviewSetupWizard, loadWizardDraft } from './ReviewSetupWizard';

interface ReviewDashboardProps {
  t: Dictionary;
  locale: Locale;
  surfaceMode: SurfaceMode;
  reviews: ReviewSummary[];
  reviewFilter: 'active' | 'archived' | 'deleted';
  onFilterChange: (next: 'active' | 'archived' | 'deleted') => void;
  loading: boolean;
  onRefresh: () => Promise<void>;
  onSelectReview: (reviewId: string) => void;
}

export const ReviewDashboard: React.FC<ReviewDashboardProps> = ({
  t,
  locale,
  surfaceMode,
  reviews,
  reviewFilter,
  onFilterChange,
  loading,
  onRefresh,
  onSelectReview,
}) => {
  const [showCreate, setShowCreate] = useState(false);
  const [showWizard, setShowWizard] = useState(false);
  const [savedWizardDraft, setSavedWizardDraft] = useState(() => loadWizardDraft());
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
  const [permanentDeleteTarget, setPermanentDeleteTarget] = useState<ReviewSummary | null>(null);
  const [confirmTitleInput, setConfirmTitleInput] = useState('');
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

  const handleArchive = async (reviewId: string) => {
    setError(null);
    try {
      await transport.archiveReview(reviewId);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Archive failed.');
    }
  };

  const handleUnarchive = async (reviewId: string) => {
    setError(null);
    try {
      await transport.unarchiveReview(reviewId);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unarchive failed.');
    }
  };

  const handleSoftDelete = async (reviewId: string) => {
    setError(null);
    try {
      await transport.softDeleteReview(reviewId);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Move to trash failed.');
    }
  };

  const handleRestoreReview = async (reviewId: string) => {
    setError(null);
    try {
      await transport.restoreReview(reviewId);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Restore failed.');
    }
  };

  const handlePermanentDelete = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!permanentDeleteTarget) return;
    if (confirmTitleInput.trim() !== permanentDeleteTarget.title.trim()) {
      setError(t.dashPermanentDeleteMismatch);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await transport.deleteReview(permanentDeleteTarget.id, confirmTitleInput.trim());
      setPermanentDeleteTarget(null);
      setConfirmTitleInput('');
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Delete failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="max-w-6xl mx-auto px-4 py-6 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-2">
          <div>
            <h2 className="text-2xl font-bold tracking-tight">{t.dashTitle}</h2>
            <p className="text-sm text-[var(--crivo-text-secondary)]">{t.dashSubtitle}</p>
          </div>
          <div className="inline-flex rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-0.5 text-xs">
            {(
              [
                ['active', t.dashFilterActive],
                ['archived', t.dashFilterArchived],
                ['deleted', t.dashFilterDeleted],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => onFilterChange(key)}
                className={`px-3 py-1 rounded-md font-medium transition-colors cursor-pointer ${
                  reviewFilter === key
                    ? 'bg-teal-700 text-white dark:bg-teal-600'
                    : 'text-[var(--crivo-text-secondary)] hover:text-[var(--crivo-text-primary)]'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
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
          {savedWizardDraft && (
            <button
              type="button"
              onClick={() => setShowWizard(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/50 bg-amber-500/10 text-amber-500 px-3 py-2 text-xs font-semibold hover:bg-amber-500/20 cursor-pointer"
            >
              {t.wizardResumeDraft}
            </button>
          )}
          <button
            type="button"
            onClick={() => setShowWizard(true)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 hover:bg-teal-800 dark:bg-teal-600 dark:hover:bg-teal-500 text-white px-4 py-2 text-xs font-semibold transition-colors cursor-pointer"
          >
            <Plus className="w-4 h-4" />
            {t.dashNewReview}
          </button>
        </div>
      </div>

      {showWizard && (
        <ReviewSetupWizard
          t={t}
          locale={locale}
          initialDraft={savedWizardDraft}
          onClose={() => {
            setShowWizard(false);
            setSavedWizardDraft(loadWizardDraft());
          }}
          onCreated={async (created) => {
            setShowWizard(false);
            setSavedWizardDraft(null);
            await onRefresh();
            onSelectReview(created.id);
          }}
        />
      )}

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
                    </>
                  )}
                  {hasReviewPermission(rev.my_role, 'manage_review_lifecycle') && (
                    <>
                      {reviewFilter === 'active' && (
                        <>
                          <button
                            type="button"
                            onClick={() => void handleArchive(rev.id)}
                            title={t.dashArchive}
                            aria-label={t.dashArchive}
                            className="inline-flex items-center gap-1 rounded-md border border-[var(--crivo-border)] px-2 py-1 text-[11px] hover:border-amber-500 cursor-pointer"
                          >
                            <Archive className="w-3 h-3 text-amber-500" />
                            {t.dashArchive}
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleSoftDelete(rev.id)}
                            title={t.dashMoveToTrash}
                            aria-label={t.dashMoveToTrash}
                            className="p-1.5 rounded-md border border-[var(--crivo-border)] text-rose-500 hover:bg-rose-500/10 cursor-pointer"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </>
                      )}
                      {reviewFilter === 'archived' && (
                        <>
                          <button
                            type="button"
                            onClick={() => void handleUnarchive(rev.id)}
                            title={t.dashUnarchive}
                            className="inline-flex items-center gap-1 rounded-md border border-emerald-500/50 text-emerald-500 px-2 py-1 text-[11px] font-medium hover:bg-emerald-500/10 cursor-pointer"
                          >
                            <ArchiveRestore className="w-3 h-3" />
                            {t.dashUnarchive}
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleSoftDelete(rev.id)}
                            title={t.dashMoveToTrash}
                            className="p-1.5 rounded-md border border-[var(--crivo-border)] text-rose-500 hover:bg-rose-500/10 cursor-pointer"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </>
                      )}
                      {reviewFilter === 'deleted' && (
                        <>
                          <button
                            type="button"
                            onClick={() => void handleRestoreReview(rev.id)}
                            className="inline-flex items-center gap-1 rounded-md border border-emerald-500/50 text-emerald-500 px-2 py-1 text-[11px] font-medium hover:bg-emerald-500/10 cursor-pointer"
                          >
                            <RotateCcw className="w-3 h-3" />
                            {t.dashRestoreReview}
                          </button>
                          {hasReviewPermission(rev.my_role, 'delete_review') && (
                            <button
                              type="button"
                              onClick={() => {
                                setPermanentDeleteTarget(rev);
                                setConfirmTitleInput('');
                              }}
                              className="inline-flex items-center gap-1 rounded-md bg-rose-600 hover:bg-rose-500 text-white px-2 py-1 text-[11px] font-semibold cursor-pointer"
                            >
                              <Trash2 className="w-3 h-3" />
                              {t.dashPermanentDelete}
                            </button>
                          )}
                        </>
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

      {permanentDeleteTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
          <form
            onSubmit={handlePermanentDelete}
            className="w-full max-w-md rounded-xl border border-rose-500/40 bg-[var(--crivo-bg-secondary)] p-5 space-y-4 shadow-xl"
          >
            <h3 className="text-sm font-bold text-rose-500">{t.dashPermanentDelete}</h3>
            <p className="text-xs text-[var(--crivo-text-secondary)]">
              {t.dashPermanentDeleteHint}
            </p>
            {surfaceMode === 'web' && (
              <button
                type="button"
                onClick={() => handleBackupDownload(permanentDeleteTarget.id, 'zip')}
                className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/50 bg-emerald-500/10 text-emerald-500 px-3 py-1.5 text-xs font-medium cursor-pointer"
              >
                <Download className="w-3.5 h-3.5" />
                {t.dashBackupBeforeDelete}
              </button>
            )}
            <div className="space-y-1.5">
              <label className="block text-xs font-medium text-[var(--crivo-text-secondary)]">
                {t.dashPermanentDeletePrompt}{' '}
                <span className="font-bold text-[var(--crivo-text-primary)]">
                  {permanentDeleteTarget.title}
                </span>
              </label>
              <input
                type="text"
                required
                value={confirmTitleInput}
                onChange={(e) => setConfirmTitleInput(e.target.value)}
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs focus:outline-none focus:ring-2 focus:ring-rose-500"
              />
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => {
                  setPermanentDeleteTarget(null);
                  setConfirmTitleInput('');
                }}
                className="rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 text-xs cursor-pointer"
              >
                {t.cancel}
              </button>
              <button
                type="submit"
                disabled={
                  busy || confirmTitleInput.trim() !== permanentDeleteTarget.title.trim()
                }
                className="rounded-lg bg-rose-600 hover:bg-rose-500 disabled:opacity-40 text-white px-3 py-1.5 text-xs font-semibold cursor-pointer"
              >
                {t.dashPermanentDelete}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
