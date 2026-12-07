import React, { useCallback, useEffect, useState } from 'react';
import {
  Bot,
  Check,
  FileSearch,
  HelpCircle,
  Play,
  Settings2,
  Sparkles,
  X,
} from 'lucide-react';
import type { Dictionary } from '../i18n';
import { transport } from '../lib/transport';
import { hasReviewPermission } from '../types/crivo';
import type {
  AiAnalyzerResult,
  AiCorpusAnswerResult,
  AiExtractionSuggestionRecord,
  AiHelpResponse,
  AiProviderConfig,
  AiReviewerBatchResult,
  AiRunRecord,
  ArticleScreeningView,
  ReviewDetail,
  ScreeningStage,
} from '../types/crivo';

interface ResearchPilotTabProps {
  t: Dictionary;
  review: ReviewDetail;
}

type RpMode = 'analyzer' | 'reviewer' | 'corpus' | 'extract' | 'help';

export const ResearchPilotTab: React.FC<ResearchPilotTabProps> = ({ t, review }) => {
  const canScreen = hasReviewPermission(review.my_role, 'screen_and_extract');
  const canEditConfig = hasReviewPermission(review.my_role, 'edit_protocol');

  const [mode, setMode] = useState<RpMode>('analyzer');
  const [articles, setArticles] = useState<ArticleScreeningView[]>([]);
  const [selectedArticleId, setSelectedArticleId] = useState('');
  const [selectedCorpusIds, setSelectedCorpusIds] = useState<string[]>([]);
  const [stage, setStage] = useState<ScreeningStage>('tiab');
  const [batchLimit, setBatchLimit] = useState(10);

  const [analyzerResult, setAnalyzerResult] = useState<AiAnalyzerResult | null>(null);
  const [reviewerResult, setReviewerResult] = useState<AiReviewerBatchResult | null>(null);
  const [corpusQuestion, setCorpusQuestion] = useState('');
  const [corpusResult, setCorpusResult] = useState<AiCorpusAnswerResult | null>(null);
  const [suggestions, setSuggestions] = useState<AiExtractionSuggestionRecord[]>([]);
  const [editedValues, setEditedValues] = useState<Record<string, string>>({});
  const [helpQuestion, setHelpQuestion] = useState('');
  const [helpResult, setHelpResult] = useState<AiHelpResponse | null>(null);
  const [aiRuns, setAiRuns] = useState<AiRunRecord[]>([]);
  const [config, setConfig] = useState<AiProviderConfig>({
    provider: 'local_heuristic',
    model_name: 'crivo-local-researchpilot-v1',
    base_url: null,
    api_key_env: 'CRIVO_AI_API_KEY',
    timeout_seconds: 20,
    max_retries: 1,
    max_tokens: 1200,
    temperature: 0,
  });

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadContext = useCallback(async () => {
    try {
      const [pageRes, cfg, runs] = await Promise.all([
        transport.queryWorkbenchPaginated(review.id, { limit: 50, offset: 0 }),
        transport.getAiConfig(review.id),
        transport.listAiRuns(review.id),
      ]);
      setArticles(pageRes.items);
      if (pageRes.items.length > 0) {
        setSelectedArticleId((prev) => prev || pageRes.items[0].article.id);
      }
      setConfig(cfg);
      setAiRuns(runs);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [review.id]);

  useEffect(() => {
    void loadContext();
  }, [loadContext]);

  const loadSuggestions = useCallback(async (articleId: string) => {
    if (!articleId) return;
    try {
      const rows = await transport.listAiExtractionSuggestions(review.id, articleId);
      setSuggestions(rows);
    } catch (err) {
      setSuggestions([]);
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [review.id]);

  useEffect(() => {
    if (mode === 'extract' && selectedArticleId) {
      void loadSuggestions(selectedArticleId);
    }
  }, [mode, selectedArticleId, loadSuggestions]);

  const refreshRuns = async () => {
    const runs = await transport.listAiRuns(review.id);
    setAiRuns(runs);
  };

  const handleAnalyze = async () => {
    if (!selectedArticleId) return;
    setBusy(true);
    setError(null);
    try {
      const res = await transport.runAiAnalyzer(review.id, selectedArticleId, stage);
      setAnalyzerResult(res);
      await refreshRuns();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleRunReviewer = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await transport.runAiReviewer(review.id, stage, batchLimit);
      setReviewerResult(res);
      await refreshRuns();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleCorpusQuery = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!corpusQuestion.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await transport.runAiReviewArticles(
        review.id,
        corpusQuestion.trim(),
        selectedCorpusIds
      );
      setCorpusResult(res);
      await refreshRuns();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleAutoExtract = async () => {
    if (!selectedArticleId) return;
    setBusy(true);
    setError(null);
    try {
      const res = await transport.runAiAutoExtraction(review.id, selectedArticleId);
      setSuggestions(res.suggestions);
      await refreshRuns();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleDecideSuggestion = async (
    s: AiExtractionSuggestionRecord,
    action: 'accept' | 'reject'
  ) => {
    setBusy(true);
    setError(null);
    try {
      const edited = editedValues[s.id];
      const updated = await transport.decideAiExtractionSuggestion(
        review.id,
        s.id,
        action,
        action === 'accept' && edited !== undefined && edited !== '' ? edited : undefined
      );
      setSuggestions((prev) => prev.map((x) => (x.id === s.id ? updated : x)));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleHelp = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!helpQuestion.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await transport.runAiHelp(review.id, helpQuestion.trim());
      setHelpResult(res);
      await refreshRuns();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleSaveConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const saved = await transport.updateAiConfig(review.id, config);
      setConfig(saved);
      setNotice('OK');
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="p-6 max-w-6xl mx-auto space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold flex items-center gap-2">
            <Sparkles className="w-5 h-5 text-emerald-500" />
            {t.rpTitle}
          </h2>
          <p className="text-xs text-[var(--crivo-text-secondary)]">{t.rpSubtitle}</p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {(
            [
              ['analyzer', t.rpTabAnalyzer],
              ['reviewer', t.rpTabReviewer],
              ['corpus', t.rpTabCorpus],
              ['extract', t.rpTabAutoExtract],
              ['help', t.rpTabHelp],
            ] as Array<[RpMode, string]>
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setMode(id)}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${
                mode === id
                  ? 'border-emerald-500 bg-emerald-500/15 text-emerald-500'
                  : 'border-[var(--crivo-border)] hover:border-emerald-500/50'
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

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

      {(mode === 'analyzer' || mode === 'extract') && (
        <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-4 flex flex-wrap items-center gap-3">
          <label className="text-xs font-semibold">{t.rpSelectArticle}:</label>
          <select
            value={selectedArticleId}
            onChange={(e) => setSelectedArticleId(e.target.value)}
            className="flex-1 min-w-[260px] rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-1.5 text-xs"
          >
            {articles.map((a) => (
              <option key={a.article.id} value={a.article.id}>
                {a.article.title}
              </option>
            ))}
          </select>
          {mode === 'analyzer' && (
            <>
              <select
                value={stage}
                onChange={(e) => setStage(e.target.value as ScreeningStage)}
                className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5 text-xs"
              >
                <option value="tiab">TIAB</option>
                <option value="fulltext">Full-Text</option>
              </select>
              <button
                type="button"
                disabled={busy || !selectedArticleId}
                onClick={() => void handleAnalyze()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white px-3.5 py-1.5 text-xs font-semibold cursor-pointer"
              >
                <FileSearch className="w-3.5 h-3.5" />
                {t.rpRunAnalyzer}
              </button>
            </>
          )}
          {mode === 'extract' && (
            <button
              type="button"
              disabled={busy || !selectedArticleId || !canScreen}
              onClick={() => void handleAutoExtract()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white px-3.5 py-1.5 text-xs font-semibold cursor-pointer"
            >
              <Sparkles className="w-3.5 h-3.5" />
              {t.rpRunAutoExtract}
            </button>
          )}
        </div>
      )}

      {mode === 'analyzer' && analyzerResult && (
        <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="px-2.5 py-0.5 rounded-full text-xs font-bold uppercase bg-emerald-500/15 text-emerald-500">
                {analyzerResult.suggested_decision}
              </span>
              <span className="text-xs text-[var(--crivo-text-tertiary)]">
                {Math.round(analyzerResult.confidence * 100)}% • {analyzerResult.model_name}
              </span>
            </div>
            <span className="font-mono text-[11px] text-[var(--crivo-text-tertiary)]">
              run: {analyzerResult.ai_run_id}
            </span>
          </div>
          <p className="text-xs leading-relaxed">{analyzerResult.summary}</p>
          {analyzerResult.criteria_evaluations.length > 0 && (
            <div className="space-y-2">
              {analyzerResult.criteria_evaluations.map((ev, idx) => (
                <div
                  key={`${ev.code}-${idx}`}
                  className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-3 text-xs space-y-1"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">
                      {ev.code} — {ev.text}
                    </span>
                    <span className="px-2 py-0.5 rounded bg-[var(--crivo-bg-tertiary)] font-mono uppercase text-[10px]">
                      {ev.status}
                    </span>
                  </div>
                  <p className="text-[var(--crivo-text-secondary)]">{ev.rationale}</p>
                  {ev.evidence_quote && (
                    <blockquote className="border-l-2 border-emerald-500 pl-2 italic text-[11px] text-[var(--crivo-text-secondary)]">
                      “{ev.evidence_quote}”
                      {ev.evidence_page ? ` (p. ${ev.evidence_page})` : ''}
                    </blockquote>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {mode === 'reviewer' && (
        <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-4">
          <div className="flex flex-wrap items-center gap-3">
            <select
              value={stage}
              onChange={(e) => setStage(e.target.value as ScreeningStage)}
              className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5 text-xs"
            >
              <option value="tiab">TIAB</option>
              <option value="fulltext">Full-Text</option>
            </select>
            <input
              type="number"
              min={1}
              max={50}
              value={batchLimit}
              onChange={(e) => setBatchLimit(Number(e.target.value) || 10)}
              className="w-20 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5 text-xs"
            />
            <button
              type="button"
              disabled={busy || !canScreen}
              onClick={() => void handleRunReviewer()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white px-4 py-1.5 text-xs font-semibold cursor-pointer"
            >
              <Play className="w-3.5 h-3.5" />
              {t.rpRunQueue}
            </button>
          </div>
          {reviewerResult && (
            <div className="space-y-2 text-xs">
              <div className="font-semibold flex items-center gap-2">
                <Bot className="w-4 h-4 text-emerald-500" />
                {reviewerResult.reviewer_username} — {reviewerResult.processed_count} artigo(s)
              </div>
              {reviewerResult.items.map((it) => (
                <div
                  key={it.article_id}
                  className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-2.5 flex items-center justify-between gap-2"
                >
                  <span className="font-mono text-[11px]">{it.article_id}</span>
                  <span className="px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-500 font-semibold uppercase">
                    {it.blind_redacted ? 'BLIND' : it.decision ?? '—'}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {mode === 'corpus' && (
        <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-4">
          <form onSubmit={handleCorpusQuery} className="flex flex-wrap gap-2">
            <input
              type="text"
              value={corpusQuestion}
              onChange={(e) => setCorpusQuestion(e.target.value)}
              placeholder={t.rpAskCorpusPlaceholder}
              className="flex-1 min-w-[260px] rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs"
            />
            <button
              type="submit"
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-4 py-2 text-xs font-semibold cursor-pointer"
            >
              <Sparkles className="w-3.5 h-3.5" />
              {t.rpAskCorpus}
            </button>
          </form>
          <div className="max-h-36 overflow-y-auto flex flex-wrap gap-1.5">
            {articles.slice(0, 20).map((a) => {
              const checked = selectedCorpusIds.includes(a.article.id);
              return (
                <button
                  key={a.article.id}
                  type="button"
                  onClick={() =>
                    setSelectedCorpusIds((prev) =>
                      checked ? prev.filter((x) => x !== a.article.id) : [...prev, a.article.id]
                    )
                  }
                  className={`px-2 py-1 rounded text-[11px] border cursor-pointer truncate max-w-[260px] ${
                    checked
                      ? 'border-emerald-500 bg-emerald-500/15 text-emerald-500'
                      : 'border-[var(--crivo-border)]'
                  }`}
                >
                  {a.article.title}
                </button>
              );
            })}
          </div>
          {corpusResult && (
            <div className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-4 space-y-3 text-xs">
              <p className="whitespace-pre-wrap leading-relaxed">{corpusResult.answer}</p>
              {corpusResult.citations.map((c, idx) => (
                <div key={`${c.article_id}-${idx}`} className="border-l-2 border-emerald-500 pl-2.5 text-[11px]">
                  <div className="font-semibold">{c.article_title}</div>
                  <div className="italic text-[var(--crivo-text-secondary)]">
                    “{c.quote}”{c.page ? ` (p. ${c.page})` : ''}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {mode === 'extract' && (
        <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-3">
          {suggestions.length === 0 ? (
            <p className="text-xs text-[var(--crivo-text-tertiary)]">—</p>
          ) : (
            suggestions.map((s) => (
              <div
                key={s.id}
                className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-3 text-xs space-y-2"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono font-semibold">{s.field_id}</span>
                  <span className="px-2 py-0.5 rounded bg-[var(--crivo-bg-tertiary)] uppercase text-[10px]">
                    {s.status} • {Math.round(s.confidence * 100)}%
                  </span>
                </div>
                <input
                  type="text"
                  value={
                    editedValues[s.id] !== undefined
                      ? editedValues[s.id]
                      : String(s.suggested_value ?? '')
                  }
                  onChange={(e) =>
                    setEditedValues((prev) => ({ ...prev, [s.id]: e.target.value }))
                  }
                  className="w-full rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2.5 py-1.5 text-xs"
                />
                {s.evidence_quote && (
                  <blockquote className="border-l-2 border-emerald-500 pl-2 italic text-[11px] text-[var(--crivo-text-secondary)]">
                    “{s.evidence_quote}”
                    {s.evidence_page ? ` (p. ${s.evidence_page})` : ''}
                  </blockquote>
                )}
                {canScreen && s.status === 'suggested' && (
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleDecideSuggestion(s, 'accept')}
                      className="inline-flex items-center gap-1 rounded bg-emerald-600 hover:bg-emerald-500 text-white px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                    >
                      <Check className="w-3 h-3" />
                      {t.rpAccept}
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleDecideSuggestion(s, 'reject')}
                      className="inline-flex items-center gap-1 rounded border border-rose-500/40 text-rose-500 hover:bg-rose-500/10 px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                    >
                      <X className="w-3 h-3" />
                      {t.rpReject}
                    </button>
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      )}

      {mode === 'help' && (
        <div className="space-y-4">
          <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-3">
            <form onSubmit={handleHelp} className="flex flex-wrap gap-2">
              <input
                type="text"
                value={helpQuestion}
                onChange={(e) => setHelpQuestion(e.target.value)}
                placeholder="Ex: Como funciona o True Blind Mode?"
                className="flex-1 min-w-[240px] rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs"
              />
              <button
                type="submit"
                disabled={busy}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-4 py-2 text-xs font-semibold cursor-pointer"
              >
                <HelpCircle className="w-3.5 h-3.5" />
                Help Center
              </button>
            </form>
            {helpResult && (
              <div className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-3 text-xs space-y-1">
                <p>{helpResult.answer}</p>
                <div className="text-[11px] text-[var(--crivo-text-tertiary)]">
                  {helpResult.sources.join(' • ')}
                </div>
              </div>
            )}
          </div>

          {canEditConfig && (
            <form
              onSubmit={handleSaveConfig}
              className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-3 text-xs"
            >
              <div className="font-semibold flex items-center gap-2">
                <Settings2 className="w-4 h-4 text-emerald-500" />
                Provider Config (Secrets stay in environment variables)
              </div>
              <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
                <select
                  value={config.provider}
                  onChange={(e) =>
                    setConfig({
                      ...config,
                      provider: e.target.value as AiProviderConfig['provider'],
                    })
                  }
                  className="rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5"
                >
                  <option value="local_heuristic">local_heuristic</option>
                  <option value="openai_compatible">openai_compatible</option>
                </select>
                <input
                  type="text"
                  value={config.model_name}
                  onChange={(e) => setConfig({ ...config, model_name: e.target.value })}
                  className="rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5"
                />
                <input
                  type="number"
                  min={1}
                  max={120}
                  value={config.timeout_seconds}
                  onChange={(e) =>
                    setConfig({ ...config, timeout_seconds: Number(e.target.value) || 20 })
                  }
                  className="rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5"
                />
                <button
                  type="submit"
                  disabled={busy}
                  className="rounded bg-emerald-600 hover:bg-emerald-500 text-white px-3 py-1.5 font-semibold cursor-pointer"
                >
                  {t.rpSaveConfig}
                </button>
              </div>
            </form>
          )}

          <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-2">
            <h3 className="text-xs font-bold">{t.rpRunsTitle}</h3>
            <div className="divide-y divide-[var(--crivo-border)] max-h-60 overflow-y-auto text-xs">
              {aiRuns.map((r) => (
                <div key={r.id} className="py-2 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-semibold">{r.task_type}</span>{' '}
                    <span className="font-mono text-[11px] text-[var(--crivo-text-tertiary)]">
                      ({r.provider_name} / {r.model_name} / {r.prompt_template})
                    </span>
                  </div>
                  <div className="text-[11px] text-[var(--crivo-text-tertiary)]">
                    {r.status} • {r.duration_ms}ms
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
