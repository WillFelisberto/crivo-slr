import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileText,
  Lock,
  Save,
  ShieldCheck,
} from 'lucide-react';
import type { Dictionary, Locale } from '../i18n';
import { transport, type SurfaceMode } from '../lib/transport';
import { hasReviewPermission } from '../types/crivo';
import type {
  ArticleFullTextResponse,
  ArticleRobView,
  ArticleScreeningView,
  ReviewDetail,
  RobDomainDef,
  RobDomainJudgment,
  RobInstrumentKey,
  RobInstrumentSpec,
  RobResponseInput,
  RobSubmitRequest,
  RobSummaryItem,
} from '../types/crivo';

interface Props {
  t: Dictionary;
  locale: Locale;
  review: ReviewDetail;
  surfaceMode: SurfaceMode;
}

export const RiskOfBiasTab: React.FC<Props> = ({
  t,
  locale,
  review,
  surfaceMode,
}) => {
  const isPt = locale === 'pt-BR';
  const [instruments, setInstruments] = useState<RobInstrumentSpec[]>([]);
  const [instrumentKey, setInstrumentKey] = useState<RobInstrumentKey>('rob2');
  const [articles, setArticles] = useState<ArticleScreeningView[]>([]);
  const [summaryItems, setSummaryItems] = useState<RobSummaryItem[]>([]);
  const [selectedArticleId, setSelectedArticleId] = useState<string>('');
  const selectedArticleIdRef = useRef<string>('');
  selectedArticleIdRef.current = selectedArticleId;
  const [outcomeLabel, setOutcomeLabel] = useState<string>('');
  const [studyCategory, setStudyCategory] = useState<string>('quantitative_rct');

  const [robView, setRobView] = useState<ArticleRobView | null>(null);
  const [fulltext, setFulltext] = useState<ArticleFullTextResponse | null>(null);
  const [pdfBlobUrl, setPdfBlobUrl] = useState<string | null>(null);

  // Local editable form state
  const [responsesMap, setResponsesMap] = useState<Record<string, RobResponseInput>>({});
  const [domainJudgments, setDomainJudgments] = useState<Record<string, RobDomainJudgment>>({});
  const [finalOverall, setFinalOverall] = useState<string>('');
  const [notes, setNotes] = useState<string>('');

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const activeSpec = useMemo(
    () => instruments.find((i) => i.instrument_key === instrumentKey) ?? null,
    [instruments, instrumentKey]
  );

  const activeDomains: RobDomainDef[] = useMemo(() => {
    if (!activeSpec) return [];
    if (activeSpec.requires_study_category) {
      const cat = activeSpec.categories.find((c) => c.key === studyCategory);
      return cat?.domains ?? [];
    }
    return activeSpec.domains;
  }, [activeSpec, studyCategory]);

  const loadBootstrap = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [specs, page, sum] = await Promise.all([
        transport.listRobInstruments(),
        transport.queryWorkbenchPaginated(review.id, {
          screening_stage: 'fulltext',
          limit: 200,
          offset: 0,
        }),
        transport.listReviewRobSummary(review.id, instrumentKey),
      ]);
      setInstruments(specs);
      // Fallback to tiab active articles if fulltext stage has none yet
      let list = page.items;
      if (list.length === 0) {
        const tiabPage = await transport.queryWorkbenchPaginated(review.id, {
          screening_stage: 'tiab',
          limit: 200,
          offset: 0,
        });
        list = tiabPage.items;
      }
      setArticles(list);
      setSummaryItems(sum);
      const curId = selectedArticleIdRef.current;
      if (list.length > 0 && (!curId || !list.some((item) => item.article.id === curId))) {
        setSelectedArticleId(list[0].article.id);
      } else if (list.length === 0) {
        setSelectedArticleId('');
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, [review.id, instrumentKey]);

  useEffect(() => {
    setSelectedArticleId('');
  }, [review.id]);

  useEffect(() => {
    void loadBootstrap();
  }, [loadBootstrap]);

  const hydrateFormFromRecord = useCallback(
    (view: ArticleRobView) => {
      const source = view.my_assessment;
      const nextResp: Record<string, RobResponseInput> = {};
      if (source) {
        for (const r of source.responses) {
          nextResp[r.question_id] = {
            domain_id: r.domain_id,
            question_id: r.question_id,
            response_value: r.response_value,
            justification: r.justification,
            evidence_quote: r.evidence_quote,
            evidence_page: r.evidence_page ?? undefined,
          };
        }
        setDomainJudgments(source.domain_judgments ?? {});
        setFinalOverall(source.final_overall_judgment ?? '');
        setNotes(source.notes ?? '');
        if (source.study_category) {
          setStudyCategory(source.study_category);
        }
      } else {
        setDomainJudgments({});
        setFinalOverall('');
        setNotes('');
      }
      setResponsesMap(nextResp);
    },
    []
  );

  const loadArticleDetails = useCallback(async () => {
    if (!selectedArticleId) return;
    setError(null);
    try {
      const effectiveOutcome = instrumentKey === 'rob2' ? outcomeLabel.trim() : '';
      const [view, ft] = await Promise.all([
        transport.getArticleRob(
          review.id,
          selectedArticleId,
          instrumentKey,
          effectiveOutcome
        ),
        transport.getArticleFulltext(selectedArticleId).catch(() => null),
      ]);
      setRobView(view);
      hydrateFormFromRecord(view);
      setFulltext(ft);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [review.id, selectedArticleId, instrumentKey, outcomeLabel, hydrateFormFromRecord]);

  useEffect(() => {
    void loadArticleDetails();
  }, [loadArticleDetails]);

  useEffect(() => {
    let active = true;
    let createdUrl: string | null = null;
    setPdfBlobUrl(null);
    if (!selectedArticleId || surfaceMode !== 'web' || !fulltext?.page_count) {
      return;
    }
    transport
      .fetchPdfBlobUrl(selectedArticleId)
      .then((blobUrl) => {
        if (!active) {
          if (blobUrl) URL.revokeObjectURL(blobUrl);
          return;
        }
        createdUrl = blobUrl;
        setPdfBlobUrl(blobUrl);
      })
      .catch(() => undefined);
    return () => {
      active = false;
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [selectedArticleId, surfaceMode, fulltext?.page_count]);

  const setQuestionField = (
    domainId: string,
    questionId: string,
    patch: Partial<RobResponseInput>
  ) => {
    setResponsesMap((prev) => {
      const current = prev[questionId] ?? {
        domain_id: domainId,
        question_id: questionId,
        response_value: '',
        justification: '',
        evidence_quote: '',
      };
      return {
        ...prev,
        [questionId]: { ...current, ...patch, domain_id: domainId, question_id: questionId },
      };
    });
  };

  const buildPayload = (markComplete: boolean): RobSubmitRequest => ({
    instrument_key: instrumentKey,
    outcome_label: instrumentKey === 'rob2' ? outcomeLabel.trim() : '',
    study_category: activeSpec?.requires_study_category ? studyCategory : null,
    responses: Object.values(responsesMap),
    domain_judgments: domainJudgments,
    final_overall_judgment: finalOverall.trim() || null,
    notes,
    mark_complete: markComplete,
  });

  const handleSave = async (markComplete: boolean, asConsensus = false) => {
    if (!selectedArticleId) return;
    setSaving(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const payload = buildPayload(markComplete);
      if (asConsensus) {
        await transport.saveRobConsolidation(review.id, selectedArticleId, payload);
      } else {
        await transport.submitRobAssessment(review.id, selectedArticleId, payload);
      }
      await loadArticleDetails();
      const updatedSum = await transport.listReviewRobSummary(review.id, instrumentKey);
      setSummaryItems(updatedSum);
      setSuccessMsg(
        asConsensus
          ? t.robSaveConsensusBtn
          : markComplete
            ? t.robMarkCompleteBtn
            : t.robSavePartialBtn
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  const handleExport = async (fmt: 'csv' | 'json') => {
    try {
      const content = await transport.exportRobAssessments(review.id, fmt, instrumentKey);
      const filename = `crivo_rob_${review.id}.${fmt}`;
      const blob = new Blob([content], {
        type: fmt === 'json' ? 'application/json;charset=utf-8' : 'text/csv;charset=utf-8',
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const canConsolidate =
    !review.blind_mode && hasReviewPermission(review.my_role, 'toggle_blind_and_resolve');

  const summaryByArticle = useMemo(() => {
    const map = new Map<string, RobSummaryItem>();
    for (const item of summaryItems) {
      if (!map.has(item.article_id)) map.set(item.article_id, item);
    }
    return map;
  }, [summaryItems]);

  return (
    <div className="space-y-4">
      {/* Header & Controls */}
      <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-bold flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-teal-600 dark:text-teal-400" />
            {t.robTitle}
          </h2>
          <p className="text-xs text-[var(--crivo-text-secondary)] mt-0.5">{t.robSubtitle}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="text-xs font-medium text-[var(--crivo-text-secondary)]">
            {t.robInstrumentLabel}:
          </label>
          <select
            value={instrumentKey}
            onChange={(e) => setInstrumentKey(e.target.value as RobInstrumentKey)}
            className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5 text-xs font-medium"
          >
            <option value="rob2">Cochrane RoB 2 (2019)</option>
            <option value="mmat">MMAT (2018)</option>
            <option value="nos_cohort">Newcastle-Ottawa (Cohort)</option>
            <option value="nos_case_control">Newcastle-Ottawa (Case-Control)</option>
          </select>

          <button
            type="button"
            onClick={() => void handleExport('csv')}
            className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-2.5 py-1.5 text-xs font-medium hover:border-emerald-500 cursor-pointer"
          >
            <Download className="w-3.5 h-3.5" />
            {t.robExportCsv}
          </button>
          <button
            type="button"
            onClick={() => void handleExport('json')}
            className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-2.5 py-1.5 text-xs font-medium hover:border-emerald-500 cursor-pointer"
          >
            <Download className="w-3.5 h-3.5" />
            {t.robExportJson}
          </button>
        </div>
      </div>

      {/* Instrument Provenance & Algorithmic Disclaimer */}
      {activeSpec && (
        <div className="rounded-xl border border-amber-500/30 bg-amber-500/5 px-4 py-2.5 text-xs space-y-1">
          <div className="font-semibold text-[var(--crivo-text-primary)]">
            {activeSpec.name} (v{activeSpec.version}) — {t.robLicenseLabel}:{' '}
            <span className="font-normal text-[var(--crivo-text-secondary)]">
              {activeSpec.reference_citation} | {activeSpec.license_note}
            </span>
          </div>
          <div className="text-amber-700 dark:text-amber-300">
            {isPt ? activeSpec.algorithm_disclaimer_pt : activeSpec.algorithm_disclaimer}
          </div>
        </div>
      )}

      {review.blind_mode && (
        <div className="rounded-xl border border-indigo-500/30 bg-indigo-500/5 px-4 py-2 text-xs flex items-center gap-2 text-indigo-700 dark:text-indigo-300">
          <Lock className="w-3.5 h-3.5 shrink-0" />
          <span>{t.robBlindNotice}</span>
        </div>
      )}

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-600 dark:text-rose-300">
          {error}
        </div>
      )}
      {successMsg && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-700 dark:text-emerald-300 flex items-center gap-1.5">
          <CheckCircle2 className="w-3.5 h-3.5" />
          <span>{successMsg}</span>
        </div>
      )}

      {loading && articles.length === 0 ? (
        <div className="text-xs text-[var(--crivo-text-secondary)] py-6">{t.loading}</div>
      ) : articles.length === 0 ? (
        <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-6 text-xs text-[var(--crivo-text-secondary)]">
          {t.robNoArticles}
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          {/* Left sidebar: article list */}
          <div className="lg:col-span-3 rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-3 space-y-2 max-h-[75vh] overflow-y-auto">
            {articles.map((item) => {
              const s = summaryByArticle.get(item.article.id);
              const isSelected = item.article.id === selectedArticleId;
              return (
                <button
                  key={item.article.id}
                  type="button"
                  onClick={() => {
                    setSelectedArticleId(item.article.id);
                    setSuccessMsg(null);
                  }}
                  className={`w-full text-left rounded-lg border p-2.5 text-xs transition-colors cursor-pointer ${
                    isSelected
                      ? 'border-teal-600 bg-teal-600/10'
                      : 'border-[var(--crivo-border)] hover:border-teal-500/50'
                  }`}
                >
                  <div className="font-semibold line-clamp-2">{item.article.title}</div>
                  <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px]">
                    <span className="rounded px-1.5 py-0.5 bg-[var(--crivo-bg-tertiary)]">
                      {s?.my_status ?? 'not_started'}
                    </span>
                    {s?.my_final_judgment && (
                      <span className="rounded px-1.5 py-0.5 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300">
                        {s.my_final_judgment}
                      </span>
                    )}
                    {!review.blind_mode && s?.has_unmatched_answers && (
                      <span className="rounded px-1.5 py-0.5 bg-amber-500/20 text-amber-700 dark:text-amber-300">
                        unmatched
                      </span>
                    )}
                  </div>
                </button>
              );
            })}
          </div>

          {/* Center: Instrument form */}
          <div className="lg:col-span-5 space-y-4 max-h-[75vh] overflow-y-auto pr-1">
            {!selectedArticleId ? (
              <div className="rounded-xl border border-[var(--crivo-border)] p-4 text-xs text-[var(--crivo-text-secondary)]">
                {t.robSelectArticle}
              </div>
            ) : (
              <>
                {/* Outcome / Category bar */}
                <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-3 space-y-3">
                  {activeSpec?.requires_outcome && (
                    <div>
                      <label className="block text-xs font-semibold mb-1">
                        {t.robOutcomeLabel}
                      </label>
                      <input
                        type="text"
                        value={outcomeLabel}
                        onChange={(e) => setOutcomeLabel(e.target.value)}
                        placeholder={t.robOutcomePlaceholder}
                        className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5 text-xs"
                      />
                      {robView && robView.existing_outcomes.length > 0 && (
                        <div className="mt-1.5 flex flex-wrap gap-1">
                          {robView.existing_outcomes.map((o) => (
                            <button
                              key={o}
                              type="button"
                              onClick={() => setOutcomeLabel(o)}
                              className="rounded px-2 py-0.5 text-[10px] border border-[var(--crivo-border)] hover:border-teal-500 cursor-pointer"
                            >
                              {o}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  {activeSpec?.requires_study_category && (
                    <div>
                      <label className="block text-xs font-semibold mb-1">
                        {t.robCategoryLabel}
                      </label>
                      <select
                        value={studyCategory}
                        onChange={(e) => setStudyCategory(e.target.value)}
                        className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5 text-xs"
                      >
                        {activeSpec.categories.map((c) => (
                          <option key={c.key} value={c.key}>
                            {isPt ? c.label_pt : c.label}
                          </option>
                        ))}
                      </select>
                    </div>
                  )}

                  {robView?.my_assessment && (
                    <div className="flex flex-wrap items-center gap-2 text-[11px] text-[var(--crivo-text-secondary)]">
                      <span>
                        Status: <strong>{robView.my_assessment.status}</strong>
                      </span>
                      {robView.my_assessment.suggested_overall_judgment && (
                        <span>
                          | {t.robSuggestedLabel}:{' '}
                          <strong>{robView.my_assessment.suggested_overall_judgment}</strong>
                        </span>
                      )}
                      {robView.my_assessment.score_total !== null &&
                        robView.my_assessment.score_total !== undefined && (
                          <span>
                            | Score:{' '}
                            <strong>
                              {robView.my_assessment.score_total}/{robView.my_assessment.score_max}
                            </strong>
                          </span>
                        )}
                    </div>
                  )}
                </div>

                {/* Domains & Questions */}
                {activeDomains.map((dom) => {
                  const domSuggestion =
                    robView?.my_assessment?.domain_judgments?.[dom.id]?.suggested_judgment;
                  const domFinal = domainJudgments[dom.id]?.final_judgment ?? '';
                  return (
                    <div
                      key={dom.id}
                      className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-3 space-y-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--crivo-border)] pb-2">
                        <h3 className="text-xs font-bold">
                          {isPt ? dom.title_pt : dom.title}
                        </h3>
                        {domSuggestion && (
                          <span className="rounded px-2 py-0.5 text-[10px] font-semibold bg-teal-500/15 text-teal-700 dark:text-teal-300">
                            {t.robSuggestedLabel}: {domSuggestion}
                          </span>
                        )}
                      </div>

                      {dom.questions.map((q) => {
                        const val = responsesMap[q.id];
                        return (
                          <div
                            key={q.id}
                            className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-2.5 space-y-2"
                          >
                            <div className="text-xs font-medium">
                              <span className="font-mono text-teal-600 dark:text-teal-400 mr-1.5">
                                {q.id}
                              </span>
                              {isPt ? q.prompt_pt : q.prompt}
                            </div>
                            {(q.conditional_note || q.conditional_note_pt) && (
                              <div className="text-[10px] text-[var(--crivo-text-secondary)]">
                                {isPt ? q.conditional_note_pt : q.conditional_note}
                              </div>
                            )}
                            <div className="flex flex-wrap gap-1.5">
                              {q.options.map((opt) => {
                                const selected = val?.response_value === opt.value;
                                return (
                                  <button
                                    key={opt.value}
                                    type="button"
                                    onClick={() =>
                                      setQuestionField(dom.id, q.id, {
                                        response_value: opt.value,
                                      })
                                    }
                                    className={`rounded-md border px-2 py-1 text-[11px] font-medium cursor-pointer ${
                                      selected
                                        ? 'border-teal-600 bg-teal-600 text-white'
                                        : 'border-[var(--crivo-border)] hover:border-teal-500'
                                    }`}
                                  >
                                    {isPt ? opt.label_pt : opt.label}
                                  </button>
                                );
                              })}
                            </div>
                            <div className="grid grid-cols-1 sm:grid-cols-12 gap-1.5">
                              <input
                                type="text"
                                value={val?.justification ?? ''}
                                onChange={(e) =>
                                  setQuestionField(dom.id, q.id, {
                                    justification: e.target.value,
                                  })
                                }
                                placeholder={t.robJustificationPlaceholder}
                                className="sm:col-span-5 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2 py-1 text-[11px]"
                              />
                              <input
                                type="text"
                                value={val?.evidence_quote ?? ''}
                                onChange={(e) =>
                                  setQuestionField(dom.id, q.id, {
                                    evidence_quote: e.target.value,
                                  })
                                }
                                placeholder={t.robEvidencePlaceholder}
                                className="sm:col-span-5 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2 py-1 text-[11px]"
                              />
                              <input
                                type="number"
                                min={1}
                                value={val?.evidence_page ?? ''}
                                onChange={(e) =>
                                  setQuestionField(dom.id, q.id, {
                                    evidence_page: e.target.value
                                      ? Number(e.target.value)
                                      : undefined,
                                  })
                                }
                                placeholder={t.robPagePlaceholder}
                                className="sm:col-span-2 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2 py-1 text-[11px]"
                              />
                            </div>
                          </div>
                        );
                      })}

                      {activeSpec && activeSpec.overall_options.length > 0 && (
                        <div className="flex items-center gap-2 pt-1">
                          <label className="text-[11px] font-medium text-[var(--crivo-text-secondary)]">
                            {t.robFinalJudgmentLabel} ({dom.id}):
                          </label>
                          <select
                            value={domFinal}
                            onChange={(e) =>
                              setDomainJudgments((prev) => ({
                                ...prev,
                                [dom.id]: {
                                  domain_id: dom.id,
                                  suggested_judgment: domSuggestion ?? null,
                                  final_judgment: e.target.value || null,
                                  justification: prev[dom.id]?.justification ?? '',
                                  evidence_quote: prev[dom.id]?.evidence_quote ?? '',
                                  evidence_page: prev[dom.id]?.evidence_page ?? null,
                                },
                              }))
                            }
                            className="rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2 py-1 text-[11px]"
                          >
                            <option value="">--</option>
                            {activeSpec.overall_options.map((opt) => (
                              <option key={opt} value={opt}>
                                {opt}
                              </option>
                            ))}
                          </select>
                        </div>
                      )}
                    </div>
                  );
                })}

                {/* Overall Judgment & Actions */}
                <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-3 space-y-3">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    <div>
                      <label className="block text-xs font-semibold mb-1">
                        {t.robFinalJudgmentLabel} (Overall)
                      </label>
                      <select
                        value={finalOverall}
                        onChange={(e) => setFinalOverall(e.target.value)}
                        className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5 text-xs"
                      >
                        <option value="">--</option>
                        {(activeSpec?.overall_options ?? []).map((opt) => (
                          <option key={opt} value={opt}>
                            {opt}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-xs font-semibold mb-1">
                        {t.robNotesLabel}
                      </label>
                      <input
                        type="text"
                        value={notes}
                        onChange={(e) => setNotes(e.target.value)}
                        className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5 text-xs"
                      />
                    </div>
                  </div>

                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => void handleSave(false, false)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 text-xs font-semibold hover:border-teal-500 cursor-pointer disabled:opacity-50"
                    >
                      <Save className="w-3.5 h-3.5" />
                      {t.robSavePartialBtn}
                    </button>
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => void handleSave(true, false)}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 hover:bg-teal-800 text-white px-3 py-1.5 text-xs font-semibold cursor-pointer disabled:opacity-50"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      {t.robMarkCompleteBtn}
                    </button>
                    {canConsolidate && (
                      <button
                        type="button"
                        disabled={saving}
                        onClick={() => void handleSave(true, true)}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-700 hover:bg-indigo-800 text-white px-3 py-1.5 text-xs font-semibold cursor-pointer disabled:opacity-50"
                      >
                        <ShieldCheck className="w-3.5 h-3.5" />
                        {t.robSaveConsensusBtn}
                      </button>
                    )}
                  </div>
                </div>

                {/* Unmatched Answers & Peer Comparison (Blind Mode OFF only) */}
                {!review.blind_mode && robView && (
                  <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-3 space-y-2">
                    {robView.unmatched_answers.length > 0 && (
                      <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-2.5 space-y-1">
                        <div className="text-xs font-bold flex items-center gap-1.5 text-amber-700 dark:text-amber-300">
                          <AlertTriangle className="w-3.5 h-3.5" />
                          {t.robUnmatchedTitle} ({robView.unmatched_answers.length})
                        </div>
                        {robView.unmatched_answers.map((u, idx) => (
                          <div key={idx} className="text-[11px]">
                            <span className="font-mono font-semibold">
                              {u.domain_id}
                              {u.question_id ? ` / ${u.question_id}` : ''}:
                            </span>{' '}
                            {Object.entries(u.assessor_values)
                              .map(([who, v]) => `@${who}=${v}`)
                              .join(' vs ')}
                          </div>
                        ))}
                      </div>
                    )}

                    {robView.peer_assessments.length > 0 && (
                      <div className="space-y-1.5">
                        <div className="text-xs font-bold">{t.robPeerAssessmentsTitle}</div>
                        {robView.peer_assessments.map((p) => (
                          <div
                            key={p.id}
                            className="rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-2 text-[11px]"
                          >
                            <span className="font-semibold">
                              @{p.assessor_username ?? p.assessor_id}
                            </span>{' '}
                            — {p.status} —{' '}
                            <strong>
                              {p.final_overall_judgment ??
                                p.suggested_overall_judgment ??
                                '-'}
                            </strong>
                          </div>
                        ))}
                      </div>
                    )}

                    {robView.consensus_assessment && (
                      <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 p-2 text-[11px]">
                        <strong>{t.robConsolidationTitle}:</strong>{' '}
                        {robView.consensus_assessment.final_overall_judgment ??
                          robView.consensus_assessment.suggested_overall_judgment ??
                          robView.consensus_assessment.status}
                      </div>
                    )}
                  </div>
                )}
              </>
            )}
          </div>

          {/* Right pane: Side-by-side PDF / Fulltext */}
          <div className="lg:col-span-4 rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-3 flex flex-col max-h-[75vh]">
            <div className="text-xs font-bold flex items-center gap-1.5 mb-2">
              <FileText className="w-3.5 h-3.5 text-teal-600 dark:text-teal-400" />
              PDF / Fulltext
            </div>
            {pdfBlobUrl ? (
              <iframe
                title="Article PDF"
                src={pdfBlobUrl}
                className="w-full flex-1 rounded-lg border border-[var(--crivo-border)] bg-white"
              />
            ) : fulltext && fulltext.pages.length > 0 ? (
              <div className="flex-1 overflow-y-auto space-y-2 text-xs">
                {fulltext.pages.map((pg) => (
                  <div
                    key={pg.page}
                    className="rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-2"
                  >
                    <div className="text-[10px] font-mono text-[var(--crivo-text-secondary)] mb-1">
                      Page {pg.page}
                    </div>
                    <p className="whitespace-pre-wrap text-[11px] leading-relaxed">
                      {pg.text}
                    </p>
                  </div>
                ))}
              </div>
            ) : (
              <div className="text-xs text-[var(--crivo-text-secondary)] py-6 text-center">
                No PDF attached to this article yet.
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
