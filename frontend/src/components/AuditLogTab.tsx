import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { RefreshCw, Search, ShieldCheck } from 'lucide-react';
import type { Dictionary } from '../i18n';
import { transport } from '../lib/transport';
import type { AuditLogEntry } from '../types/crivo';

interface AuditLogTabProps {
  t: Dictionary;
  reviewId: string;
}

export const AuditLogTab: React.FC<AuditLogTabProps> = ({ t, reviewId }) => {
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState<string>('all');

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const items = await transport.listAuditLogs(reviewId, 300);
      setLogs(items);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load audit log.');
    } finally {
      setLoading(false);
    }
  }, [reviewId]);

  useEffect(() => {
    void load();
  }, [load]);

  const categories = useMemo(() => {
    const prefixes = new Set<string>();
    for (const l of logs) {
      const prefix = l.action.split('.')[0];
      if (prefix) prefixes.add(prefix);
    }
    return Array.from(prefixes).sort();
  }, [logs]);

  const filteredLogs = useMemo(() => {
    const q = search.trim().toLowerCase();
    return logs.filter((entry) => {
      if (category !== 'all' && !entry.action.startsWith(`${category}.`)) {
        return false;
      }
      if (!q) return true;
      const haystack = `${entry.action} ${entry.target_type} ${entry.target_id} ${JSON.stringify(entry.details || {})}`.toLowerCase();
      return haystack.includes(q);
    });
  }, [logs, search, category]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <ShieldCheck className="w-5 h-5 text-emerald-500" />
          <h3 className="text-lg font-semibold">{t.auditTitle}</h3>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-3 py-1.5 text-xs font-medium hover:border-emerald-500 cursor-pointer"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          {t.auditRefresh}
        </button>
      </div>

      {/* Filter Bar */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="w-3.5 h-3.5 text-[var(--crivo-text-tertiary)] absolute left-2.5 top-1/2 -translate-y-1/2" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t.auditSearchPlaceholder}
            aria-label={t.auditSearchPlaceholder}
            className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] pl-8 pr-3 py-1.5 text-xs"
          />
        </div>
        <select
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          aria-label={t.auditAction}
          className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2.5 py-1.5 text-xs"
        >
          <option value="all">{t.auditCategoryAll}</option>
          {categories.map((cat) => (
            <option key={cat} value={cat}>
              {cat}
            </option>
          ))}
        </select>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-xs text-rose-500"
        >
          {error}
        </div>
      )}

      {loading ? (
        <div className="py-8 text-center text-sm text-[var(--crivo-text-secondary)]">
          {t.loading}
        </div>
      ) : logs.length === 0 ? (
        <div className="rounded-xl border border-dashed border-[var(--crivo-border)] p-8 text-center text-sm text-[var(--crivo-text-secondary)]">
          {t.auditEmpty}
        </div>
      ) : filteredLogs.length === 0 ? (
        <div className="rounded-xl border border-dashed border-[var(--crivo-border)] p-8 text-center text-sm text-[var(--crivo-text-secondary)]">
          {t.auditEmptyFiltered}
        </div>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)]">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[var(--crivo-border)] bg-[var(--crivo-bg-tertiary)] text-[var(--crivo-text-secondary)]">
              <tr>
                <th className="px-4 py-2.5 font-semibold">{t.auditTimestamp}</th>
                <th className="px-4 py-2.5 font-semibold">{t.auditAction}</th>
                <th className="px-4 py-2.5 font-semibold">{t.auditTarget}</th>
                <th className="px-4 py-2.5 font-semibold">{t.auditDetails}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--crivo-border)]">
              {filteredLogs.map((entry) => (
                <tr key={entry.id} className="hover:bg-[var(--crivo-bg-tertiary)]/50">
                  <td className="px-4 py-2 font-mono text-[11px] whitespace-nowrap text-[var(--crivo-text-tertiary)]">
                    {entry.created_at.replace('T', ' ').slice(0, 19)}
                  </td>
                  <td className="px-4 py-2">
                    <span className="inline-block rounded bg-emerald-500/15 text-emerald-700 dark:text-emerald-400 px-2 py-0.5 font-mono text-[11px]">
                      {entry.action}
                    </span>
                  </td>
                  <td className="px-4 py-2 font-mono text-[11px] text-[var(--crivo-text-secondary)]">
                    {entry.target_type}:{entry.target_id.slice(0, 8)}
                  </td>
                  <td className="px-4 py-2 max-w-md">
                    {Object.keys(entry.details || {}).length === 0 ? (
                      <span className="text-[11px] text-[var(--crivo-text-tertiary)]">—</span>
                    ) : (
                      <div className="flex flex-wrap gap-1">
                        {Object.entries(entry.details).map(([k, v]) => (
                          <span
                            key={k}
                            className="inline-flex items-center gap-1 rounded bg-[var(--crivo-bg-tertiary)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--crivo-text-secondary)]"
                          >
                            <span className="text-[var(--crivo-text-tertiary)]">{k}:</span>
                            <span>{typeof v === 'string' ? v : JSON.stringify(v)}</span>
                          </span>
                        ))}
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
