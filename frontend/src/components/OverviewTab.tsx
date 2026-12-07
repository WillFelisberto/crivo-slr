import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  BarChart3,
  Clock,
  Lock,
  RefreshCw,
} from 'lucide-react';
import type { Dictionary, Locale } from '../i18n';
import { transport } from '../lib/transport';
import type { ReviewDetail, ReviewProgressReport } from '../types/crivo';

interface OverviewTabProps {
  t: Dictionary;
  locale: Locale;
  review: ReviewDetail;
  onNavigateTab: (
    tab: 'import' | 'workbench' | 'conflicts' | 'extraction' | 'rob' | 'prisma'
  ) => void;
}

export const OverviewTab: React.FC<OverviewTabProps> = ({
  t,
  locale,
  review,
  onNavigateTab,
}) => {
  const isPt = locale === 'pt-BR';
  const [report, setReport] = useState<ReviewProgressReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await transport.getReviewProgress(review.id);
      setReport(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, [review.id]);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading && !report) {
    return <div className="text-xs text-[var(--crivo-text-secondary)] py-6">{t.loading}</div>;
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-bold flex items-center gap-2">
            <BarChart3 className="w-4 h-4 text-teal-600 dark:text-teal-400" />
            {t.tabOverview} — {review.title}
          </h2>
          <p className="text-xs text-[var(--crivo-text-secondary)]">
            {isPt
              ? 'Progresso consolidado por etapa, extração, risco de viés e revisor.'
              : 'Consolidated progress by stage, extraction, risk of bias, and reviewer.'}
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 text-xs font-medium hover:border-teal-500 cursor-pointer"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          {isPt ? 'Atualizar' : 'Refresh'}
        </button>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-600 dark:text-rose-300">
          {error}
        </div>
      )}

      {report && (
        <>
          {report.blind_mode && (
            <div className="rounded-xl border border-indigo-500/30 bg-indigo-500/5 px-4 py-2 text-xs flex items-center gap-2 text-indigo-700 dark:text-indigo-300">
              <Lock className="w-3.5 h-3.5 shrink-0" />
              <span>
                {isPt
                  ? 'Modo Cego ativo: apenas o seu progresso individual é exibido.'
                  : 'Blind Mode active: only your individual progress is displayed.'}
              </span>
            </div>
          )}

          {/* Stage KPI Grid */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-4 space-y-1">
              <div className="text-[11px] font-semibold text-[var(--crivo-text-secondary)]">
                {isPt ? 'Triagem Título/Resumo (TIAB)' : 'Title/Abstract (TIAB)'}
              </div>
              <div className="text-xl font-bold">{report.tiab.total_articles}</div>
              <div className="text-[11px] text-[var(--crivo-text-secondary)]">
                Inc: {report.tiab.include} | Exc: {report.tiab.exclude} | Maybe: {report.tiab.maybe} | Pend: {report.tiab.pending}
              </div>
            </div>

            <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-4 space-y-1">
              <div className="text-[11px] font-semibold text-[var(--crivo-text-secondary)]">
                {isPt ? 'Texto Completo & PDFs' : 'Full-Text & PDFs'}
              </div>
              <div className="text-xl font-bold">{report.fulltext_retrieval.sought}</div>
              <div className="text-[11px] text-[var(--crivo-text-secondary)]">
                PDF: {report.fulltext_retrieval.retrieved} | Missing: {report.fulltext_retrieval.missing_pdfs} | Assessed: {report.fulltext_retrieval.assessed}
              </div>
            </div>

            <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-4 space-y-1">
              <div className="text-[11px] font-semibold text-[var(--crivo-text-secondary)]">
                {isPt ? 'Extração de Dados' : 'Data Extraction'}
              </div>
              <div className="text-xl font-bold">
                {report.extraction.completed} / {report.extraction.enrolled}
              </div>
              <div className="text-[11px] text-[var(--crivo-text-secondary)]">
                In progress: {report.extraction.in_progress} | Consensus: {report.extraction.consensus_completed}
              </div>
            </div>

            <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-4 space-y-1">
              <div className="text-[11px] font-semibold text-[var(--crivo-text-secondary)]">
                {isPt ? 'Risco de Viés (RoB)' : 'Risk of Bias (RoB)'}
              </div>
              <div className="text-xl font-bold">
                {report.risk_of_bias.completed} / {report.risk_of_bias.total_assessments}
              </div>
              <div className="text-[11px] text-[var(--crivo-text-secondary)]">
                In progress: {report.risk_of_bias.in_progress} | Consensus: {report.risk_of_bias.consensus_completed}
              </div>
            </div>
          </div>

          {/* Actionable Blocking Alerts */}
          {report.alerts.length > 0 && (
            <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-4 space-y-2">
              <h3 className="text-xs font-bold flex items-center gap-1.5">
                <AlertTriangle className="w-3.5 h-3.5 text-amber-500" />
                {isPt ? 'Alertas e Pendências' : 'Actionable Alerts'}
              </h3>
              <div className="space-y-1.5">
                {report.alerts.map((al) => (
                  <div
                    key={al.code}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs"
                  >
                    <span>{isPt ? al.message_pt : al.message}</span>
                    <button
                      type="button"
                      onClick={() =>
                        onNavigateTab(
                          al.target_tab as
                            | 'import'
                            | 'workbench'
                            | 'conflicts'
                            | 'extraction'
                            | 'rob'
                            | 'prisma'
                        )
                      }
                      className="inline-flex items-center gap-1 text-teal-600 dark:text-teal-400 font-semibold hover:underline cursor-pointer"
                    >
                      {isPt ? 'Resolver' : 'Resolve'}
                      <ArrowRight className="w-3 h-3" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Reviewer Progress Table */}
          <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-bold">
                {isPt ? 'Progresso por Revisor' : 'Reviewer Progress'}
              </h3>
              <span className="inline-flex items-center gap-1 text-[11px] text-[var(--crivo-text-secondary)]">
                <Clock className="w-3 h-3" />
                {report.session_time_rule}
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--crivo-border)] text-[var(--crivo-text-secondary)]">
                  <tr>
                    <th className="py-2 pr-4">Reviewer</th>
                    <th className="py-2 pr-4">Role</th>
                    <th className="py-2 pr-4">TIAB (Voted / Rem)</th>
                    <th className="py-2 pr-4">Full-Text (Voted / Rem)</th>
                    <th className="py-2 pr-4">Extraction Done</th>
                    <th className="py-2 pr-4">RoB Done</th>
                    <th className="py-2 text-right">Est. Active Time</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--crivo-border)]">
                  {report.reviewers.map((r) => (
                    <tr key={r.user_id}>
                      <td className="py-2 pr-4 font-semibold">
                        @{r.username} {r.is_self ? '(you)' : ''}
                      </td>
                      <td className="py-2 pr-4 font-mono text-[11px]">{r.role}</td>
                      <td className="py-2 pr-4">
                        {r.tiab_voted} / {r.tiab_remaining}
                      </td>
                      <td className="py-2 pr-4">
                        {r.fulltext_voted} / {r.fulltext_remaining}
                      </td>
                      <td className="py-2 pr-4">{r.extraction_completed}</td>
                      <td className="py-2 pr-4">{r.rob_completed}</td>
                      <td className="py-2 text-right font-mono">
                        ~{r.estimated_active_minutes} min
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
};
