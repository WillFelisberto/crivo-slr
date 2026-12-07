import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Loader2, RefreshCw, RotateCcw, XCircle } from 'lucide-react';
import { transport } from '../lib/transport';
import type { BackgroundJobRecord, BackgroundJobType } from '../types/crivo';

interface BackgroundJobsPanelProps {
  reviewId: string;
  jobTypes?: BackgroundJobType[];
  onJobCompleted?: (job: BackgroundJobRecord) => void;
}

export const BackgroundJobsPanel: React.FC<BackgroundJobsPanelProps> = ({
  reviewId,
  jobTypes,
  onJobCompleted,
}) => {
  const [jobs, setJobs] = useState<BackgroundJobRecord[]>([]);
  const [busyId, setBusyId] = useState<string | null>(null);
  const onJobCompletedRef = useRef(onJobCompleted);
  onJobCompletedRef.current = onJobCompleted;
  const notifiedIdsRef = useRef<Set<string>>(new Set());
  const jobTypesKey = jobTypes ? jobTypes.join(',') : '';

  const fetchJobs = useCallback(async () => {
    try {
      const all = await transport.listJobs(reviewId, 15);
      const allowed = jobTypesKey ? new Set(jobTypesKey.split(',')) : null;
      const filtered = allowed ? all.filter((j) => allowed.has(j.job_type)) : all;
      setJobs(filtered);
      for (const j of filtered) {
        if (j.status === 'completed' && !notifiedIdsRef.current.has(j.id)) {
          notifiedIdsRef.current.add(j.id);
          onJobCompletedRef.current?.(j);
        }
      }
    } catch {
      // ignore transient poll error
    }
  }, [reviewId, jobTypesKey]);

  useEffect(() => {
    notifiedIdsRef.current.clear();
    void fetchJobs();
  }, [fetchJobs]);

  const hasActive = jobs.some((j) => j.status === 'queued' || j.status === 'running');

  useEffect(() => {
    if (!hasActive) return;
    const id = window.setInterval(() => {
      void fetchJobs();
    }, 1500);
    return () => window.clearInterval(id);
  }, [hasActive, fetchJobs]);

  if (jobs.length === 0) return null;

  return (
    <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-3.5 space-y-2 text-xs">
      <div className="flex items-center justify-between">
        <span className="font-semibold text-[11px] uppercase tracking-wider text-[var(--crivo-text-tertiary)]">
          Background Jobs ({jobs.length})
        </span>
        <button
          type="button"
          onClick={() => void fetchJobs()}
          className="inline-flex items-center gap-1 text-[11px] text-[var(--crivo-text-secondary)] hover:text-emerald-500 cursor-pointer"
        >
          <RefreshCw className="w-3 h-3" />
        </button>
      </div>
      <div className="space-y-1.5">
        {jobs.slice(0, 5).map((job) => (
          <div
            key={job.id}
            className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2"
          >
            <div className="flex items-center gap-2 min-w-0">
              {(job.status === 'queued' || job.status === 'running') && (
                <Loader2 className="w-3.5 h-3.5 animate-spin text-emerald-500 shrink-0" />
              )}
              <span className="font-mono font-semibold">{job.job_type}</span>
              <span className="text-[11px] text-[var(--crivo-text-secondary)] truncate">
                {job.status} ({job.progress}%) — {job.progress_message}
              </span>
            </div>
            <div className="flex items-center gap-1.5">
              {(job.status === 'queued' || job.status === 'running') && (
                <button
                  type="button"
                  disabled={busyId === job.id}
                  onClick={async () => {
                    setBusyId(job.id);
                    try {
                      await transport.cancelJob(reviewId, job.id);
                      await fetchJobs();
                    } finally {
                      setBusyId(null);
                    }
                  }}
                  title="Cancel"
                  className="text-rose-500 hover:bg-rose-500/10 p-1 rounded cursor-pointer"
                >
                  <XCircle className="w-3.5 h-3.5" />
                </button>
              )}
              {(job.status === 'failed' || job.status === 'cancelled') && (
                <button
                  type="button"
                  disabled={busyId === job.id}
                  onClick={async () => {
                    setBusyId(job.id);
                    try {
                      await transport.retryJob(reviewId, job.id);
                      await fetchJobs();
                    } finally {
                      setBusyId(null);
                    }
                  }}
                  title="Retry"
                  className="text-emerald-500 hover:bg-emerald-500/10 p-1 rounded cursor-pointer"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};
