import React, { useEffect, useRef, useState } from 'react';
import { Download, FileSpreadsheet, GitBranch, RefreshCw } from 'lucide-react';
import type { Dictionary, Locale } from '../i18n';
import { transport } from '../lib/transport';
import type {
  ExportDecisionMode,
  ExportScope,
  ExportScopePreview,
  PrismaFlowReport,
  PrismaSAppendix,
  PrismaSChecklistItem,
  PrismaSChecklistStatus,
  ReviewDetail,
} from '../types/crivo';

interface PrismaExportTabProps {
  t: Dictionary;
  locale: Locale;
  review: ReviewDetail;
}

export const PrismaExportTab: React.FC<PrismaExportTabProps> = ({ t, locale, review }) => {
  const [prisma, setPrisma] = useState<PrismaFlowReport | null>(null);
  const [prismaS, setPrismaS] = useState<PrismaSAppendix | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [exportScope, setExportScope] = useState<ExportScope>('all');
  const [exportStage, setExportStage] = useState<string>('included');
  const [decisionMode, setDecisionMode] = useState<ExportDecisionMode>('individual');
  const [scopePreview, setScopePreview] = useState<ExportScopePreview | null>(null);
  const [checklist, setChecklist] = useState<PrismaSChecklistItem[]>([]);
  const [savingChecklist, setSavingChecklist] = useState(false);
  const svgRef = useRef<SVGSVGElement | null>(null);

  // Live PRISMA: re-fetch on mount, review change, review.updated_at change, or manual refresh
  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoading(true);
      setError(null);
      try {
        const [p, ps] = await Promise.all([
          transport.getPrismaReport(review.id),
          transport.getPrismaSAppendix(review.id),
        ]);
        if (cancelled) return;
        setPrisma(p);
        setPrismaS(ps);
        setChecklist(ps.checklist ?? []);
      } catch (err) {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : 'Failed to load PRISMA reports.');
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [review, reloadKey]);

  const reload = () => setReloadKey((k) => k + 1);

  useEffect(() => {
    let cancelled = false;
    transport
      .previewExportScope(review.id, {
        scope: exportScope,
        stage: exportScope === 'stage' ? exportStage : null,
        decision_mode: decisionMode,
      })
      .then((prev) => {
        if (!cancelled) setScopePreview(prev);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [review.id, exportScope, exportStage, decisionMode, reloadKey]);

  const downloadText = (filename: string, content: string, mime: string) => {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleDownloadSvg = () => {
    if (!svgRef.current) return;
    const serializer = new XMLSerializer();
    const svgString = serializer.serializeToString(svgRef.current);
    downloadText(
      `prisma_2020_${review.id}.svg`,
      svgString,
      'image/svg+xml;charset=utf-8'
    );
  };

  const handleDownloadPng = () => {
    if (!svgRef.current) return;
    const serializer = new XMLSerializer();
    const svgString = serializer.serializeToString(svgRef.current);
    const img = new Image();
    const svgBlob = new Blob([svgString], { type: 'image/svg+xml;charset=utf-8' });
    const url = URL.createObjectURL(svgBlob);
    img.onload = () => {
      const scale = 2;
      const canvas = document.createElement('canvas');
      canvas.width = 960 * scale;
      canvas.height = 720 * scale;
      const ctx = canvas.getContext('2d');
      if (ctx) {
        ctx.fillStyle = '#ffffff';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.scale(scale, scale);
        ctx.drawImage(img, 0, 0, 960, 720);
        canvas.toBlob((pngBlob) => {
          if (pngBlob) {
            const pngUrl = URL.createObjectURL(pngBlob);
            const a = document.createElement('a');
            a.href = pngUrl;
            a.download = `prisma_2020_${review.id}.png`;
            a.click();
            URL.revokeObjectURL(pngUrl);
          }
        }, 'image/png');
      }
      URL.revokeObjectURL(url);
    };
    img.src = url;
  };

  const handleExportMatrix = async (fmt: 'csv' | 'json') => {
    try {
      const content = await transport.exportExtractionMatrixText(review.id, fmt, false);
      downloadText(
        `crivo_matrix_${review.id}.${fmt}`,
        content,
        fmt === 'json' ? 'application/json' : 'text/csv;charset=utf-8'
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Matrix export failed.');
    }
  };

  if (loading) {
    return (
      <div className="py-12 text-center text-sm text-[var(--crivo-text-secondary)]">
        {t.loading}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-xs text-rose-500">
          {error}
        </div>
      )}

      {/* PRISMA 2020 SVG Flow Diagram */}
      {prisma && (
        <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-4">
          {prisma.reconciliation_errors && prisma.reconciliation_errors.length > 0 && (
            <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-500 space-y-1">
              <div className="font-semibold">{t.prismaReconciliationWarning}</div>
              {prisma.reconciliation_errors.map((msg, idx) => (
                <div key={idx}>• {msg}</div>
              ))}
            </div>
          )}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <GitBranch className="w-5 h-5 text-emerald-500" />
              <h3 className="font-semibold text-sm">{t.prismaTitle}</h3>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={reload}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 text-xs font-medium hover:border-emerald-500 cursor-pointer"
                title={t.auditRefresh}
              >
                <RefreshCw className="w-3.5 h-3.5 text-emerald-500" />
                {t.auditRefresh}
              </button>
              <button
                type="button"
                onClick={handleDownloadSvg}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 text-xs font-medium hover:border-emerald-500 cursor-pointer"
              >
                <Download className="w-3.5 h-3.5 text-emerald-500" />
                {t.prismaDownloadSvg}
              </button>
              <button
                type="button"
                onClick={handleDownloadPng}
                className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-3 py-1.5 text-xs font-semibold cursor-pointer"
              >
                <Download className="w-3.5 h-3.5" />
                {t.prismaDownloadPng}
              </button>
              <button
                type="button"
                onClick={() =>
                  downloadText(
                    `prisma_2020_${review.id}.md`,
                    prisma.markdown,
                    'text/markdown;charset=utf-8'
                  )
                }
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 text-xs font-medium hover:border-emerald-500 cursor-pointer"
              >
                <Download className="w-3.5 h-3.5" />
                {t.prismaDownloadMd}
              </button>
            </div>
          </div>

          <div className="overflow-x-auto bg-white rounded-lg p-3 border border-[var(--crivo-border)]">
            <svg
              ref={svgRef}
              viewBox="0 0 960 720"
              role="img"
              aria-label={t.prismaSvgHeader}
              className="w-full max-w-[920px] mx-auto h-auto text-slate-900"
              xmlns="http://www.w3.org/2000/svg"
            >
              <defs>
                <marker
                  id="arrow"
                  viewBox="0 0 10 10"
                  refX="8"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="#334155" />
                </marker>
              </defs>

              {/* Section Headers */}
              <rect x="20" y="20" width="920" height="30" rx="6" fill="#fef3c7" stroke="#f59e0b" />
              <text x="480" y="40" textAnchor="middle" fontSize="13" fontWeight="700" fill="#92400e">
                {t.prismaSvgHeader}
              </text>

              {/* Identification: Databases Box */}
              <rect x="40" y="70" width="320" height="90" rx="8" fill="#f8fafc" stroke="#334155" strokeWidth="1.5" />
              <text x="55" y="92" fontSize="12" fontWeight="700" fill="#0f172a">
                {t.prismaSvgDatabases} (n = {prisma.database_identified})
              </text>
              {prisma.records_by_source
                .filter((s) => s.source_type === 'database')
                .slice(0, 3)
                .map((s, idx) => (
                  <text key={s.source_name} x="55" y={112 + idx * 15} fontSize="11" fill="#475569">
                    • {s.source_name}: {s.records_identified}
                  </text>
                ))}

              {/* Identification: Duplicates Removed */}
              <line x1="360" y1="115" x2="430" y2="115" stroke="#334155" strokeWidth="1.5" markerEnd="url(#arrow)" />
              <rect x="435" y="70" width="210" height="90" rx="8" fill="#fff1f2" stroke="#e11d48" strokeWidth="1.5" />
              <text x="450" y="95" fontSize="12" fontWeight="700" fill="#9f1239">
                {t.prismaSvgDuplicates}
              </text>
              <text x="450" y="118" fontSize="12" fill="#be123c">
                n = {prisma.duplicates_removed}
              </text>

              {/* Identification: Other Methods (Snowballing / Citation Searching) */}
              <rect x="675" y="70" width="250" height="90" rx="8" fill="#ecfdf5" stroke="#10b981" strokeWidth="1.5" />
              <text x="690" y="92" fontSize="12" fontWeight="700" fill="#065f46">
                {t.prismaSvgOtherMethods}
              </text>
              <text x="690" y="115" fontSize="12" fill="#047857">
                Snowballing: n = {prisma.other_methods_identified}
              </text>
              <path d="M 800 160 L 800 180 L 280 180 L 280 198" fill="none" stroke="#10b981" strokeWidth="1.5" markerEnd="url(#arrow)" />

              {/* Screening */}
              <line x1="200" y1="160" x2="200" y2="195" stroke="#334155" strokeWidth="1.5" markerEnd="url(#arrow)" />
              <rect x="40" y="200" width="320" height="65" rx="8" fill="#f8fafc" stroke="#334155" strokeWidth="1.5" />
              <text x="55" y="226" fontSize="12" fontWeight="700" fill="#0f172a">
                {t.prismaSvgScreened}
              </text>
              <text x="55" y="247" fontSize="12" fill="#334155">
                n = {prisma.records_screened} ({t.prismaSvgPending}: {prisma.records_pending_tiab})
              </text>

              <line x1="360" y1="232" x2="430" y2="232" stroke="#334155" strokeWidth="1.5" markerEnd="url(#arrow)" />
              <rect x="435" y="200" width="250" height="65" rx="8" fill="#fff1f2" stroke="#e11d48" strokeWidth="1.5" />
              <text x="450" y="226" fontSize="12" fontWeight="700" fill="#9f1239">
                {t.prismaSvgExcludedTiab}
              </text>
              <text x="450" y="247" fontSize="12" fill="#be123c">
                n = {prisma.records_excluded_tiab}
              </text>

              {/* Reports Sought & Not Retrieved */}
              <line x1="200" y1="265" x2="200" y2="305" stroke="#334155" strokeWidth="1.5" markerEnd="url(#arrow)" />
              <rect x="40" y="310" width="320" height="65" rx="8" fill="#f8fafc" stroke="#334155" strokeWidth="1.5" />
              <text x="55" y="336" fontSize="12" fontWeight="700" fill="#0f172a">
                {t.prismaSvgSought}
              </text>
              <text x="55" y="357" fontSize="12" fill="#334155">
                n = {prisma.reports_sought_for_retrieval}
              </text>

              <line x1="360" y1="342" x2="430" y2="342" stroke="#334155" strokeWidth="1.5" markerEnd="url(#arrow)" />
              <rect x="435" y="310" width="250" height="65" rx="8" fill="#fff1f2" stroke="#e11d48" strokeWidth="1.5" />
              <text x="450" y="336" fontSize="12" fontWeight="700" fill="#9f1239">
                {t.prismaSvgNotRetrieved}
              </text>
              <text x="450" y="357" fontSize="12" fill="#be123c">
                n = {prisma.reports_not_retrieved}
              </text>

              {/* Eligibility */}
              <line x1="200" y1="375" x2="200" y2="420" stroke="#334155" strokeWidth="1.5" markerEnd="url(#arrow)" />
              <rect x="40" y="425" width="320" height="90" rx="8" fill="#f8fafc" stroke="#334155" strokeWidth="1.5" />
              <text x="55" y="455" fontSize="12" fontWeight="700" fill="#0f172a">
                {t.prismaSvgAssessed}
              </text>
              <text x="55" y="478" fontSize="12" fill="#334155">
                n = {prisma.reports_assessed_for_eligibility}
              </text>

              <line x1="360" y1="470" x2="430" y2="470" stroke="#334155" strokeWidth="1.5" markerEnd="url(#arrow)" />
              <rect x="435" y="425" width="360" height="120" rx="8" fill="#fff1f2" stroke="#e11d48" strokeWidth="1.5" />
              <text x="450" y="448" fontSize="12" fontWeight="700" fill="#9f1239">
                {t.prismaSvgExcludedFt} (n = {prisma.reports_excluded_fulltext_total})
              </text>
              {Object.entries(prisma.reports_excluded_fulltext_by_reason)
                .slice(0, 4)
                .map(([reason, count], idx) => (
                  <text key={reason} x="450" y={468 + idx * 16} fontSize="11" fill="#be123c">
                    • {reason}: {count}
                  </text>
                ))}

              {/* Included */}
              <line x1="200" y1="515" x2="200" y2="575" stroke="#10b981" strokeWidth="2" markerEnd="url(#arrow)" />
              <rect x="40" y="580" width="320" height="80" rx="10" fill="#d1fae5" stroke="#059669" strokeWidth="2" />
              <text x="200" y="612" textAnchor="middle" fontSize="14" fontWeight="700" fill="#064e3b">
                {t.prismaSvgIncluded}
              </text>
              <text x="200" y="638" textAnchor="middle" fontSize="16" fontWeight="800" fill="#047857">
                n = {prisma.studies_included}
                {typeof prisma.reports_included === 'number' &&
                prisma.reports_included !== prisma.studies_included
                  ? ` (${prisma.reports_included} reports)`
                  : ''}
              </text>
            </svg>
          </div>
        </div>
      )}

      {/* Scientific Exports Hub */}
      <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <FileSpreadsheet className="w-5 h-5 text-emerald-500" />
            <h3 className="font-semibold text-sm">{t.prismaExportsTitle}</h3>
          </div>
          {scopePreview && (
            <div className="text-[11px] text-[var(--crivo-text-secondary)]">
              Articles: <strong>{scopePreview.total_articles}</strong> | Screening rows:{' '}
              <strong>{scopePreview.screening_rows_count}</strong> | Duplicates:{' '}
              <strong>{scopePreview.deleted_duplicates_count}</strong> | Audit:{' '}
              <strong>{scopePreview.audit_count}</strong>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3 text-xs">
          <select
            value={exportScope}
            onChange={(e) => setExportScope(e.target.value as ExportScope)}
            className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5 text-xs"
          >
            <option value="all">All active articles</option>
            <option value="stage">Specific stage</option>
            <option value="duplicates_removed">Removed duplicates</option>
          </select>

          {exportScope === 'stage' && (
            <select
              value={exportStage}
              onChange={(e) => setExportStage(e.target.value)}
              className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5 text-xs"
            >
              <option value="tiab">TIAB</option>
              <option value="fulltext">Full-Text</option>
              <option value="included">Included</option>
              <option value="excluded">Excluded</option>
            </select>
          )}

          <select
            value={decisionMode}
            onChange={(e) => setDecisionMode(e.target.value as ExportDecisionMode)}
            className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5 text-xs"
          >
            <option value="individual">Individual decisions</option>
            <option value="consensus_only">Consensus only</option>
          </select>

          {review.blind_mode && (
            <span className="text-[11px] text-amber-600 dark:text-amber-400">
              Blind Mode active: individual exports include only your own decisions.
            </span>
          )}
        </div>

        <div className="flex flex-wrap gap-2">
          {(['csv', 'ris', 'bib', 'enw'] as const).map((fmt) => (
            <button
              key={fmt}
              type="button"
              onClick={async () => {
                setError(null);
                try {
                  const text = await transport.exportScopedReferences(review.id, fmt, {
                    scope: exportScope,
                    stage: exportScope === 'stage' ? exportStage : null,
                    decision_mode: decisionMode,
                  });
                  downloadText(
                    `crivo_${review.id}_${exportScope}.${fmt}`,
                    text,
                    'text/plain;charset=utf-8'
                  );
                } catch (err) {
                  setError(err instanceof Error ? err.message : 'Export failed.');
                }
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--crivo-border)] px-3.5 py-2 text-xs font-medium hover:border-emerald-500 cursor-pointer"
            >
              <Download className="w-3.5 h-3.5 text-emerald-500" />
              References (.{fmt.toUpperCase()})
            </button>
          ))}

          <button
            type="button"
            onClick={async () => {
              setError(null);
              try {
                const text = await transport.exportScreeningReport(review.id, {
                  scope: exportScope,
                  stage: exportScope === 'stage' ? exportStage : null,
                  decision_mode: decisionMode,
                });
                downloadText(
                  `crivo_screening_report_${review.id}.csv`,
                  text,
                  'text/csv;charset=utf-8'
                );
              } catch (err) {
                setError(err instanceof Error ? err.message : 'Export failed.');
              }
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--crivo-border)] px-3.5 py-2 text-xs font-medium hover:border-emerald-500 cursor-pointer"
          >
            <Download className="w-3.5 h-3.5 text-emerald-500" />
            Screening Report (.CSV)
          </button>

          <button
            type="button"
            onClick={async () => {
              setError(null);
              try {
                const text = await transport.exportDeletedDuplicates(review.id);
                downloadText(
                  `crivo_deleted_duplicates_${review.id}.csv`,
                  text,
                  'text/csv;charset=utf-8'
                );
              } catch (err) {
                setError(err instanceof Error ? err.message : 'Export failed.');
              }
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--crivo-border)] px-3.5 py-2 text-xs font-medium hover:border-emerald-500 cursor-pointer"
          >
            <Download className="w-3.5 h-3.5 text-emerald-500" />
            Duplicates (.CSV)
          </button>

          <button
            type="button"
            onClick={async () => {
              setError(null);
              try {
                const text = await transport.exportFullAuditLog(review.id, 'json');
                downloadText(
                  `crivo_audit_log_${review.id}.json`,
                  text,
                  'application/json;charset=utf-8'
                );
              } catch (err) {
                setError(err instanceof Error ? err.message : 'Export failed.');
              }
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--crivo-border)] px-3.5 py-2 text-xs font-medium hover:border-emerald-500 cursor-pointer"
          >
            <Download className="w-3.5 h-3.5 text-emerald-500" />
            Full Audit Log (.JSON)
          </button>

          <button
            type="button"
            onClick={async () => {
              setError(null);
              try {
                const blob = await transport.exportScientificZipBlob(review.id, {
                  scope: exportScope,
                  stage: exportScope === 'stage' ? exportStage : null,
                  decision_mode: decisionMode,
                });
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = `crivo_scientific_package_${review.id}.zip`;
                a.click();
                URL.revokeObjectURL(url);
              } catch (err) {
                setError(err instanceof Error ? err.message : 'ZIP export failed.');
              }
            }}
            className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 hover:bg-teal-800 text-white px-3.5 py-2 text-xs font-semibold cursor-pointer"
          >
            <Download className="w-3.5 h-3.5" />
            Scientific Package (.ZIP)
          </button>

          <button
            type="button"
            onClick={() => void handleExportMatrix('csv')}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--crivo-border)] px-3.5 py-2 text-xs font-medium hover:border-emerald-500 cursor-pointer"
          >
            <Download className="w-3.5 h-3.5 text-emerald-500" />
            {t.extExportCsv}
          </button>
          <button
            type="button"
            onClick={() => void handleExportMatrix('json')}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--crivo-border)] px-3.5 py-2 text-xs font-medium hover:border-emerald-500 cursor-pointer"
          >
            <Download className="w-3.5 h-3.5 text-emerald-500" />
            {t.extExportJson}
          </button>
        </div>
      </div>

      {/* PRISMA-S Search Strategy Appendix */}
      {prismaS && (
        <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3 className="font-semibold text-sm">
              {t.prismaSTitle} ({prismaS.total_searches} searches /{' '}
              {prismaS.total_records_retrieved} records)
            </h3>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() =>
                  downloadText(
                    `prisma_s_${review.id}.md`,
                    prismaS.markdown,
                    'text/markdown;charset=utf-8'
                  )
                }
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 text-xs hover:border-emerald-500 cursor-pointer"
              >
                <Download className="w-3.5 h-3.5 text-emerald-500" />
                PRISMA-S (.MD)
              </button>
              <button
                type="button"
                onClick={() =>
                  downloadText(
                    `prisma_s_${review.id}.csv`,
                    prismaS.csv_text,
                    'text/csv;charset=utf-8'
                  )
                }
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 text-xs hover:border-emerald-500 cursor-pointer"
              >
                <Download className="w-3.5 h-3.5 text-emerald-500" />
                PRISMA-S (.CSV)
              </button>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[var(--crivo-border)] text-[var(--crivo-text-secondary)]">
                <tr>
                  <th className="py-2 pr-4">Source / Platform</th>
                  <th className="py-2 pr-4">Method</th>
                  <th className="py-2 pr-4">Searched At</th>
                  <th className="py-2 pr-4">Imported At</th>
                  <th className="py-2 pr-4">DB Total / Skipped</th>
                  <th className="py-2 pr-4">Search Query (Verbatim)</th>
                  <th className="py-2 text-right">Imported</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--crivo-border)]">
                {prismaS.rows.map((r) => (
                  <tr key={r.batch_id}>
                    <td className="py-2 pr-4 font-medium">
                      {r.source_name}
                      {r.platform_interface ? (
                        <div className="text-[10px] text-[var(--crivo-text-secondary)]">
                          {r.platform_interface}
                        </div>
                      ) : null}
                    </td>
                    <td className="py-2 pr-4 font-mono text-[11px]">{r.source_type}</td>
                    <td className="py-2 pr-4 font-mono text-[11px]">
                      {r.searched_at ? r.searched_at.slice(0, 10) : 'not recorded'}
                    </td>
                    <td className="py-2 pr-4 font-mono text-[11px]">
                      {(r.imported_at ?? '').slice(0, 10)}
                    </td>
                    <td className="py-2 pr-4 font-mono text-[11px]">
                      {r.database_total_reported ?? '-'} / {r.records_skipped ?? 0}
                    </td>
                    <td className="py-2 pr-4 font-mono text-[11px] text-[var(--crivo-text-tertiary)] max-w-md whitespace-pre-wrap">
                      {r.search_query || '-'}
                    </td>
                    <td className="py-2 text-right font-semibold">{r.records_imported}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* PRISMA-S 16-Item Checklist */}
          {checklist.length > 0 && (
            <div className="pt-4 border-t border-[var(--crivo-border)] space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h4 className="text-xs font-bold">PRISMA-S 16-Item Checklist</h4>
                <button
                  type="button"
                  disabled={savingChecklist}
                  onClick={async () => {
                    setSavingChecklist(true);
                    setError(null);
                    try {
                      const saved = await transport.updatePrismaSChecklist(
                        review.id,
                        checklist.map((c) => ({
                          item_number: c.item_number,
                          status: c.status,
                          comment: c.comment,
                        }))
                      );
                      setChecklist(saved);
                    } catch (err) {
                      setError(err instanceof Error ? err.message : String(err));
                    } finally {
                      setSavingChecklist(false);
                    }
                  }}
                  className="rounded-lg bg-teal-700 hover:bg-teal-800 text-white px-3 py-1.5 text-xs font-semibold cursor-pointer disabled:opacity-50"
                >
                  Save PRISMA-S Checklist
                </button>
              </div>
              <div className="space-y-1.5 max-h-80 overflow-y-auto pr-1">
                {checklist.map((item) => (
                  <div
                    key={item.item_number}
                    className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-center rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-2 text-xs"
                  >
                    <div className="sm:col-span-5">
                      <span className="font-mono font-bold mr-1.5">#{item.item_number}</span>
                      <span className="font-medium">
                        {locale === 'pt-BR' ? item.title_pt : item.title}
                      </span>
                    </div>
                    <div className="sm:col-span-3">
                      <select
                        value={item.status}
                        onChange={(e) => {
                          const nextStatus = e.target.value as PrismaSChecklistStatus;
                          setChecklist((prev) =>
                            prev.map((c) =>
                              c.item_number === item.item_number
                                ? { ...c, status: nextStatus }
                                : c
                            )
                          );
                        }}
                        className="w-full rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2 py-1 text-[11px]"
                      >
                        <option value="missing">Missing</option>
                        <option value="complete">Complete</option>
                        <option value="not_applicable">Not applicable</option>
                      </select>
                    </div>
                    <div className="sm:col-span-4">
                      <input
                        type="text"
                        value={item.comment}
                        onChange={(e) => {
                          const nextComment = e.target.value;
                          setChecklist((prev) =>
                            prev.map((c) =>
                              c.item_number === item.item_number
                                ? { ...c, comment: nextComment }
                                : c
                            )
                          );
                        }}
                        placeholder={
                          item.status === 'not_applicable'
                            ? 'Required justification for N/A...'
                            : 'Comment / note...'
                        }
                        className="w-full rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2 py-1 text-[11px]"
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
