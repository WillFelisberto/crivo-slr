import React, { useCallback, useEffect, useState } from 'react';
import {
  Bot,
  Check,
  EyeOff,
  History,
  MessageSquare,
  Scale,
  X,
} from 'lucide-react';
import type { Dictionary } from '../i18n';
import { transport, type SurfaceMode } from '../lib/transport';
import { hasReviewPermission } from '../types/crivo';
import type {
  ConflictItem,
  InterRaterStatsResponse,
  ReviewDetail,
  ScreeningHistoryEntry,
  ScreeningStage,
} from '../types/crivo';

interface ConflictsTabProps {
  t: Dictionary;
  review: ReviewDetail;
  surfaceMode: SurfaceMode;
  onReviewUpdated: (updated: ReviewDetail) => void;
}

export const ConflictsTab: React.FC<ConflictsTabProps> = ({
  t,
  review,
  surfaceMode,
  onReviewUpdated,
}) => {
  const isOwner = hasReviewPermission(review.my_role, 'toggle_blind_and_resolve');
  const hostCaps = transport.getHostCapabilities();

  const [stage, setStage] = useState<ScreeningStage>('tiab');
  const [pilotOnly, setPilotOnly] = useState(false);
  const [stats, setStats] = useState<InterRaterStatsResponse | null>(null);
  const [conflicts, setConflicts] = useState<ConflictItem[]>([]);
  const [reasonByArticle, setReasonByArticle] = useState<Record<string, string>>({});

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmUnblind, setConfirmUnblind] = useState(false);
  const [historyByArticle, setHistoryByArticle] = useState<
    Record<string, ScreeningHistoryEntry[]>
  >({});
  const [openHistoryId, setOpenHistoryId] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (review.blind_mode) return;
    setLoading(true);
    setError(null);
    try {
      const [st, cf] = await Promise.all([
        transport.getInterRaterStats(review.id, stage, pilotOnly),
        transport.getConflicts(review.id, stage),
      ]);
      setStats(st);
      setConflicts(cf);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load conflicts.');
    } finally {
      setLoading(false);
    }
  }, [review.id, review.blind_mode, stage, pilotOnly]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleUnblind = async () => {
    setError(null);
    try {
      const updated = await transport.setBlindMode(review.id, false);
      onReviewUpdated(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to turn Blind Mode OFF.');
    }
  };

  const handleResolve = async (
    articleId: string,
    decision: 'include' | 'exclude' | 'maybe'
  ) => {
    setError(null);
    try {
      await transport.resolveConflict(
        review.id,
        articleId,
        stage,
        decision,
        decision === 'exclude' ? reasonByArticle[articleId] || null : null
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Conflict resolution failed.');
    }
  };

  const handleTieBreak = async (articleId: string) => {
    setError(null);
    try {
      await transport.tieBreakConflict(
        review.id,
        articleId,
        stage,
        reasonByArticle[articleId] || null
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Tie-breaker failed.');
    }
  };

  const handleDiscussInChat = async (item: ConflictItem) => {
    const votesSummary = item.decisions
      .map(
        (d) =>
          `- ${d.display_name} (@${d.username}): ${d.decision.toUpperCase()}${
            d.exclusion_reason ? ` [${d.exclusion_reason}]` : ''
          }${d.evidence_quote ? ` | Quote: "${d.evidence_quote}"` : ''}`
      )
      .join('\n');
    const contextText =
      `Conflict in Crivo Review "${review.title}" (${review.id}, stage=${stage}):\n` +
      `Article: ${item.article.title} (${item.article.year ?? '-'})\n` +
      `Abstract: ${item.article.abstract}\n\n` +
      `Reviewer Votes:\n${votesSummary}`;
    try {
      await transport.updateChatContext(contextText);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update chat context.');
    }
  };

  const toggleHistory = async (articleId: string) => {
    if (openHistoryId === articleId) {
      setOpenHistoryId(null);
      return;
    }
    setOpenHistoryId(articleId);
    if (!historyByArticle[articleId]) {
      try {
        const list = await transport.getScreeningHistory(review.id, {
          articleId,
          stage,
          limit: 30,
        });
        setHistoryByArticle((prev) => ({ ...prev, [articleId]: list }));
      } catch (err) {
        setHistoryByArticle((prev) => ({ ...prev, [articleId]: [] }));
        setError(err instanceof Error ? err.message : 'Failed to load screening history.');
      }
    }
  };

  if (review.blind_mode) {
    return (
      <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-8 text-center space-y-4">
        <EyeOff className="w-8 h-8 text-amber-500 mx-auto" />
        <p className="text-sm font-medium text-amber-500 max-w-lg mx-auto">
          {t.confBlindWarning}
        </p>
        {isOwner && (
          confirmUnblind ? (
            <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
              <span className="text-xs font-medium text-amber-500">
                {t.confConfirmUnblind}
              </span>
              <button
                type="button"
                onClick={() => {
                  setConfirmUnblind(false);
                  void handleUnblind();
                }}
                className="rounded-lg bg-amber-600 hover:bg-amber-500 text-white px-3.5 py-1.5 text-xs font-semibold cursor-pointer"
              >
                {t.confirm}
              </button>
              <button
                type="button"
                onClick={() => setConfirmUnblind(false)}
                className="rounded-lg border border-[var(--crivo-border)] px-3.5 py-1.5 text-xs cursor-pointer"
              >
                {t.cancel}
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => setConfirmUnblind(true)}
              className="rounded-lg bg-amber-600 hover:bg-amber-500 text-white px-4 py-2 text-xs font-semibold cursor-pointer"
            >
              {t.confUnblindNow}
            </button>
          )
        )}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Stage & Pilot Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-lg border border-[var(--crivo-border)] p-0.5 bg-[var(--crivo-bg-secondary)] text-xs">
          <button
            type="button"
            onClick={() => setStage('tiab')}
            className={`px-3 py-1.5 rounded-md font-semibold cursor-pointer ${
              stage === 'tiab'
                ? 'bg-emerald-600 text-white'
                : 'text-[var(--crivo-text-secondary)]'
            }`}
          >
            {t.wbStageTiab}
          </button>
          <button
            type="button"
            onClick={() => setStage('fulltext')}
            className={`px-3 py-1.5 rounded-md font-semibold cursor-pointer ${
              stage === 'fulltext'
                ? 'bg-emerald-600 text-white'
                : 'text-[var(--crivo-text-secondary)]'
            }`}
          >
            {t.wbStageFulltext}
          </button>
        </div>

        <label className="inline-flex items-center gap-2 text-xs cursor-pointer">
          <input
            type="checkbox"
            checked={pilotOnly}
            onChange={(e) => setPilotOnly(e.target.checked)}
            className="accent-emerald-600"
          />
          {t.confPilotOnly}
        </label>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-xs text-rose-500">
          {error}
        </div>
      )}

      {/* Cohen's Kappa Inter-Rater Statistics */}
      <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-4">
        <div className="flex items-center gap-2">
          <Scale className="w-4 h-4 text-emerald-500" />
          <h3 className="font-semibold text-sm">{t.confKappaTitle}</h3>
        </div>

        {loading ? (
          <p className="text-xs text-[var(--crivo-text-secondary)]">{t.loading}</p>
        ) : !stats || stats.pairs.length === 0 ? (
          <p className="text-xs text-[var(--crivo-text-secondary)]">{t.confNoPairs}</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {stats.pairs.map((p) => (
              <div
                key={`${p.reviewer_a_id}-${p.reviewer_b_id}`}
                className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-4 space-y-2 text-xs"
              >
                <div className="font-semibold">
                  {p.reviewer_a_name} ↔ {p.reviewer_b_name}
                </div>
                <div className="flex flex-wrap gap-3">
                  <span>
                    κ ={' '}
                    <strong className="text-emerald-500 text-sm">
                      {p.cohens_kappa.toFixed(3)}
                    </strong>{' '}
                    ({p.landis_koch_interpretation})
                  </span>
                  {p.binary_kappa !== null && (
                    <span>
                      Binary κ = <strong>{p.binary_kappa.toFixed(3)}</strong>
                    </span>
                  )}
                  <span>
                    Agreement: <strong>{p.percent_agreement}%</strong> (
                    {p.agreements_count}/{p.overlapping_articles})
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Open Conflicts List */}
      <div className="space-y-3">
        <h3 className="font-semibold text-sm">
          {t.confOpenTitle} ({conflicts.length})
        </h3>

        {conflicts.length === 0 ? (
          <div className="rounded-xl border border-dashed border-[var(--crivo-border)] p-8 text-center text-xs text-emerald-500 font-medium">
            {t.confEmpty}
          </div>
        ) : (
          conflicts.map((item) => (
            <div
              key={item.article.id}
              className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-4 space-y-3"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <span
                    className={`inline-block rounded px-2 py-0.5 text-[10px] font-bold uppercase mb-1 ${
                      item.conflict_type === 'hard_conflict'
                        ? 'bg-rose-500/20 text-rose-500'
                        : 'bg-amber-500/20 text-amber-500'
                    }`}
                  >
                    {item.conflict_type.replace('_', ' ')}
                  </span>
                  <h4 className="font-bold text-sm">{item.article.title}</h4>
                  <p className="text-[11px] text-[var(--crivo-text-tertiary)]">
                    {item.article.authors.slice(0, 3).join('; ')} (
                    {item.article.year ?? '-'})
                  </p>
                </div>

                {surfaceMode === 'mcp' && (
                  <div className="flex flex-wrap gap-1.5">
                    {hostCaps.updateModelContext && (
                      <button
                        type="button"
                        onClick={() => void handleDiscussInChat(item)}
                        className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/50 text-emerald-500 px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                      >
                        <MessageSquare className="w-3.5 h-3.5" />
                        {t.confDiscussChat}
                      </button>
                    )}
                    {hostCaps.message && (
                      <button
                        type="button"
                        onClick={() =>
                          void transport.sendAgentMessage(
                            `Analyze the conflict on article "${item.article.title}" (${item.article.id}) in review ${review.id} against our inclusion/exclusion criteria and recommend a consensus resolution.`
                          )
                        }
                        className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 text-white px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                      >
                        <Bot className="w-3.5 h-3.5" />
                        {t.confAskAgentTieBreak}
                      </button>
                    )}
                  </div>
                )}
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                {item.decisions.map((d) => (
                  <div
                    key={d.id}
                    className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-3 space-y-1"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold">
                        {d.display_name} (@{d.username})
                      </span>
                      <span
                        className={`uppercase font-bold text-[10px] px-1.5 py-0.5 rounded ${
                          d.decision === 'include'
                            ? 'bg-emerald-500/20 text-emerald-500'
                            : d.decision === 'exclude'
                              ? 'bg-rose-500/20 text-rose-500'
                              : 'bg-amber-500/20 text-amber-500'
                        }`}
                      >
                        {d.decision}
                      </span>
                    </div>
                    {d.exclusion_reason && (
                      <div className="text-rose-400 text-[11px]">
                        {t.confReasonLabel}: {d.exclusion_reason}
                      </div>
                    )}
                    {d.evidence_quote && (
                      <div className="italic text-[11px] text-[var(--crivo-text-secondary)]">
                        "{d.evidence_quote}"
                        {d.evidence_page ? ` (p.${d.evidence_page})` : ''}
                      </div>
                    )}
                    {d.notes && (
                      <div className="text-[11px] text-[var(--crivo-text-tertiary)]">
                        {d.notes}
                      </div>
                    )}
                  </div>
                ))}
              </div>

              {isOwner && (
                <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-[var(--crivo-border)] text-xs">
                  <button
                    type="button"
                    onClick={() => void handleResolve(item.article.id, 'include')}
                    className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-3 py-1.5 font-semibold cursor-pointer"
                  >
                    <Check className="w-3.5 h-3.5" />
                    {t.wbInclude}
                  </button>
                  {stage === 'tiab' && (
                    <button
                      type="button"
                      onClick={() => void handleResolve(item.article.id, 'maybe')}
                      className="rounded-lg bg-amber-600 hover:bg-amber-500 text-white px-3 py-1.5 font-semibold cursor-pointer"
                    >
                      {t.wbMaybe}
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => void handleResolve(item.article.id, 'exclude')}
                    className="inline-flex items-center gap-1 rounded-lg bg-rose-600 hover:bg-rose-500 text-white px-3 py-1.5 font-semibold cursor-pointer"
                  >
                    <X className="w-3.5 h-3.5" />
                    {t.wbExclude}
                  </button>
                  <select
                    value={reasonByArticle[item.article.id] || ''}
                    onChange={(e) =>
                      setReasonByArticle({
                        ...reasonByArticle,
                        [item.article.id]: e.target.value,
                      })
                    }
                    className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5 text-xs"
                  >
                    <option value="">{t.wbReasonPlaceholder}</option>
                    {review.protocol.exclusion_reasons.map((r) => (
                      <option key={r} value={r}>
                        {r}
                      </option>
                    ))}
                  </select>
                  {item.decisions.length >= 3 && (
                    <button
                      type="button"
                      onClick={() => void handleTieBreak(item.article.id)}
                      className="inline-flex items-center gap-1 rounded-lg border border-emerald-500 text-emerald-500 px-3 py-1.5 font-semibold hover:bg-emerald-500/10 cursor-pointer"
                    >
                      {t.confTieBreak}
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => void toggleHistory(item.article.id)}
                    className="ml-auto inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 font-medium hover:border-teal-600 cursor-pointer"
                  >
                    <History className="w-3.5 h-3.5" />
                    {t.wbHistoryTitle}
                  </button>
                </div>
              )}

              {openHistoryId === item.article.id && (
                <div className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-2.5 space-y-1 text-[11px]">
                  {(historyByArticle[item.article.id] ?? []).length === 0 ? (
                    <span className="text-[var(--crivo-text-tertiary)]">
                      {t.wbHistoryEmpty}
                    </span>
                  ) : (
                    (historyByArticle[item.article.id] ?? []).map((h) => (
                      <div
                        key={h.id}
                        className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--crivo-border)]/50 pb-1 last:border-0"
                      >
                        <span>
                          <strong className="font-mono uppercase">{h.action_type}</strong> ·{' '}
                          @{h.username}: {h.prev_decision || '∅'} →{' '}
                          {h.new_decision || '∅'}
                          {h.new_reason ? ` (${h.new_reason})` : ''}
                        </span>
                        <span className="font-mono text-[10px] text-[var(--crivo-text-tertiary)]">
                          v{h.target_version} · {h.created_at.slice(0, 19).replace('T', ' ')}
                        </span>
                      </div>
                    ))
                  )}
                </div>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  );
};
