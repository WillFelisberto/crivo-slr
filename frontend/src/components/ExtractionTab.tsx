import React, { useCallback, useEffect, useState } from 'react';
import {
  BookOpen,
  Bot,
  CheckCircle2,
  ClipboardList,
  Download,
  FileText,
  Save,
  Sparkles,
} from 'lucide-react';
import type { Dictionary } from '../i18n';
import { transport, type SurfaceMode } from '../lib/transport';
import { LibraryAttachModal } from './LibraryAttachModal';
import { AttachmentsBar } from './AttachmentsBar';
import type {
  ArticleExtractionsView,
  ArticleFullTextResponse,
  ArticleScreeningView,
  ExtractionFieldValue,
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

export const ExtractionTab: React.FC<ExtractionTabProps> = ({
  t,
  review,
  surfaceMode,
}) => {
  const canEditSchema =
    review.my_role === 'owner' || review.my_role === 'collaborator';
  const canExtract = review.my_role !== 'viewer';
  const isOwner = review.my_role === 'owner';
  const hostCaps = transport.getHostCapabilities();

  const [schema, setSchema] = useState<ExtractionSchemaRecord | null>(null);
  const [selectedTemplates, setSelectedTemplates] = useState<ExtractionTemplateId[]>([
    'slr_matrix',
  ]);
  const [appendToExisting, setAppendToExisting] = useState(false);

  const [studies, setStudies] = useState<ArticleScreeningView[]>([]);
  const [selectedArticleId, setSelectedArticleId] = useState<string | null>(null);
  const [extView, setExtView] = useState<ArticleExtractionsView | null>(null);

  const [formValues, setFormValues] = useState<
    Record<string, { value: string; evidence_quote: string; evidence_page: string }>
  >({});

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
      const [sch, allItems] = await Promise.all([
        transport.getExtractionSchema(review.id),
        transport.queryWorkbench(review.id, { limit: 200 }),
      ]);
      setSchema(sch);
      const eligible = allItems.filter(
        (v) =>
          v.article.stage === 'included' ||
          v.article.stage === 'fulltext' ||
          v.my_tiab_decision?.decision === 'include'
      );
      const list = eligible.length > 0 ? eligible : allItems;
      setStudies(list);
      if (list.length > 0 && !selectedArticleId) {
        setSelectedArticleId(list[0].article.id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load extraction view.');
    }
  }, [review.id, selectedArticleId]);

  useEffect(() => {
    void loadStudiesAndSchema();
  }, [loadStudiesAndSchema]);

  const loadArticleExtractions = useCallback(async () => {
    if (!selectedArticleId) return;
    try {
      const view = await transport.getArticleExtractions(review.id, selectedArticleId);
      setExtView(view);
      const initial: Record<
        string,
        { value: string; evidence_quote: string; evidence_page: string }
      > = {};
      const sourceVals: Record<string, ExtractionFieldValue> =
        view.consensus_extraction?.values || view.my_extraction?.values || {};
      for (const f of view.schema_def?.fields || []) {
        const existing = sourceVals[f.id];
        initial[f.id] = {
          value: existing?.value != null ? String(existing.value) : '',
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
    studies.find((s) => s.article.id === selectedArticleId) ?? null;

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
      await loadArticleExtractions();
      setNotice(`Schema v${updated.version} saved (${updated.fields.length} fields).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to apply template.');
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

  const handleSaveExtraction = async (asConsensus: boolean) => {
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
            values
          )
        : await transport.submitExtraction(review.id, selectedArticleId, values);
      setNotice(
        asConsensus
          ? `Consensus saved (Quality: ${saved.quality_total_score ?? '-'})`
          : `Extraction saved (Quality: ${saved.quality_total_score ?? '-'})`
      );
      await loadArticleExtractions();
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
      const text = await transport.exportExtractionMatrixText(review.id, format, false);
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

  return (
    <div className="space-y-4">
      {/* Schema Templates & Matrix Export Bar */}
      <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <ClipboardList className="w-5 h-5 text-emerald-500" />
          <div>
            <h3 className="font-semibold text-sm">{t.extTitle}</h3>
            {schema && (
              <p className="text-[11px] text-[var(--crivo-text-tertiary)]">
                Schema v{schema.version} • {schema.fields.length} fields • Max Quality:{' '}
                {schema.max_quality_score}
              </p>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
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

      {/* 1-Click Templates Picker */}
      {canEditSchema && (
        <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex flex-wrap items-center gap-3">
            <span className="font-semibold flex items-center gap-1.5">
              <Sparkles className="w-3.5 h-3.5 text-amber-500" />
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

      {studies.length === 0 ? (
        <div className="rounded-xl border border-dashed border-[var(--crivo-border)] p-8 text-center text-xs text-[var(--crivo-text-secondary)]">
          {t.extNoStudies}
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          {/* Left: Study Selector */}
          <aside className="lg:col-span-3 rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-2 space-y-1 max-h-[72vh] overflow-y-auto">
            {studies.map((s) => (
              <button
                key={s.article.id}
                type="button"
                onClick={() => setSelectedArticleId(s.article.id)}
                className={`w-full text-left rounded-lg p-2.5 text-xs transition-colors cursor-pointer ${
                  selectedArticleId === s.article.id
                    ? 'bg-emerald-500/15 text-emerald-500 font-semibold'
                    : 'hover:bg-[var(--crivo-bg-tertiary)] text-[var(--crivo-text-secondary)]'
                }`}
              >
                <div className="line-clamp-2">{s.article.title}</div>
                <div className="mt-1 flex items-center justify-between text-[10px] opacity-75">
                  <span>{s.article.year ?? '-'}</span>
                  <span className="uppercase font-mono">{s.article.stage}</span>
                </div>
              </button>
            ))}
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
                  </div>
                </div>
              )}

              {!schema || schema.fields.length === 0 ? (
                <p className="text-xs text-[var(--crivo-text-secondary)] py-6 text-center">
                  {t.extNoSchema}
                </p>
              ) : (
                <div className="space-y-3 max-h-[55vh] overflow-y-auto pr-1">
                  {schema.fields.map((f) => {
                    const entry = formValues[f.id] ?? {
                      value: '',
                      evidence_quote: '',
                      evidence_page: '',
                    };
                    return (
                      <div
                        key={f.id}
                        className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-3 space-y-2 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <label className="font-semibold">{f.label}</label>
                          <span className="text-[10px] uppercase font-mono px-1.5 py-0.5 rounded bg-[var(--crivo-bg-tertiary)]">
                            {f.section}
                          </span>
                        </div>

                        {f.field_type === 'select' && f.options.length > 0 ? (
                          <select
                            disabled={!canExtract}
                            value={entry.value}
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
                        ) : (
                          <textarea
                            rows={f.field_type === 'textarea' ? 2 : 1}
                            disabled={!canExtract}
                            value={entry.value}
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
                            placeholder={t.wbQuotePlaceholder}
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
              )}

              {schema && schema.fields.length > 0 && canExtract && (
                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--crivo-border)]">
                  <div className="text-xs text-[var(--crivo-text-secondary)]">
                    {t.extQualityScore}:{' '}
                    <span className="font-bold text-emerald-500">
                      {extView?.my_extraction?.quality_total_score ?? '-'} /{' '}
                      {schema.max_quality_score}
                    </span>
                  </div>

                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleSaveExtraction(false)}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-3.5 py-2 text-xs font-semibold cursor-pointer"
                    >
                      <Save className="w-3.5 h-3.5" />
                      {t.extSaveMine}
                    </button>
                    {isOwner && !review.blind_mode && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleSaveExtraction(true)}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500 text-emerald-500 hover:bg-emerald-500/10 px-3.5 py-2 text-xs font-semibold cursor-pointer"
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
                          {pe.quality_total_score ?? '-'}
                        </div>
                        <div className="grid grid-cols-1 gap-1 text-[11px]">
                          {Object.entries(pe.values).map(([fid, fv]) => (
                            <div key={fid}>
                              <span className="font-mono text-emerald-500">{fid}:</span>{' '}
                              {String(fv.value ?? '-')}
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

      {libraryAttachOpen && selectedStudy && (
        <LibraryAttachModal
          t={t}
          reviewId={review.id}
          articleId={selectedStudy.article.id}
          onClose={() => setLibraryAttachOpen(false)}
          onAttached={async () => {
            const list = await transport.queryWorkbench(review.id, { limit: 200 });
            setStudies(
              list.filter(
                (v) =>
                  v.article.stage === 'included' ||
                  v.article.stage === 'fulltext' ||
                  v.my_tiab_decision?.decision === 'include'
              )
            );
            setPdfOpen(true);
          }}
        />
      )}
    </div>
  );
};
