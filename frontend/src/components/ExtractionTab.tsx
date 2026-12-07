import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowDown,
  ArrowUp,
  BookOpen,
  Bot,
  CheckCircle2,
  ClipboardList,
  Copy,
  Download,
  FileText,
  Plus,
  Save,
  Settings2,
  Sparkles,
  Trash2,
} from 'lucide-react';
import type { Dictionary } from '../i18n';
import { transport, type SurfaceMode } from '../lib/transport';
import { LibraryAttachModal } from './LibraryAttachModal';
import { AttachmentsBar } from './AttachmentsBar';
import { hasReviewPermission } from '../types/crivo';
import type {
  ArticleExtractionsView,
  ArticleFullTextResponse,
  ExtractionEnrollResult,
  ExtractionFieldDef,
  ExtractionFieldType,
  ExtractionFieldValue,
  ExtractionProgressReport,
  ExtractionQueueItem,
  ExtractionSchemaRecord,
  ExtractionTemplateId,
  ReviewDetail,
} from '../types/crivo';

interface ExtractionTabProps {
  t: Dictionary;
  review: ReviewDetail;
  surfaceMode: SurfaceMode;
}

const TEMPLATES: Array<{ id: ExtractionTemplateId; label: string }> = [
  { id: 'slr_matrix', label: 'SLR Matrix' },
  { id: 'kitchenham_qa', label: 'Kitchenham QA (SE)' },
  { id: 'cochrane_rob2', label: 'Cochrane RoB 2 (RCT)' },
  { id: 'newcastle_ottawa', label: 'Newcastle-Ottawa (NOS)' },
];

interface FormEntry {
  value: string | string[] | boolean | null;
  evidence_quote: string;
  evidence_page: string;
}

function normalizeInitialValue(
  f: ExtractionFieldDef,
  raw: unknown
): string | string[] | boolean | null {
  if (f.field_type === 'boolean') {
    if (typeof raw === 'boolean') return raw;
    if (raw === 'true') return true;
    if (raw === 'false') return false;
    return null;
  }
  if (f.field_type === 'multi_select') {
    if (Array.isArray(raw)) return raw.map((x) => String(x));
    if (typeof raw === 'string' && raw.trim()) {
      return raw
        .split(';')
        .map((x) => x.trim())
        .filter(Boolean);
    }
    return [];
  }
  return raw != null ? String(raw) : '';
}

