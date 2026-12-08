import React, { useEffect, useState } from 'react';
import {
  BookOpen,
  CheckCircle2,
  FileText,
  GitMerge,
  Network,
  RotateCcw,
  Sparkles,
  Trash2,
  Upload,
  XCircle,
} from 'lucide-react';
import type { Dictionary } from '../i18n';
import { transport } from '../lib/transport';
import { BackgroundJobsPanel } from './BackgroundJobsPanel';
import { hasReviewPermission } from '../types/crivo';
import type {
  AttachmentType,
  BatchDeletionImpact,
  DuplicatePairItem,
  DuplicateResolutionHistoryItem,
  PdfReferenceArticleDraft,
  PdfReferenceSuggestion,
  ReviewDetail,
  SearchBatchInfo,
  SnowballDirection,
  SnowballReport,
} from '../types/crivo';

interface ImportDedupTabProps {
  t: Dictionary;
  review: ReviewDetail;
  onReviewChanged: () => Promise<void>;
}

export const ImportDedupTab: React.FC<ImportDedupTabProps> = ({
  t,
  review,
  onReviewChanged,
}) => {
  const canImport = hasReviewPermission(review.my_role, 'import_and_curate');

  const isMcpMode = transport.getMode() === 'mcp';
  const [importMode, setImportMode] = useState<'file' | 'paste' | 'path'>(() =>
    transport.getMode() === 'mcp' ? 'path' : 'file'
  );
  const [file, setFile] = useState<File | null>(null);
  const [pasteContent, setPasteContent] = useState('');
  const [pasteFormat, setPasteFormat] = useState('.ris');
  const [localPath, setLocalPath] = useState('');
  const [sourceName, setSourceName] = useState('PubMed');
  const [searchQuery, setSearchQuery] = useState('');
  const [autoResolveOnImport, setAutoResolveOnImport] = useState(false);

  const [batches, setBatches] = useState<SearchBatchInfo[]>([]);
  const [showDeletedBatches, setShowDeletedBatches] = useState(false);
  const [impactPreview, setImpactPreview] = useState<BatchDeletionImpact | null>(null);
  const [candidates, setCandidates] = useState<DuplicatePairItem[]>([]);
  const [dupHistory, setDupHistory] = useState<DuplicateResolutionHistoryItem[]>([]);

  const [sbDirection, setSbDirection] = useState<SnowballDirection>('both');
  const [sbReport, setSbReport] = useState<SnowballReport | null>(null);

  const [pdfRefFile, setPdfRefFile] = useState<File | null>(null);
  const [pdfSuggestion, setPdfSuggestion] = useState<PdfReferenceSuggestion | null>(null);
  const [pdfDraft, setPdfDraft] = useState<PdfReferenceArticleDraft | null>(null);
  const [pdfDraftAuthors, setPdfDraftAuthors] = useState('');
  const [pdfAttachType, setPdfAttachType] = useState<AttachmentType>('published');

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadData = async () => {
    try {
      const [b, c, h] = await Promise.all([
        transport.listBatches(review.id, showDeletedBatches),
        transport.listDuplicateCandidates(review.id),
        transport.listDuplicateHistory(review.id, 50),
      ]);
      setBatches(b);
      setCandidates(c);
      setDupHistory(h);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load batches/duplicates.');
    }
  };

  useEffect(() => {
    void loadData();
  }, [review.id, showDeletedBatches]);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (importMode === 'file' && !file) return;
    if (importMode === 'paste' && !pasteContent.trim()) return;
    if (importMode === 'path' && !localPath.trim()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res =
        importMode === 'path'
          ? await transport.importReferencePath(
              review.id,
              localPath.trim(),
              sourceName,
              searchQuery,
              autoResolveOnImport
            )
          : importMode === 'paste'
            ? await transport.importReferenceContent(
                review.id,
                pasteContent,
                `pasted${pasteFormat}`,
                sourceName,
                searchQuery,
                autoResolveOnImport
              )
            : await transport.importReferenceFile(
                review.id,
                file!,
                sourceName,
                searchQuery,
                autoResolveOnImport
              );
      setNotice(
        `${t.impSuccess} (+${res.imported_count} records, ${
          res.deduplication?.pending_duplicates_count ?? 0
        } pending duplicates)`
      );
      setFile(null);
      setPasteContent('');
      setLocalPath('');
      await loadData();
      await onReviewChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Import failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleRunSnowball = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const rep = await transport.runSnowballing(review.id, sbDirection);
      setSbReport(rep);
      await loadData();
      await onReviewChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Snowballing failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleDedup = async (autoResolve: boolean) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const rep = await transport.runDeduplication(review.id, autoResolve);
      setNotice(
        `Scanned ${rep.total_scanned}: ${rep.auto_resolved_count} auto-resolved, ${rep.pending_duplicates_count} pending manual review.`
      );
      await loadData();
      await onReviewChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Deduplication failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleResolvePair = async (
    pair: DuplicatePairItem,
    action: 'confirm_duplicate' | 'not_duplicate',
    keepArticleId?: string
  ) => {
    setError(null);
    try {
      await transport.resolveDuplicatePair(
        review.id,
        pair.duplicate.id,
        action,
        keepArticleId
      );
      await loadData();
      await onReviewChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Resolution failed.');
    }
  };

  const handleOpenBatchDeletePreview = async (batchId: string) => {
    setError(null);
    try {
      const preview = await transport.previewBatchDeletion(review.id, batchId);
      setImpactPreview(preview);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Preview failed.');
    }
  };

  const handleConfirmDeleteBatch = async () => {
    if (!impactPreview) return;
    setBusy(true);
    setError(null);
    try {
      const res = await transport.deleteBatch(review.id, impactPreview.batch_id);
      setImpactPreview(null);
      setNotice(
        `${res.batch.source_name}: ${res.affected_articles_count} moved to Trash, ${res.shared_preserved_count} shared preserved.`
      );
      await loadData();
      await onReviewChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Delete batch failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleRestoreBatch = async (batchId: string) => {
    setBusy(true);
    setError(null);
    try {
      await transport.restoreBatch(review.id, batchId);
      await loadData();
      await onReviewChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Restore batch failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleRestoreDuplicate = async (discardedId: string) => {
    setBusy(true);
    setError(null);
    try {
      await transport.restoreDuplicate(review.id, discardedId, 'independent');
      await loadData();
      await onReviewChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Restore duplicate failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleBulkAttachFromLibrary = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const rep = await transport.bulkAttachLibraryFiles(review.id);
      setNotice(
        `${t.libBulkAttachBtn}: ${rep.matched_count} matched, ${rep.unmatched_count} unmatched (checked ${rep.total_files_checked}).`
      );
      await loadData();
      await onReviewChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Bulk attach failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleInspectPdfAsReference = async () => {
    if (!pdfRefFile) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const sug = await transport.inspectPdfAsReference(review.id, pdfRefFile);
      setPdfSuggestion(sug);
      setPdfDraft({ ...sug.suggested_article });
      setPdfDraftAuthors((sug.suggested_article.authors || []).join('; '));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'PDF inspection failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmPdfAsReference = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pdfSuggestion || !pdfDraft) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const authors = pdfDraftAuthors
        .split(';')
        .map((a) => a.trim())
        .filter(Boolean);
      const res = await transport.confirmPdfAsReference(review.id, {
        staging_id: pdfSuggestion.staging_id,
        confirm: true,
        article: { ...pdfDraft, authors },
        attachment_type: pdfAttachType,
      });
      setNotice(`Imported reference "${res.article.title}" with attached PDF.`);
      setPdfSuggestion(null);
      setPdfDraft(null);
      setPdfRefFile(null);
      await loadData();
      await onReviewChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'PDF reference import failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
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

      {/* Multi-format Upload + Snowballing */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <form
          onSubmit={handleUpload}
          className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Upload className="w-4 h-4 text-emerald-500" />
              <h3 className="font-semibold text-sm">{t.impTitle}</h3>
            </div>
            <div className="flex gap-1 text-[11px]">
              {isMcpMode && (
                <button
                  type="button"
                  onClick={() => setImportMode('path')}
                  className={`px-2.5 py-1 rounded-md border font-semibold cursor-pointer ${
                    importMode === 'path'
                      ? 'border-emerald-500 bg-emerald-500/15 text-emerald-500'
                      : 'border-[var(--crivo-border)]'
                  }`}
                >
                  {t.impModePath}
                </button>
              )}
              <button
                type="button"
                onClick={() => setImportMode('paste')}
                className={`px-2.5 py-1 rounded-md border font-semibold cursor-pointer ${
                  importMode === 'paste'
                    ? 'border-emerald-500 bg-emerald-500/15 text-emerald-500'
                    : 'border-[var(--crivo-border)]'
                }`}
              >
                {t.impModePaste}
              </button>
              <button
                type="button"
                onClick={() => setImportMode('file')}
                className={`px-2.5 py-1 rounded-md border font-semibold cursor-pointer ${
                  importMode === 'file'
                    ? 'border-emerald-500 bg-emerald-500/15 text-emerald-500'
                    : 'border-[var(--crivo-border)]'
                }`}
              >
                {t.impModeFile}
              </button>
            </div>
          </div>

          {importMode === 'file' && (
            <div>
              <label className="block text-xs font-medium text-[var(--crivo-text-secondary)] mb-1">
                {t.impFileLabel}
              </label>
              <input
                type="file"
                disabled={!canImport}
                accept=".ris,.bib,.bibtex,.enw,.ciw,.nbib,.medline,.csv,.tsv,.xml"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                className="w-full text-xs file:mr-3 file:rounded-lg file:border-0 file:bg-emerald-600 file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-white hover:file:bg-emerald-500"
              />
            </div>
          )}

          {importMode === 'path' && (
            <div>
              <label className="block text-xs font-medium text-[var(--crivo-text-secondary)] mb-1">
                {t.impFileLabel}
              </label>
              <input
                type="text"
                disabled={!canImport}
                value={localPath}
                onChange={(e) => setLocalPath(e.target.value)}
                placeholder={t.impPathPlaceholder}
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs font-mono"
              />
            </div>
          )}

          {importMode === 'paste' && (
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2">
                <label className="text-xs font-medium text-[var(--crivo-text-secondary)]">
                  {t.impFileLabel}
                </label>
                <select
                  value={pasteFormat}
                  onChange={(e) => setPasteFormat(e.target.value)}
                  className="rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2 py-1 text-xs font-mono"
                >
                  <option value=".ris">.ris</option>
                  <option value=".bib">.bib</option>
                  <option value=".csv">.csv</option>
                  <option value=".enw">.enw</option>
                  <option value=".nbib">.nbib</option>
                  <option value=".xml">.xml</option>
                </select>
              </div>
              <textarea
                rows={4}
                disabled={!canImport}
                value={pasteContent}
                onChange={(e) => setPasteContent(e.target.value)}
                placeholder={t.impPastePlaceholder}
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs font-mono"
              />
            </div>
          )}

          <div>
            <label className="block text-xs font-medium text-[var(--crivo-text-secondary)] mb-1">
              {t.impSourceLabel}
            </label>
            <input
              type="text"
              required
              disabled={!canImport}
              value={sourceName}
              onChange={(e) => setSourceName(e.target.value)}
              className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-[var(--crivo-text-secondary)] mb-1">
              {t.impQueryLabel}
            </label>
            <textarea
              rows={2}
              disabled={!canImport}
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder='TITLE-ABS-KEY("systematic review" AND "LLM")'
              className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs font-mono"
            />
          </div>

          <label className="inline-flex items-center gap-2 text-xs cursor-pointer">
            <input
              type="checkbox"
              disabled={!canImport}
              checked={autoResolveOnImport}
              onChange={(e) => setAutoResolveOnImport(e.target.checked)}
              className="accent-emerald-600"
            />
            {t.impAutoResolveCheck}
          </label>

          <button
            type="submit"
            disabled={
              !canImport ||
              busy ||
              (importMode === 'file' && !file) ||
              (importMode === 'paste' && !pasteContent.trim()) ||
              (importMode === 'path' && !localPath.trim())
            }
            className="w-full rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white py-2 text-xs font-semibold cursor-pointer"
          >
            {busy ? t.loading : t.impUploadBtn}
          </button>
        </form>

        {/* OpenAlex Snowballing */}
        <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 flex flex-col justify-between gap-4">
          <div className="space-y-3">
            <div className="flex items-center gap-2">
              <Network className="w-4 h-4 text-emerald-500" />
              <h3 className="font-semibold text-sm">{t.impSnowballTitle}</h3>
            </div>
            <p className="text-xs text-[var(--crivo-text-secondary)]">
              {t.impSnowballDesc}
            </p>

            <div>
              <label className="block text-xs font-medium text-[var(--crivo-text-secondary)] mb-1">
                {t.impSnowballDir}
              </label>
              <select
                disabled={!canImport}
                value={sbDirection}
                onChange={(e) => setSbDirection(e.target.value as SnowballDirection)}
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs"
              >
                <option value="both">{t.impSnowballBoth}</option>
                <option value="backward">{t.impSnowballBackward}</option>
                <option value="forward">{t.impSnowballForward}</option>
              </select>
            </div>

            {sbReport && (
              <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-500">
                {sbReport.imported_count} {t.impSnowballResult} (seeds resolved:{' '}
                {sbReport.seeds_resolved_in_openalex}/{sbReport.seed_articles_count})
              </div>
            )}
          </div>

          <button
            type="button"
            disabled={!canImport || busy}
            onClick={() => void handleRunSnowball()}
            className="w-full inline-flex items-center justify-center gap-2 rounded-lg border border-emerald-500/50 bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-500 py-2 text-xs font-semibold cursor-pointer disabled:opacity-50"
          >
            <Network className="w-3.5 h-3.5" />
            {t.impSnowballRun}
          </button>
        </div>
      </div>

      {/* Import PDF as New Reference (with DOI lookup + Human Confirmation) */}
      <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-3">
        <div className="flex items-center gap-2">
          <FileText className="w-4 h-4 text-emerald-500" />
          <h3 className="font-semibold text-sm">{t.pdfRefTitle}</h3>
        </div>
        <p className="text-xs text-[var(--crivo-text-secondary)]">{t.pdfRefDesc}</p>

        <div className="flex flex-wrap items-center gap-2">
          <input
            type="file"
            accept="application/pdf,.pdf"
            disabled={!canImport || busy}
            onChange={(e) => {
              setPdfRefFile(e.target.files?.[0] ?? null);
              setPdfSuggestion(null);
              setPdfDraft(null);
            }}
            className="flex-1 min-w-[200px] text-xs file:mr-3 file:rounded-lg file:border-0 file:bg-emerald-600 file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-white hover:file:bg-emerald-500"
          />
          <button
            type="button"
            disabled={!canImport || !pdfRefFile || busy}
            onClick={() => void handleInspectPdfAsReference()}
            className="rounded-lg bg-teal-700 hover:bg-teal-600 disabled:opacity-50 text-white px-3.5 py-2 text-xs font-semibold cursor-pointer"
          >
            {t.pdfRefInspectBtn}
          </button>
        </div>

        {pdfSuggestion && pdfDraft && (
          <form
            onSubmit={handleConfirmPdfAsReference}
            className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-4 space-y-3 text-xs"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-emerald-500">
                {pdfSuggestion.status === 'ready_for_confirmation'
                  ? t.pdfRefStatusReady
                  : pdfSuggestion.status === 'missing_doi'
                  ? t.pdfRefStatusMissingDoi
                  : pdfSuggestion.status === 'ambiguous_doi'
                  ? t.pdfRefStatusAmbiguousDoi
                  : t.pdfRefStatusNotFound}
              </span>
              <span className="font-mono text-[10px] text-[var(--crivo-text-tertiary)]">
                {pdfSuggestion.page_count}p · {pdfSuggestion.pipeline_status} ·{' '}
                {pdfSuggestion.metadata_source}
              </span>
            </div>

            {pdfSuggestion.warnings.length > 0 && (
              <div className="rounded border border-amber-500/40 bg-amber-500/10 p-2 text-[11px] text-amber-500 space-y-0.5">
                {pdfSuggestion.warnings.map((w, idx) => (
                  <div key={idx}>• {w}</div>
                ))}
              </div>
            )}

            {pdfSuggestion.candidate_dois.length > 1 && (
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-[11px] text-[var(--crivo-text-secondary)]">DOIs:</span>
                {pdfSuggestion.candidate_dois.map((d) => (
                  <button
                    key={d}
                    type="button"
                    onClick={() => setPdfDraft({ ...pdfDraft, doi: d })}
                    className="rounded border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 font-mono text-[11px] text-emerald-500 cursor-pointer"
                  >
                    {d}
                  </button>
                ))}
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
              <div className="md:col-span-2">
                <label className="block text-[11px] text-[var(--crivo-text-secondary)] mb-0.5">
                  Title
                </label>
                <input
                  type="text"
                  required
                  value={pdfDraft.title}
                  onChange={(e) => setPdfDraft({ ...pdfDraft, title: e.target.value })}
                  className="w-full rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2.5 py-1.5 text-xs"
                />
              </div>
              <div>
                <label className="block text-[11px] text-[var(--crivo-text-secondary)] mb-0.5">
                  Authors (; separated)
                </label>
                <input
                  type="text"
                  value={pdfDraftAuthors}
                  onChange={(e) => setPdfDraftAuthors(e.target.value)}
                  className="w-full rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2.5 py-1.5 text-xs"
                />
              </div>
              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="block text-[11px] text-[var(--crivo-text-secondary)] mb-0.5">
                    Year
                  </label>
                  <input
                    type="number"
                    value={pdfDraft.year ?? ''}
                    onChange={(e) =>
                      setPdfDraft({
                        ...pdfDraft,
                        year: e.target.value ? Number(e.target.value) : null,
                      })
                    }
                    className="w-full rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2 py-1.5 text-xs"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-[var(--crivo-text-secondary)] mb-0.5">
                    DOI
                  </label>
                  <input
                    type="text"
                    value={pdfDraft.doi ?? ''}
                    onChange={(e) =>
                      setPdfDraft({ ...pdfDraft, doi: e.target.value || null })
                    }
                    className="w-full rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2 py-1.5 text-xs font-mono"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-[var(--crivo-text-secondary)] mb-0.5">
                    Type
                  </label>
                  <select
                    value={pdfAttachType}
                    onChange={(e) => setPdfAttachType(e.target.value as AttachmentType)}
                    className="w-full rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2 py-1.5 text-xs"
                  >
                    <option value="published">published</option>
                    <option value="preprint">preprint</option>
                    <option value="supplement">supplement</option>
                    <option value="correction">correction</option>
                    <option value="other">other</option>
                  </select>
                </div>
              </div>
              <div className="md:col-span-2">
                <label className="block text-[11px] text-[var(--crivo-text-secondary)] mb-0.5">
                  Abstract
                </label>
                <textarea
                  rows={2}
                  value={pdfDraft.abstract}
                  onChange={(e) => setPdfDraft({ ...pdfDraft, abstract: e.target.value })}
                  className="w-full rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2.5 py-1.5 text-xs"
                />
              </div>
            </div>

            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => {
                  setPdfSuggestion(null);
                  setPdfDraft(null);
                }}
                className="rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 cursor-pointer"
              >
                {t.pdfRefCancelBtn}
              </button>
              <button
                type="submit"
                disabled={busy}
                className="rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-3.5 py-1.5 font-semibold cursor-pointer"
              >
                {t.pdfRefConfirmBtn}
              </button>
            </div>
          </form>
        )}
      </div>

      {/* Search Batches Table */}
      <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-semibold text-sm">{t.impBatchesTitle}</h3>
          <div className="flex flex-wrap items-center gap-3">
            {review.my_role !== 'viewer' && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleBulkAttachFromLibrary()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/50 bg-emerald-500/10 text-emerald-500 px-2.5 py-1 text-xs font-medium hover:bg-emerald-500/20 cursor-pointer"
              >
                <BookOpen className="w-3.5 h-3.5" />
                {t.libBulkAttachBtn}
              </button>
            )}
            <label className="inline-flex items-center gap-1.5 text-xs text-[var(--crivo-text-secondary)] cursor-pointer">
              <input
                type="checkbox"
                checked={showDeletedBatches}
                onChange={(e) => setShowDeletedBatches(e.target.checked)}
                className="accent-emerald-600"
              />
              {t.impShowDeletedBatches}
            </label>
          </div>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[var(--crivo-border)] text-[var(--crivo-text-secondary)]">
              <tr>
                <th className="py-2 pr-4">{t.impColSource}</th>
                <th className="py-2 pr-4">{t.impColMethod}</th>
                <th className="py-2 pr-4">{t.impColFormat}</th>
                <th className="py-2 pr-4">{t.impColRecords}</th>
                <th className="py-2 pr-4">{t.impColQuery}</th>
                {canImport && <th className="py-2 text-right"></th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--crivo-border)]">
              {batches.map((b) => {
                const isDeleted = b.status === 'deleted';
                return (
                  <tr key={b.id} className={isDeleted ? 'opacity-65' : ''}>
                    <td className="py-2 pr-4 font-medium">
                      <span>{b.source_name}</span>
                      {isDeleted && (
                        <span className="ml-2 rounded bg-rose-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-rose-500">
                          {t.impBatchDeletedBadge}
                        </span>
                      )}
                    </td>
                    <td className="py-2 pr-4 font-mono text-[11px]">{b.source_type}</td>
                    <td className="py-2 pr-4 uppercase font-mono text-[11px]">
                      {b.file_format}
                    </td>
                    <td className="py-2 pr-4 font-semibold tabular-nums">
                      {b.records_imported}
                      {typeof b.active_articles_count === 'number' && !isDeleted && (
                        <span className="ml-1 text-[10px] font-normal text-[var(--crivo-text-tertiary)]">
                          ({b.active_articles_count})
                        </span>
                      )}
                    </td>
                    <td className="py-2 pr-4 font-mono text-[11px] text-[var(--crivo-text-tertiary)] max-w-md truncate">
                      {b.search_query || b.filename || '-'}
                    </td>
                    {canImport && (
                      <td className="py-2 text-right whitespace-nowrap">
                        {isDeleted ? (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void handleRestoreBatch(b.id)}
                            className="inline-flex items-center gap-1 rounded border border-emerald-500/50 text-emerald-500 px-2 py-0.5 text-[11px] font-medium hover:bg-emerald-500/10 cursor-pointer"
                          >
                            <RotateCcw className="w-3 h-3" />
                            {t.impBatchRestoreBtn}
                          </button>
                        ) : (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void handleOpenBatchDeletePreview(b.id)}
                            title={t.impBatchDeleteBtn}
                            className="inline-flex items-center gap-1 rounded border border-[var(--crivo-border)] text-rose-500 px-2 py-0.5 text-[11px] hover:bg-rose-500/10 cursor-pointer"
                          >
                            <Trash2 className="w-3 h-3" />
                            {t.impBatchDeleteBtn}
                          </button>
                        )}
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Deduplication & Side-by-Side Comparator */}
      <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <GitMerge className="w-4 h-4 text-emerald-500" />
            <h3 className="font-semibold text-sm">{t.impDedupTitle}</h3>
          </div>
          {canImport && (
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleDedup(false)}
                className="rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 text-xs font-medium hover:border-emerald-500 cursor-pointer"
              >
                {t.impDedupScanBtn}
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleDedup(true)}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-3 py-1.5 text-xs font-semibold cursor-pointer"
              >
                <Sparkles className="w-3.5 h-3.5" />
                {t.impDedupAutoBtn}
              </button>
            </div>
          )}
        </div>

        {candidates.length === 0 ? (
          <p className="text-xs text-[var(--crivo-text-secondary)] py-4 text-center">
            {t.impDedupEmpty}
          </p>
        ) : (
          <div className="space-y-4">
            {candidates.map((pair) => (
              <div
                key={pair.duplicate.id}
                className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-4 space-y-3"
              >
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-amber-500">
                    {pair.similarity_pct}% ({pair.match_reason})
                  </span>
                  {canImport && (
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() =>
                          void handleResolvePair(
                            pair,
                            'confirm_duplicate',
                            pair.survivor.id
                          )
                        }
                        className="inline-flex items-center gap-1 rounded bg-emerald-600 hover:bg-emerald-500 text-white px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                      >
                        <CheckCircle2 className="w-3 h-3" />
                        {t.impDupKeepLeft}
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          void handleResolvePair(
                            pair,
                            'confirm_duplicate',
                            pair.duplicate.id
                          )
                        }
                        className="inline-flex items-center gap-1 rounded border border-emerald-500/50 text-emerald-500 px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                      >
                        <CheckCircle2 className="w-3 h-3" />
                        {t.impDupKeepRight}
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleResolvePair(pair, 'not_duplicate')}
                        className="inline-flex items-center gap-1 rounded border border-[var(--crivo-border)] px-2.5 py-1 text-[11px] cursor-pointer"
                      >
                        <XCircle className="w-3 h-3 text-rose-500" />
                        {t.impDupNotDup}
                      </button>
                    </div>
                  )}
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                  <div className="rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-3 space-y-1">
                    <div className="text-[10px] uppercase font-bold text-emerald-500">
                      {t.impDupSurvivor}
                    </div>
                    <div className="font-semibold">{pair.survivor.title}</div>
                    <div className="text-[11px] text-[var(--crivo-text-secondary)]">
                      {pair.survivor.authors.slice(0, 3).join('; ')} ({pair.survivor.year ?? '-'})
                    </div>
                    <div className="text-[11px] font-mono text-[var(--crivo-text-tertiary)]">
                      DOI: {pair.survivor.doi || '-'} | PMID: {pair.survivor.pmid || '-'}
                    </div>
                  </div>

                  <div className="rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-3 space-y-1">
                    <div className="text-[10px] uppercase font-bold text-amber-500">
                      {t.impDupCandidate}
                    </div>
                    <div className="font-semibold">{pair.duplicate.title}</div>
                    <div className="text-[11px] text-[var(--crivo-text-secondary)]">
                      {pair.duplicate.authors.slice(0, 3).join('; ')} ({pair.duplicate.year ?? '-'})
                    </div>
                    <div className="text-[11px] font-mono text-[var(--crivo-text-tertiary)]">
                      DOI: {pair.duplicate.doi || '-'} | PMID: {pair.duplicate.pmid || '-'}
                    </div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Resolved Duplicates History & Recovery */}
      <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-3">
        <h3 className="font-semibold text-sm">{t.impDupHistoryTitle}</h3>
        {dupHistory.length === 0 ? (
          <p className="text-xs text-[var(--crivo-text-secondary)]">{t.impDupHistoryEmpty}</p>
        ) : (
          <div className="space-y-2">
            {dupHistory.map((item) => {
              let snapshotTitle = item.discarded_id;
              try {
                const parsed = JSON.parse(item.snapshot_json) as { title?: string };
                if (parsed?.title) snapshotTitle = parsed.title;
              } catch {
                // ignore malformed snapshot
              }
              return (
                <div
                  key={item.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs"
                >
                  <div className="min-w-0 flex-1 space-y-0.5">
                    <div className="font-medium truncate">{snapshotTitle}</div>
                    <div className="text-[11px] font-mono text-[var(--crivo-text-tertiary)]">
                      {item.action} · {item.match_reason}
                      {item.similarity !== null ? ` (${Math.round(item.similarity * 100)}%)` : ''}
                    </div>
                  </div>
                  {canImport && item.action !== 'restore' && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleRestoreDuplicate(item.discarded_id)}
                      className="inline-flex items-center gap-1 rounded border border-emerald-500/50 text-emerald-500 px-2.5 py-1 text-[11px] font-medium hover:bg-emerald-500/10 cursor-pointer"
                    >
                      <RotateCcw className="w-3 h-3" />
                      {t.impDupRestoreBtn}
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Batch Deletion Impact Preview Modal */}
      {impactPreview && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
          <div className="w-full max-w-md rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-4 shadow-xl text-xs">
            <h3 className="text-sm font-bold">{t.impBatchImpactTitle}</h3>
            <p className="font-semibold text-[var(--crivo-text-primary)]">
              {impactPreview.source_name}
            </p>
            <div className="space-y-2 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-3">
              <div className="flex justify-between">
                <span className="text-[var(--crivo-text-secondary)]">{t.impBatchImpactExclusive}</span>
                <span className="font-bold text-rose-500 tabular-nums">
                  {impactPreview.exclusive_articles_count}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[var(--crivo-text-secondary)]">{t.impBatchImpactShared}</span>
                <span className="font-bold text-emerald-500 tabular-nums">
                  {impactPreview.shared_preserved_count}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[var(--crivo-text-secondary)]">{t.impBatchImpactDecisions}</span>
                <span className="font-bold text-amber-500 tabular-nums">
                  {impactPreview.exclusive_with_decisions_count}
                </span>
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setImpactPreview(null)}
                className="rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 cursor-pointer"
              >
                {t.cancel}
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleConfirmDeleteBatch()}
                className="rounded-lg bg-rose-600 hover:bg-rose-500 text-white px-3 py-1.5 font-semibold cursor-pointer"
              >
                {t.impBatchDeleteBtn}
              </button>
            </div>
          </div>
        </div>
      )}
      <BackgroundJobsPanel reviewId={review.id} />
    </div>
  );
};