export const ExtractionTab: React.FC<ExtractionTabProps> = ({
  t,
  review,
  surfaceMode,
}) => {
  const canEditSchema = hasReviewPermission(review.my_role, 'edit_protocol');
  const canExtract = hasReviewPermission(review.my_role, 'screen_and_extract');
  const isOwner = hasReviewPermission(review.my_role, 'toggle_blind_and_resolve');
  const hostCaps = transport.getHostCapabilities();

  const [schema, setSchema] = useState<ExtractionSchemaRecord | null>(null);
  const [selectedTemplates, setSelectedTemplates] = useState<ExtractionTemplateId[]>([
    'slr_matrix',
  ]);
  const [appendToExisting, setAppendToExisting] = useState(false);

  // Schema Builder state
  const [builderOpen, setBuilderOpen] = useState(false);
  const [draftFields, setDraftFields] = useState<ExtractionFieldDef[]>([]);

  // Explicit Enrollment Modal state
  const [enrollOpen, setEnrollOpen] = useState(false);
  const [enrollStage, setEnrollStage] = useState<'tiab' | 'fulltext'>('tiab');
  const [enrollSelection, setEnrollSelection] = useState<'included' | 'maybe' | 'label'>('included');
  const [enrollLabel, setEnrollLabel] = useState('');
  const [enrollPreview, setEnrollPreview] = useState<ExtractionEnrollResult | null>(null);

  // Paginated Queue & Progress state (NO fallback to all articles)
  const [queueItems, setQueueItems] = useState<ExtractionQueueItem[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [pageIndex, setPageIndex] = useState(0);
  const pageSize = 50;
  const [statusFilter, setStatusFilter] = useState<'all' | 'not_started' | 'in_progress' | 'completed'>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [progress, setProgress] = useState<ExtractionProgressReport | null>(null);
  const [consensusOnlyExport, setConsensusOnlyExport] = useState(false);

  const [selectedArticleId, setSelectedArticleId] = useState<string | null>(null);
  const selectedArticleIdRef = useRef<string | null>(null);
  selectedArticleIdRef.current = selectedArticleId;
  const [extView, setExtView] = useState<ArticleExtractionsView | null>(null);
  const [formValues, setFormValues] = useState<Record<string, FormEntry>>({});

  const [pdfOpen, setPdfOpen] = useState(true);
  const [pdfBlobUrl, setPdfBlobUrl] = useState<string | null>(null);
  const [pdfPage, setPdfPage] = useState(1);
  const [pdfFulltext, setPdfFulltext] = useState<ArticleFullTextResponse | null>(null);
  const [selectedAttachmentId, setSelectedAttachmentId] = useState<string | null>(null);
  const [attachmentRefreshNonce, setAttachmentRefreshNonce] = useState(0);

  const [busy, setBusy] = useState(false);
  const [libraryAttachOpen, setLibraryAttachOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadStudiesAndSchema = useCallback(async () => {
    setError(null);
    try {
      const [sch, qRes, prog] = await Promise.all([
        transport.getExtractionSchema(review.id),
        transport.listExtractionQueue(review.id, {
          status: statusFilter,
          search: searchQuery,
          limit: pageSize,
          offset: pageIndex * pageSize,
        }),
        transport.getExtractionProgress(review.id),
      ]);
      setSchema(sch);
      if (sch) setDraftFields(sch.fields);
      setQueueItems(qRes.items);
      setTotalCount(qRes.total_count);
      setProgress(prog);
      const curId = selectedArticleIdRef.current;
      if (qRes.items.length > 0 && (!curId || !qRes.items.some((i) => i.article.id === curId))) {
        setSelectedArticleId(qRes.items[0].article.id);
      } else if (qRes.items.length === 0) {
        setSelectedArticleId(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load extraction queue.');
    }
  }, [review.id, statusFilter, searchQuery, pageIndex]);

  useEffect(() => {
    void loadStudiesAndSchema();
  }, [loadStudiesAndSchema]);

  useEffect(() => {
    setPageIndex(0);
  }, [review.id, statusFilter, searchQuery]);

  const loadArticleExtractions = useCallback(async () => {
    if (!selectedArticleId) {
      setExtView(null);
      setFormValues({});
      return;
    }
    try {
      const view = await transport.getArticleExtractions(review.id, selectedArticleId);
      setExtView(view);
      const initial: Record<string, FormEntry> = {};
      // Load individual reviewer's own extraction in editor (never silently overwrite with consensus)
      const sourceVals: Record<string, ExtractionFieldValue> =
        view.my_extraction?.values || {};
      for (const f of view.schema_def?.fields || []) {
        const existing = sourceVals[f.id];
        initial[f.id] = {
          value: normalizeInitialValue(f, existing?.value),
          evidence_quote: existing?.evidence_quote ?? '',
          evidence_page:
            existing?.evidence_page != null ? String(existing.evidence_page) : '',
        };
      }
      setFormValues(initial);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load extractions.');
    }
  }, [review.id, selectedArticleId]);

  useEffect(() => {
    void loadArticleExtractions();
  }, [loadArticleExtractions]);

  const selectedStudy =
    queueItems.find((s) => s.article.id === selectedArticleId) ?? null;

  useEffect(() => {
    setSelectedAttachmentId(null);
    setPdfPage(1);
  }, [selectedStudy?.article.id]);

  useEffect(() => {
    let cancelled = false;
    let activeUrl: string | null = null;

    if (!pdfOpen || !selectedStudy || selectedStudy.article.pdf_status !== 'uploaded') {
      setPdfBlobUrl(null);
      setPdfFulltext(null);
      return;
    }

    (async () => {
      try {
        if (surfaceMode === 'web') {
          const url = await transport.fetchPdfBlobUrl(
            selectedStudy.article.id,
            selectedAttachmentId
          );
          if (!cancelled && url) {
            activeUrl = url;
            setPdfBlobUrl(url);
          }
        }
        const ft = await transport.getArticleFulltext(
          selectedStudy.article.id,
          undefined,
          selectedAttachmentId
        );
        if (!cancelled) setPdfFulltext(ft);
      } catch {
        // ignore transient pdf fetch error
      }
    })();

    return () => {
      cancelled = true;
      if (activeUrl) URL.revokeObjectURL(activeUrl);
    };
  }, [
    pdfOpen,
    selectedStudy?.article.id,
    selectedStudy?.article.pdf_status,
    selectedAttachmentId,
    attachmentRefreshNonce,
    surfaceMode,
  ]);

  const handleApplyTemplates = async () => {
    if (selectedTemplates.length === 0) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await transport.applyExtractionTemplates(
        review.id,
        selectedTemplates,
        appendToExisting
      );
      setSchema(updated);
      setDraftFields(updated.fields);
      await loadArticleExtractions();
      setNotice(`Schema v${updated.version} saved (${updated.fields.length} fields).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to apply template.');
    } finally {
      setBusy(false);
    }
  };

  const handleSaveCustomSchema = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const normalized = draftFields.map((f, idx) => ({ ...f, order: idx }));
      const updated = await transport.saveExtractionSchema(review.id, normalized, false);
      setSchema(updated);
      setDraftFields(updated.fields);
      setBuilderOpen(false);
      await loadArticleExtractions();
      setNotice(`Schema v${updated.version} saved (${updated.fields.length} fields).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save schema.');
    } finally {
      setBusy(false);
    }
  };

  const handlePreviewEnroll = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await transport.enrollExtractionArticles(review.id, {
        source_stage: enrollStage,
        selection: enrollSelection,
        label: enrollSelection === 'label' ? enrollLabel : null,
        preview_only: true,
      });
      setEnrollPreview(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Preview failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmEnroll = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await transport.enrollExtractionArticles(review.id, {
        source_stage: enrollStage,
        selection: enrollSelection,
        label: enrollSelection === 'label' ? enrollLabel : null,
        preview_only: false,
      });
      setEnrollOpen(false);
      setEnrollPreview(null);
      setNotice(
        `+${res.enrolled_count} enrolled (${res.already_enrolled_count} already enrolled).`
      );
      await loadStudiesAndSchema();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Enrollment failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleRemoveFromExtraction = async (articleId: string) => {
    setBusy(true);
    setError(null);
    try {
      await transport.removeExtractionEnrollment(review.id, articleId);
      await loadStudiesAndSchema();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to remove article.');
    } finally {
      setBusy(false);
    }
  };

  const buildSubmissionPayload = () => {
    const out: Record<string, unknown> = {};
    for (const [fid, entry] of Object.entries(formValues)) {
      const pageNum = Number(entry.evidence_page);
      out[fid] = {
        value: entry.value,
        evidence_quote: entry.evidence_quote,
        evidence_page:
          entry.evidence_page.trim() && Number.isFinite(pageNum) && pageNum >= 1
            ? pageNum
            : null,
      };
    }
    return out;
  };

  const handleSaveExtraction = async (asConsensus: boolean, markCompleted = false) => {
    if (!selectedArticleId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const values = buildSubmissionPayload();
      const saved = asConsensus
        ? await transport.saveConsensusExtraction(
            review.id,
            selectedArticleId,
            values,
            true
          )
        : await transport.submitExtraction(
            review.id,
            selectedArticleId,
            values,
            markCompleted
          );
      setNotice(
        asConsensus
          ? `Consensus saved (v${saved.schema_version ?? 1}, Quality: ${saved.quality_total_score ?? '-'})`
          : `${markCompleted ? 'Completed' : 'Progress saved'} (v${saved.schema_version ?? 1}, Quality: ${saved.quality_total_score ?? '-'})`
      );
      await loadArticleExtractions();
      await loadStudiesAndSchema();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save extraction.');
    } finally {
      setBusy(false);
    }
  };

  const handleJumpToQuote = async (quote: string, page: number | null) => {
    if (!selectedArticleId) return;
    setPdfOpen(true);
    if (page) {
      setPdfPage(page);
      return;
    }
    if (quote) {
      try {
        const loc = await transport.locateEvidence(selectedArticleId, quote);
        if (loc.found && loc.page) setPdfPage(loc.page);
      } catch {
        // ignore
      }
    }
  };

  const handleExportMatrix = async (format: 'csv' | 'json') => {
    setError(null);
    try {
      const text = await transport.exportExtractionMatrixText(
        review.id,
        format,
        !review.blind_mode && consensusOnlyExport
      );
      const blob = new Blob([text], {
        type: format === 'json' ? 'application/json' : 'text/csv;charset=utf-8',
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `crivo_matrix_${review.id}.${format}`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Matrix export failed.');
    }
  };

  const groupedActiveFields = useMemo(() => {
    const active = (schema?.fields || []).filter((f) => f.active !== false);
    const groups = new Map<string, ExtractionFieldDef[]>();
    for (const f of active) {
      const g = (f.group || 'General').trim() || 'General';
      const arr = groups.get(g) ?? [];
      arr.push(f);
      groups.set(g, arr);
    }
    return Array.from(groups.entries());
  }, [schema]);

  return (
    <div className="space-y-4">
      {/* Header + Export + Add Articles */}
      <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <ClipboardList className="w-5 h-5 text-emerald-500" />
          <div>
            <h3 className="font-semibold text-sm">{t.extTitle}</h3>
            {schema && (
              <p className="text-[11px] text-[var(--crivo-text-tertiary)]">
                Schema v{schema.version} • {schema.fields.filter((f) => f.active !== false).length} active fields • Max Quality:{' '}
                {schema.max_quality_score}
              </p>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {canExtract && (
            <button
              type="button"
              onClick={() => {
                setEnrollOpen(true);
                setEnrollPreview(null);
              }}
              className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-3 py-1.5 text-xs font-semibold cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" />
              {t.extAddArticlesBtn}
            </button>
          )}
          {canEditSchema && (
            <button
              type="button"
              onClick={() => {
                setDraftFields(schema?.fields ?? []);
                setBuilderOpen((v) => !v);
              }}
              className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 text-xs hover:border-emerald-500 cursor-pointer"
            >
              <Settings2 className="w-3.5 h-3.5 text-emerald-500" />
              {t.extSchemaBuilderBtn}
            </button>
          )}
          {!review.blind_mode && (
            <label className="inline-flex items-center gap-1.5 text-xs text-[var(--crivo-text-secondary)] cursor-pointer">
              <input
                type="checkbox"
                checked={consensusOnlyExport}
                onChange={(e) => setConsensusOnlyExport(e.target.checked)}
                className="accent-emerald-600"
              />
              {t.extConsensusOnlyCheck}
            </label>
          )}
          <button
            type="button"
            onClick={() => void handleExportMatrix('csv')}
            className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 text-xs hover:border-emerald-500 cursor-pointer"
          >
            <Download className="w-3.5 h-3.5 text-emerald-500" />
            {t.extExportCsv}
          </button>
          <button
            type="button"
            onClick={() => void handleExportMatrix('json')}
            className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 text-xs hover:border-emerald-500 cursor-pointer"
          >
            <Download className="w-3.5 h-3.5 text-emerald-500" />
            {t.extExportJson}
          </button>
        </div>
      </div>

      {/* Progress Summary Bar */}
      {progress && progress.total_enrolled > 0 && (
        <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-3 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex flex-wrap items-center gap-3">
            <span className="font-semibold">{t.extProgressLabel}:</span>
            <span className="rounded bg-slate-500/15 px-2 py-0.5 font-mono">
              {t.extStatusNotStarted}: {progress.my_not_started}
            </span>
            <span className="rounded bg-amber-500/15 text-amber-500 px-2 py-0.5 font-mono">
              {t.extStatusInProgress}: {progress.my_in_progress}
            </span>
            <span className="rounded bg-emerald-500/15 text-emerald-500 px-2 py-0.5 font-mono">
              {t.extStatusCompleted}: {progress.my_completed}/{progress.total_enrolled}
            </span>
          </div>
          {!progress.blind_mode && progress.by_reviewer.length > 0 && (
            <div className="flex flex-wrap gap-2 text-[11px] text-[var(--crivo-text-secondary)]">
              {progress.by_reviewer.map((r) => (
                <span key={r.user_id} className="rounded border border-[var(--crivo-border)] px-2 py-0.5">
                  @{r.username}: {r.completed_count}/{progress.total_enrolled}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Templates Bar */}
      {canEditSchema && (
        <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex flex-wrap items-center gap-3">
            <span className="font-semibold flex items-center gap-1.5">
              <Sparkles className="w-4 h-4 text-emerald-500" />
              {t.extTemplatesTitle}:
            </span>
            {TEMPLATES.map((tpl) => {
              const checked = selectedTemplates.includes(tpl.id);
              return (
                <label
                  key={tpl.id}
                  className="inline-flex items-center gap-1.5 cursor-pointer"
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={(e) => {
                      if (e.target.checked) {
                        setSelectedTemplates([...selectedTemplates, tpl.id]);
                      } else {
                        setSelectedTemplates(
                          selectedTemplates.filter((id) => id !== tpl.id)
                        );
                      }
                    }}
                    className="accent-emerald-600"
                  />
                  {tpl.label}
                </label>
              );
            })}
          </div>

          <div className="flex items-center gap-3">
            <label className="inline-flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={appendToExisting}
                onChange={(e) => setAppendToExisting(e.target.checked)}
                className="accent-emerald-600"
              />
              {t.extAppendCheck}
            </label>
            <button
              type="button"
              disabled={busy || selectedTemplates.length === 0}
              onClick={() => void handleApplyTemplates()}
              className="rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white px-3 py-1.5 font-semibold cursor-pointer"
            >
              {t.extApplyTemplate}
            </button>
          </div>
        </div>
      )}

      {/* Custom Matrix Fields Builder */}
      {builderOpen && canEditSchema && (
        <div className="rounded-xl border border-emerald-500/40 bg-[var(--crivo-bg-secondary)] p-4 space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <h4 className="font-bold text-sm">{t.extSchemaBuilderBtn}</h4>
            <button
              type="button"
              onClick={() =>
                setDraftFields((prev) => [
                  ...prev,
                  {
                    id: `field_${Date.now().toString(36)}`,
                    label: 'New Field',
                    section: 'extraction',
                    field_type: 'text',
                    description: '',
                    group: 'General',
                    order: prev.length,
                    active: true,
                    required: false,
                    evidence_required: false,
                    options: [],
                    option_scores: {},
                  },
                ])
              }
              className="rounded bg-emerald-600 text-white px-2.5 py-1 font-semibold cursor-pointer"
            >
              {t.extAddFieldBtn}
            </button>
          </div>

          <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
            {draftFields.map((f, idx) => (
              <div
                key={`${f.id}-${idx}`}
                className={`rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-2.5 grid grid-cols-1 md:grid-cols-12 gap-2 items-center ${
                  f.active === false ? 'opacity-50' : ''
                }`}
              >
                <input
                  type="text"
                  value={f.id}
                  onChange={(e) =>
                    setDraftFields((prev) =>
                      prev.map((item, i) => (i === idx ? { ...item, id: e.target.value } : item))
                    )
                  }
                  placeholder="id"
                  className="md:col-span-2 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2 py-1 font-mono text-[11px]"
                />
                <input
                  type="text"
                  value={f.label}
                  onChange={(e) =>
                    setDraftFields((prev) =>
                      prev.map((item, i) => (i === idx ? { ...item, label: e.target.value } : item))
                    )
                  }
                  placeholder="Label"
                  className="md:col-span-3 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2 py-1 text-[11px]"
                />
                <input
                  type="text"
                  value={f.group ?? 'General'}
                  onChange={(e) =>
                    setDraftFields((prev) =>
                      prev.map((item, i) => (i === idx ? { ...item, group: e.target.value } : item))
                    )
                  }
                  placeholder="Group"
                  className="md:col-span-2 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2 py-1 text-[11px]"
                />
                <select
                  value={f.field_type}
                  onChange={(e) =>
                    setDraftFields((prev) =>
                      prev.map((item, i) =>
                        i === idx
                          ? { ...item, field_type: e.target.value as ExtractionFieldType }
                          : item
                      )
                    )
                  }
                  className="md:col-span-2 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-1.5 py-1 text-[11px]"
                >
                  <option value="text">text</option>
                  <option value="textarea">textarea</option>
                  <option value="number">number</option>
                  <option value="select">select</option>
                  <option value="multi_select">multi_select</option>
                  <option value="boolean">boolean</option>
                </select>
                <div className="md:col-span-3 flex flex-wrap items-center justify-end gap-1.5">
                  <label className="inline-flex items-center gap-1 text-[10px]">
                    <input
                      type="checkbox"
                      checked={f.required}
                      onChange={(e) =>
                        setDraftFields((prev) =>
                          prev.map((item, i) =>
                            i === idx ? { ...item, required: e.target.checked } : item
                          )
                        )
                      }
                    />
                    req
                  </label>
                  <label className="inline-flex items-center gap-1 text-[10px]">
                    <input
                      type="checkbox"
                      checked={Boolean(f.evidence_required)}
                      onChange={(e) =>
                        setDraftFields((prev) =>
                          prev.map((item, i) =>
                            i === idx ? { ...item, evidence_required: e.target.checked } : item
                          )
                        )
                      }
                    />
                    evid
                  </label>
                  <label className="inline-flex items-center gap-1 text-[10px]">
                    <input
                      type="checkbox"
                      checked={f.active !== false}
                      onChange={(e) =>
                        setDraftFields((prev) =>
                          prev.map((item, i) =>
                            i === idx ? { ...item, active: e.target.checked } : item
                          )
                        )
                      }
                    />
                    on
                  </label>
                  <button
                    type="button"
                    disabled={idx === 0}
                    onClick={() =>
                      setDraftFields((prev) => {
                        const copy = [...prev];
                        [copy[idx - 1], copy[idx]] = [copy[idx], copy[idx - 1]];
                        return copy;
                      })
                    }
                    className="p-0.5 rounded border border-[var(--crivo-border)] disabled:opacity-30 cursor-pointer"
                  >
                    <ArrowUp className="w-3 h-3" />
                  </button>
                  <button
                    type="button"
                    disabled={idx === draftFields.length - 1}
                    onClick={() =>
                      setDraftFields((prev) => {
                        const copy = [...prev];
                        [copy[idx], copy[idx + 1]] = [copy[idx + 1], copy[idx]];
                        return copy;
                      })
                    }
                    className="p-0.5 rounded border border-[var(--crivo-border)] disabled:opacity-30 cursor-pointer"
                  >
                    <ArrowDown className="w-3 h-3" />
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      setDraftFields((prev) => [
                        ...prev.slice(0, idx + 1),
                        { ...f, id: `${f.id}_copy`, label: `${f.label} (Copy)` },
                        ...prev.slice(idx + 1),
                      ])
                    }
                    className="p-0.5 rounded border border-[var(--crivo-border)] cursor-pointer"
                  >
                    <Copy className="w-3 h-3" />
                  </button>
                </div>
                {(f.field_type === 'select' || f.field_type === 'multi_select') && (
                  <input
                    type="text"
                    value={(f.options || []).join('; ')}
                    onChange={(e) =>
                      setDraftFields((prev) =>
                        prev.map((item, i) =>
                          i === idx
                            ? {
                                ...item,
                                options: e.target.value
                                  .split(';')
                                  .map((o) => o.trim())
                                  .filter(Boolean),
                              }
                            : item
                        )
                      )
                    }
                    placeholder="Options separated by ;"
                    className="md:col-span-12 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2 py-1 text-[11px]"
                  />
                )}
              </div>
            ))}
          </div>

          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setBuilderOpen(false)}
              className="rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 cursor-pointer"
            >
              {t.cancel}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleSaveCustomSchema()}
              className="rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-3.5 py-1.5 font-semibold cursor-pointer"
            >
              {t.extSaveSchemaBtn}
            </button>
          </div>
        </div>
      )}

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-xs text-rose-500">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-4 py-2 text-xs text-emerald-500">
          {notice}
        </div>
      )}

      {totalCount === 0 && !searchQuery && statusFilter === 'all' ? (
        <div className="rounded-xl border border-dashed border-[var(--crivo-border)] p-8 text-center space-y-3">
          <p className="text-xs text-[var(--crivo-text-secondary)]">{t.extNoStudies}</p>
          {canExtract && (
            <button
              type="button"
              onClick={() => {
                setEnrollOpen(true);
                setEnrollPreview(null);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-4 py-2 text-xs font-semibold cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" />
              {t.extAddArticlesBtn}
            </button>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          {/* Left: Enrolled Studies Selector + Status Filter + Pagination */}
          <aside className="lg:col-span-3 rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-2.5 space-y-2">
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={t.wbSearchPlaceholder}
              className="w-full rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1 text-xs"
            />
            <select
              value={statusFilter}
              onChange={(e) =>
                setStatusFilter(
                  e.target.value as 'all' | 'not_started' | 'in_progress' | 'completed'
                )
              }
              className="w-full rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2 py-1 text-xs"
            >
              <option value="all">{t.extStatusAll}</option>
              <option value="not_started">{t.extStatusNotStarted}</option>
              <option value="in_progress">{t.extStatusInProgress}</option>
              <option value="completed">{t.extStatusCompleted}</option>
            </select>

            <div className="space-y-1 max-h-[60vh] overflow-y-auto">
              {queueItems.map((s) => {
                const badgeCls =
                  s.my_status === 'completed'
                    ? 'bg-emerald-500/15 text-emerald-500'
                    : s.my_status === 'in_progress'
                    ? 'bg-amber-500/15 text-amber-500'
                    : 'bg-slate-500/15 text-slate-400';
                return (
                  <div
                    key={s.article.id}
                    className={`rounded-lg p-2 text-xs transition-colors ${
                      selectedArticleId === s.article.id
                        ? 'bg-emerald-500/15 text-emerald-500 font-semibold'
                        : 'hover:bg-[var(--crivo-bg-tertiary)] text-[var(--crivo-text-secondary)]'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => setSelectedArticleId(s.article.id)}
                      className="w-full text-left cursor-pointer"
                    >
                      <div className="line-clamp-2">{s.article.title}</div>
                      <div className="mt-1 flex items-center justify-between text-[10px]">
                        <span>{s.article.year ?? '-'}</span>
                        <span className={`rounded px-1.5 py-0.5 uppercase font-mono ${badgeCls}`}>
                          {s.my_status}
                        </span>
                      </div>
                    </button>
                  </div>
                );
              })}
            </div>

            {totalCount > pageSize && (
              <div className="flex items-center justify-between pt-1 border-t border-[var(--crivo-border)] text-[10px]">
                <span>
                  {pageIndex * pageSize + 1}–{Math.min((pageIndex + 1) * pageSize, totalCount)} / {totalCount}
                </span>
                <div className="flex gap-1">
                  <button
                    type="button"
                    disabled={pageIndex === 0}
                    onClick={() => setPageIndex((p) => Math.max(0, p - 1))}
                    className="rounded border border-[var(--crivo-border)] px-1.5 py-0.5 disabled:opacity-40 cursor-pointer"
                  >
                    ‹
                  </button>
                  <button
                    type="button"
                    disabled={(pageIndex + 1) * pageSize >= totalCount}
                    onClick={() => setPageIndex((p) => p + 1)}
                    className="rounded border border-[var(--crivo-border)] px-1.5 py-0.5 disabled:opacity-40 cursor-pointer"
                  >
                    ›
                  </button>
                </div>
              </div>
            )}
          </aside>

          {/* Center/Right: Form + Side-by-Side PDF */}
          <div className="lg:col-span-9 grid grid-cols-1 xl:grid-cols-12 gap-4">
            <div
              className={`${
                pdfOpen && selectedStudy?.article.pdf_status === 'uploaded'
                  ? 'xl:col-span-6'
                  : 'xl:col-span-12'
              } rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-4 space-y-4`}
            >
              {selectedStudy && (
                <div className="flex flex-wrap items-start justify-between gap-2 pb-2 border-b border-[var(--crivo-border)]">
                  <div>
                    <h4 className="font-bold text-sm">{selectedStudy.article.title}</h4>
                    <p className="text-[11px] text-[var(--crivo-text-tertiary)]">
                      {selectedStudy.article.authors.slice(0, 3).join('; ')} (
                      {selectedStudy.article.year ?? '-'})
                      {extView?.my_extraction?.schema_version && (
                        <span className="ml-2 font-mono">
                          · saved schema v{extView.my_extraction.schema_version}
                        </span>
                      )}
                    </p>
                  </div>

                  <div className="flex items-center gap-2">
                    {surfaceMode === 'mcp' && hostCaps.message && (
                      <button
                        type="button"
                        onClick={() =>
                          void transport.sendAgentMessage(
                            `Please read the full text of article ${selectedStudy.article.id} (${selectedStudy.article.title}) and submit structured extraction for review ${review.id} with verbatim evidence_quote and evidence_page.`
                          )
                        }
                        className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 text-white px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                      >
                        <Bot className="w-3.5 h-3.5" />
                        {t.extAskAgent}
                      </button>
                    )}
                    {selectedStudy.article.pdf_status === 'uploaded' && (
                      <button
                        type="button"
                        onClick={() => setPdfOpen((v) => !v)}
                        className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-2.5 py-1 text-[11px] cursor-pointer"
                      >
                        <FileText className="w-3.5 h-3.5 text-emerald-500" />
                        PDF
                      </button>
                    )}
                    {canExtract && selectedStudy.article.pdf_status !== 'uploaded' && (
                      <button
                        type="button"
                        onClick={() => setLibraryAttachOpen(true)}
                        className="inline-flex items-center gap-1 rounded-lg border border-teal-500/50 text-teal-600 dark:text-teal-400 px-2.5 py-1 text-[11px] hover:bg-teal-500/10 cursor-pointer"
                      >
                        <BookOpen className="w-3.5 h-3.5" />
                        {t.libAttachBtn}
                      </button>
                    )}
                    {canExtract && (
                      <button
                        type="button"
                        title="Remove from Data Extraction"
                        onClick={() => void handleRemoveFromExtraction(selectedStudy.article.id)}
                        className="p-1 rounded border border-[var(--crivo-border)] text-rose-500 hover:bg-rose-500/10 cursor-pointer"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                </div>
              )}

              {!schema || groupedActiveFields.length === 0 ? (
                <p className="text-xs text-[var(--crivo-text-secondary)] py-6 text-center">
                  {t.extNoSchema}
                </p>
              ) : (
                <div className="space-y-4 max-h-[55vh] overflow-y-auto pr-1">
                  {groupedActiveFields.map(([groupName, fields]) => (
                    <div key={groupName} className="space-y-2.5">
                      <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-500">
                        {groupName}
                      </div>
                      {fields.map((f) => {
                        const entry: FormEntry = formValues[f.id] ?? {
                          value: normalizeInitialValue(f, null),
                          evidence_quote: '',
                          evidence_page: '',
                        };
                        return (
                          <div
                            key={f.id}
                            className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-3 space-y-2 text-xs"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <label className="font-semibold">
                                {f.label}
                                {f.required && <span className="text-rose-500 ml-1">*</span>}
                              </label>
                              <span className="text-[10px] uppercase font-mono px-1.5 py-0.5 rounded bg-[var(--crivo-bg-tertiary)]">
                                {f.section} · {f.field_type}
                              </span>
                            </div>

                            {f.field_type === 'select' && f.options.length > 0 ? (
                              <select
                                disabled={!canExtract}
                                value={String(entry.value ?? '')}
                                onChange={(e) =>
                                  setFormValues({
                                    ...formValues,
                                    [f.id]: { ...entry, value: e.target.value },
                                  })
                                }
                                className="w-full rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2.5 py-1.5 text-xs"
                              >
                                <option value="">--</option>
                                {f.options.map((opt) => (
                                  <option key={opt} value={opt}>
                                    {opt}
                                    {f.option_scores[opt] != null
                                      ? ` (${f.option_scores[opt]})`
                                      : ''}
                                  </option>
                                ))}
                              </select>
                            ) : f.field_type === 'multi_select' ? (
                              <div className="flex flex-wrap gap-2">
                                {f.options.map((opt) => {
                                  const arr = Array.isArray(entry.value) ? entry.value : [];
                                  const checked = arr.includes(opt);
                                  return (
                                    <label
                                      key={opt}
                                      className="inline-flex items-center gap-1.5 rounded border border-[var(--crivo-border)] px-2 py-1 cursor-pointer"
                                    >
                                      <input
                                        type="checkbox"
                                        disabled={!canExtract}
                                        checked={checked}
                                        onChange={(e) => {
                                          const next = e.target.checked
                                            ? [...arr, opt]
                                            : arr.filter((x) => x !== opt);
                                          setFormValues({
                                            ...formValues,
                                            [f.id]: { ...entry, value: next },
                                          });
                                        }}
                                        className="accent-emerald-600"
                                      />
                                      <span>{opt}</span>
                                    </label>
                                  );
                                })}
                              </div>
                            ) : f.field_type === 'boolean' ? (
                              <div className="flex items-center gap-3">
                                {[
                                  { label: 'Yes / Sim', val: true },
                                  { label: 'No / Não', val: false },
                                  { label: '--', val: null },
                                ].map((opt) => (
                                  <label
                                    key={String(opt.val)}
                                    className="inline-flex items-center gap-1 cursor-pointer"
                                  >
                                    <input
                                      type="radio"
                                      name={`bool_${f.id}`}
                                      disabled={!canExtract}
                                      checked={entry.value === opt.val}
                                      onChange={() =>
                                        setFormValues({
                                          ...formValues,
                                          [f.id]: { ...entry, value: opt.val },
                                        })
                                      }
                                      className="accent-emerald-600"
                                    />
                                    <span>{opt.label}</span>
                                  </label>
                                ))}
                              </div>
                            ) : f.field_type === 'number' ? (
                              <input
                                type="number"
                                step="any"
                                disabled={!canExtract}
                                value={entry.value == null ? '' : String(entry.value)}
                                onChange={(e) =>
                                  setFormValues({
                                    ...formValues,
                                    [f.id]: { ...entry, value: e.target.value },
                                  })
                                }
                                className="w-full rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2.5 py-1.5 text-xs tabular-nums"
                              />
                            ) : f.field_type === 'text' ? (
                              <input
                                type="text"
                                disabled={!canExtract}
                                value={String(entry.value ?? '')}
                                onChange={(e) =>
                                  setFormValues({
                                    ...formValues,
                                    [f.id]: { ...entry, value: e.target.value },
                                  })
                                }
                                className="w-full rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2.5 py-1.5 text-xs"
                              />
                            ) : (
                              <textarea
                                rows={2}
                                disabled={!canExtract}
                                value={String(entry.value ?? '')}
                                onChange={(e) =>
                                  setFormValues({
                                    ...formValues,
                                    [f.id]: { ...entry, value: e.target.value },
                                  })
                                }
                                className="w-full rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2.5 py-1.5 text-xs"
                              />
                            )}

                            <div className="flex gap-2 items-center">
                              <input
                                type="text"
                                disabled={!canExtract}
                                placeholder={
                                  f.evidence_required
                                    ? `${t.wbQuotePlaceholder} *`
                                    : t.wbQuotePlaceholder
                                }
                                value={entry.evidence_quote}
                                onChange={(e) =>
                                  setFormValues({
                                    ...formValues,
                                    [f.id]: { ...entry, evidence_quote: e.target.value },
                                  })
                                }
                                className="flex-1 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2 py-1 text-[11px]"
                              />
                              <input
                                type="number"
                                min={1}
                                disabled={!canExtract}
                                placeholder="p."
                                value={entry.evidence_page}
                                onChange={(e) =>
                                  setFormValues({
                                    ...formValues,
                                    [f.id]: { ...entry, evidence_page: e.target.value },
                                  })
                                }
                                className="w-16 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2 py-1 text-[11px]"
                              />
                              {selectedStudy?.article.pdf_status === 'uploaded' &&
                                (entry.evidence_quote || entry.evidence_page) && (
                                  <button
                                    type="button"
                                    onClick={() =>
                                      void handleJumpToQuote(
                                        entry.evidence_quote,
                                        entry.evidence_page
                                          ? Number(entry.evidence_page)
                                          : null
                                      )
                                    }
                                    className="rounded bg-emerald-500/15 text-emerald-500 px-2 py-1 text-[10px] font-semibold cursor-pointer"
                                  >
                                    PDF
                                  </button>
                                )}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  ))}
                </div>
              )}

              {schema && groupedActiveFields.length > 0 && canExtract && (
                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--crivo-border)]">
                  <div className="text-xs text-[var(--crivo-text-secondary)]">
                    {t.extQualityScore}:{' '}
                    <span className="font-bold text-emerald-500">
                      {extView?.my_extraction?.quality_total_score ?? '-'} /{' '}
                      {schema.max_quality_score}
                    </span>
                  </div>

                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleSaveExtraction(false, false)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500 text-emerald-500 hover:bg-emerald-500/10 px-3 py-2 text-xs font-semibold cursor-pointer"
                    >
                      <Save className="w-3.5 h-3.5" />
                      {t.extSaveProgressBtn}
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleSaveExtraction(false, true)}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-3.5 py-2 text-xs font-semibold cursor-pointer"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      {t.extCompleteBtn}
                    </button>
                    {isOwner && !review.blind_mode && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleSaveExtraction(true, true)}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-teal-500 text-teal-500 hover:bg-teal-500/10 px-3.5 py-2 text-xs font-semibold cursor-pointer"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        {t.extSaveConsensus}
                      </button>
                    )}
                  </div>
                </div>
              )}

              {/* Peer Extractions (Blind OFF) */}
              {extView &&
                !extView.blind_mode &&
                extView.peer_extractions.length > 0 && (
                  <div className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-3 space-y-2 text-xs">
                    <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--crivo-text-tertiary)]">
                      {t.extPeersTitle}
                    </div>
                    {extView.peer_extractions.map((pe) => (
                      <div
                        key={pe.id}
                        className="rounded-md border border-[var(--crivo-border)] p-2.5 space-y-1"
                      >
                        <div className="font-semibold">
                          {pe.display_name} (@{pe.username}) — {t.extQualityScore}:{' '}
                          {pe.quality_total_score ?? '-'} · {pe.status ?? 'in_progress'}
                        </div>
                        <div className="grid grid-cols-1 gap-1 text-[11px] text-[var(--crivo-text-secondary)]">
                          {Object.entries(pe.values).map(([k, fv]) => (
                            <div key={k}>
                              <span className="font-mono font-semibold">{k}:</span>{' '}
                              {Array.isArray(fv.value)
                                ? fv.value.join(', ')
                                : String(fv.value ?? '-')}
                              {fv.evidence_quote && (
                                <button
                                  type="button"
                                  onClick={() =>
                                    void handleJumpToQuote(
                                      fv.evidence_quote,
                                      fv.evidence_page
                                    )
                                  }
                                  className="ml-2 text-emerald-500 underline cursor-pointer"
                                >
                                  "{fv.evidence_quote.slice(0, 60)}"
                                  {fv.evidence_page ? ` (p.${fv.evidence_page})` : ''}
                                </button>
                              )}
                            </div>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
            </div>

            {/* Side-by-Side PDF Reader */}
            {pdfOpen && selectedStudy && selectedStudy.article.pdf_status === 'uploaded' && (
              <div className="xl:col-span-6 rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-3 flex flex-col gap-2 min-h-[540px]">
                <div className="flex items-center justify-between text-xs">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold">
                      {t.wbPdfViewerTitle} (p.{pdfPage})
                    </span>
                    {pdfFulltext?.text_source === 'ocr' && (
                      <span className="rounded bg-sky-500/15 text-sky-500 px-1.5 py-0.5 text-[10px] font-semibold">
                        {t.pdfOcrLayerBadge}
                      </span>
                    )}
                  </div>
                  {pdfFulltext && (
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => setPdfPage((p) => Math.max(1, p - 1))}
                        className="px-2 py-0.5 rounded border border-[var(--crivo-border)] cursor-pointer"
                      >
                        ‹
                      </button>
                      <span className="font-mono text-[11px]">
                        {pdfPage}/{pdfFulltext.page_count}
                      </span>
                      <button
                        type="button"
                        onClick={() =>
                          setPdfPage((p) => Math.min(pdfFulltext.page_count, p + 1))
                        }
                        className="px-2 py-0.5 rounded border border-[var(--crivo-border)] cursor-pointer"
                      >
                        ›
                      </button>
                    </div>
                  )}
                </div>

                <AttachmentsBar
                  t={t}
                  reviewId={review.id}
                  articleId={selectedStudy.article.id}
                  canEdit={canExtract}
                  selectedAttachmentId={selectedAttachmentId}
                  onSelectAttachment={(id) => {
                    setSelectedAttachmentId(id);
                    setPdfPage(1);
                  }}
                  onAttachmentsChanged={async () => {
                    await loadStudiesAndSchema();
                    setAttachmentRefreshNonce((n) => n + 1);
                  }}
                />

                {pdfBlobUrl ? (
                  <iframe
                    key={`${selectedStudy.article.id}-${pdfPage}`}
                    src={`${pdfBlobUrl}#page=${pdfPage}`}
                    title={t.wbPdfViewerTitle}
                    className="w-full flex-1 min-h-[480px] rounded border border-[var(--crivo-border)] bg-white"
                  />
                ) : pdfFulltext ? (
                  <div className="flex-1 p-3 text-xs leading-relaxed whitespace-pre-wrap overflow-y-auto max-h-[500px]">
                    {pdfFulltext.pages.find((p) => p.page === pdfPage)?.text ||
                      t.wbNoPdf}
                  </div>
                ) : null}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Enroll Articles Modal */}
      {enrollOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-lg rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-4 shadow-xl text-xs">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold">{t.extEnrollTitle}</h3>
              <button
                type="button"
                onClick={() => setEnrollOpen(false)}
                className="text-xs text-[var(--crivo-text-tertiary)] hover:text-[var(--crivo-text-primary)] cursor-pointer"
              >
                {t.close}
              </button>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-[11px] text-[var(--crivo-text-secondary)] mb-1">
                  {t.extEnrollSourceStage}
                </label>
                <select
                  value={enrollStage}
                  onChange={(e) => {
                    setEnrollStage(e.target.value as 'tiab' | 'fulltext');
                    setEnrollPreview(null);
                  }}
                  className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs"
                >
                  <option value="tiab">TIAB</option>
                  <option value="fulltext">Full-Text</option>
                </select>
              </div>
              <div>
                <label className="block text-[11px] text-[var(--crivo-text-secondary)] mb-1">
                  {t.extEnrollSelection}
                </label>
                <select
                  value={enrollSelection}
                  onChange={(e) => {
                    setEnrollSelection(e.target.value as 'included' | 'maybe' | 'label');
                    setEnrollPreview(null);
                  }}
                  className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs"
                >
                  <option value="included">Included</option>
                  <option value="maybe">Maybe</option>
                  <option value="label">Label</option>
                </select>
              </div>
            </div>

            {enrollSelection === 'label' && (
              <div>
                <input
                  type="text"
                  value={enrollLabel}
                  onChange={(e) => setEnrollLabel(e.target.value)}
                  placeholder="Label name..."
                  className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs"
                />
              </div>
            )}

            {enrollPreview && (
              <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 p-3 text-emerald-500 space-y-1">
                <div>
                  Eligible: <strong>{enrollPreview.eligible_count}</strong> · Already enrolled:{' '}
                  <strong>{enrollPreview.already_enrolled_count}</strong> · New to add:{' '}
                  <strong>{enrollPreview.eligible_articles.length}</strong>
                </div>
              </div>
            )}

            <div className="flex justify-end gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={() => void handlePreviewEnroll()}
                className="rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 cursor-pointer"
              >
                {t.extEnrollPreviewBtn}
              </button>
              <button
                type="button"
                disabled={busy || (enrollSelection === 'label' && !enrollLabel.trim())}
                onClick={() => void handleConfirmEnroll()}
                className="rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white px-3.5 py-1.5 font-semibold cursor-pointer"
              >
                {t.extEnrollConfirmBtn}
              </button>
            </div>
          </div>
        </div>
      )}

      {libraryAttachOpen && selectedStudy && (
        <LibraryAttachModal
          t={t}
          reviewId={review.id}
          articleId={selectedStudy.article.id}
          onClose={() => setLibraryAttachOpen(false)}
          onAttached={async () => {
            await loadStudiesAndSchema();
            setPdfOpen(true);
          }}
        />
      )}
    </div>
  );
};
