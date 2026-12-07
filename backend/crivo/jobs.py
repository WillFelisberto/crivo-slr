"""Durable SQLite-backed background job queue, worker, retry & crash recovery."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import sqlite3
import threading
import time
from typing import TYPE_CHECKING, Any

import httpx

from crivo.auth import AuthService, NotFoundError, RateLimitError, ValidationError
from crivo.config import CrivoSettings
from crivo.db import Database, json_dumps, json_loads, new_id, utc_now_iso
from crivo.models import BackgroundJobRecord, BackgroundJobType

if TYPE_CHECKING:
    from crivo.service import CrivoService


MAX_ACTIVE_JOBS_PER_REVIEW = 5
MAX_ACTIVE_JOBS_PER_USER = 5


class TransientJobError(RuntimeError):
    """Explicitly transient failure eligible for exponential backoff retry."""


def _is_transient_exception(exc: Exception) -> bool:
    return isinstance(
        exc,
        (
            TransientJobError,
            TimeoutError,
            httpx.TimeoutException,
            httpx.TransportError,
            sqlite3.OperationalError,
        ),
    )


def _row_to_job(row: sqlite3.Row) -> BackgroundJobRecord:
    return BackgroundJobRecord(
        id=row["id"],
        review_id=row["review_id"],
        requested_by=row["requested_by"],
        job_type=row["job_type"],
        payload_json=json_loads(row["payload_json"], {}),
        status=row["status"],
        progress=int(row["progress"]),
        progress_message=row["progress_message"],
        attempts=int(row["attempts"]),
        max_attempts=int(row["max_attempts"]),
        next_retry_at=row["next_retry_at"],
        idempotency_key=row["idempotency_key"],
        result_json=json_loads(row["result_json"], {}),
        error=row["error"],
        error_kind=row["error_kind"],
        cancel_requested=bool(row["cancel_requested"]),
        created_at=row["created_at"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        updated_at=row["updated_at"],
    )


class JobQueueManager:
    """SQLite WAL durable job queue with idempotency, retries, and crash recovery."""

    def __init__(self, db: Database, service: CrivoService, *, max_workers: int = 2) -> None:
        self.db = db
        self.service = service
        self.max_workers = max(1, max_workers)
        self._stop_event = threading.Event()
        self._worker_thread: threading.Thread | None = None
        self._executor: ThreadPoolExecutor | None = None
        self._lock = threading.Lock()

    def recover_interrupted_jobs(self) -> int:
        """Reset any jobs left in 'running' state after a crash/restart."""
        now = utc_now_iso()
        recovered = 0
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM background_jobs WHERE status = 'running'"
            ).fetchall()
            for r in rows:
                attempts = int(r["attempts"])
                max_attempts = int(r["max_attempts"])
                if attempts < max_attempts:
                    conn.execute(
                        """
                        UPDATE background_jobs
                        SET status = 'queued',
                            next_retry_at = NULL,
                            progress_message = 'Recovered after restart',
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (now, r["id"]),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE background_jobs
                        SET status = 'failed',
                            error = 'Interrupted after max attempts during restart.',
                            error_kind = 'transient',
                            finished_at = ?,
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (now, now, r["id"]),
                    )
                recovered += 1
        return recovered

    def enqueue_job(
        self,
        *,
        review_id: str,
        requested_by: str,
        job_type: BackgroundJobType,
        payload: dict[str, Any] | None = None,
        idempotency_key: str = "",
        max_attempts: int = 3,
    ) -> BackgroundJobRecord:
        cleaned_key = (idempotency_key or "").strip()
        now = utc_now_iso()
        with self.db.connect() as conn:
            if cleaned_key:
                existing = conn.execute(
                    """
                    SELECT * FROM background_jobs
                    WHERE review_id = ? AND idempotency_key = ?
                      AND status IN ('queued', 'running', 'completed')
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (review_id, cleaned_key),
                ).fetchone()
                if existing is not None:
                    return _row_to_job(existing)

            rev_active = int(
                conn.execute(
                    "SELECT COUNT(*) FROM background_jobs WHERE review_id = ? AND status IN ('queued', 'running')",
                    (review_id,),
                ).fetchone()[0]
            )
            if rev_active >= MAX_ACTIVE_JOBS_PER_REVIEW:
                raise RateLimitError(
                    f"Too many active background jobs for review '{review_id}' (limit={MAX_ACTIVE_JOBS_PER_REVIEW})."
                )
            usr_active = int(
                conn.execute(
                    "SELECT COUNT(*) FROM background_jobs WHERE requested_by = ? AND status IN ('queued', 'running')",
                    (requested_by,),
                ).fetchone()[0]
            )
            if usr_active >= MAX_ACTIVE_JOBS_PER_USER:
                raise RateLimitError(
                    f"Too many active background jobs for user (limit={MAX_ACTIVE_JOBS_PER_USER})."
                )

            job_id = new_id()
            conn.execute(
                """
                INSERT INTO background_jobs (
                    id, review_id, requested_by, job_type, payload_json,
                    status, progress, progress_message, attempts, max_attempts,
                    idempotency_key, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'queued', 0, 'Queued', 0, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    review_id,
                    requested_by,
                    job_type,
                    json_dumps(payload or {}),
                    max_attempts,
                    cleaned_key,
                    now,
                    now,
                ),
            )
            self.db.record_audit(
                conn,
                action="job.queued",
                target_type="background_job",
                target_id=job_id,
                user_id=requested_by,
                review_id=review_id,
                details={"job_type": job_type, "idempotency_key": cleaned_key},
            )
            row = conn.execute(
                "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
            ).fetchone()
            assert row is not None
            return _row_to_job(row)

    def get_job(self, review_id: str, job_id: str) -> BackgroundJobRecord:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM background_jobs WHERE id = ? AND review_id = ? LIMIT 1",
                (job_id, review_id),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Background job '{job_id}' not found.")
            return _row_to_job(row)

    def list_jobs(self, review_id: str, *, limit: int = 50) -> list[BackgroundJobRecord]:
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM background_jobs
                WHERE review_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (review_id, max(1, min(limit, 200))),
            ).fetchall()
        return [_row_to_job(r) for r in rows]

    def cancel_job(
        self, review_id: str, job_id: str, caller_user_id: str
    ) -> BackgroundJobRecord:
        now = utc_now_iso()
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM background_jobs WHERE id = ? AND review_id = ? LIMIT 1",
                (job_id, review_id),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Background job '{job_id}' not found.")
            if row["status"] in ("completed", "failed", "cancelled"):
                return _row_to_job(row)
            if row["status"] == "queued":
                conn.execute(
                    """
                    UPDATE background_jobs
                    SET status = 'cancelled', cancel_requested = 1,
                        progress_message = 'Cancelled', finished_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (now, now, job_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE background_jobs
                    SET cancel_requested = 1, progress_message = 'Cancelling...', updated_at = ?
                    WHERE id = ?
                    """,
                    (now, job_id),
                )
            self.db.record_audit(
                conn,
                action="job.cancelled",
                target_type="background_job",
                target_id=job_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={"job_type": row["job_type"]},
            )
            updated = conn.execute(
                "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
            ).fetchone()
            assert updated is not None
            return _row_to_job(updated)

    def retry_job(
        self, review_id: str, job_id: str, caller_user_id: str
    ) -> BackgroundJobRecord:
        now = utc_now_iso()
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM background_jobs WHERE id = ? AND review_id = ? LIMIT 1",
                (job_id, review_id),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Background job '{job_id}' not found.")
            if row["status"] not in ("failed", "cancelled"):
                raise ValidationError("Only failed or cancelled jobs can be retried.")
            conn.execute(
                """
                UPDATE background_jobs
                SET status = 'queued',
                    next_retry_at = NULL,
                    cancel_requested = 0,
                    error = '',
                    error_kind = '',
                    max_attempts = CASE WHEN attempts >= max_attempts THEN attempts + 1 ELSE max_attempts END,
                    progress_message = 'Retry queued',
                    finished_at = NULL,
                    updated_at = ?
                WHERE id = ?
                """,
                (now, job_id),
            )
            self.db.record_audit(
                conn,
                action="job.retried",
                target_type="background_job",
                target_id=job_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={"job_type": row["job_type"]},
            )
            updated = conn.execute(
                "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
            ).fetchone()
            assert updated is not None
            return _row_to_job(updated)

    def _claim_next_job(self) -> BackgroundJobRecord | None:
        now = utc_now_iso()
        with self._lock:
            with self.db.connect() as conn:
                row = conn.execute(
                    """
                    SELECT * FROM background_jobs
                    WHERE status = 'queued'
                      AND (next_retry_at IS NULL OR next_retry_at <= ?)
                    ORDER BY created_at ASC
                    LIMIT 1
                    """,
                    (now,),
                ).fetchone()
                if row is None:
                    return None
                cur = conn.execute(
                    """
                    UPDATE background_jobs
                    SET status = 'running',
                        attempts = attempts + 1,
                        started_at = COALESCE(started_at, ?),
                        progress = 10,
                        progress_message = 'Running',
                        updated_at = ?
                    WHERE id = ? AND status = 'queued'
                    """,
                    (now, now, row["id"]),
                )
                if cur.rowcount != 1:
                    return None
                claimed = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (row["id"],)
                ).fetchone()
                return _row_to_job(claimed) if claimed else None

    def _execute_job(self, job: BackgroundJobRecord) -> dict[str, Any]:
        p = job.payload_json
        if job.job_type == "deduplication":
            rep = self.service.run_deduplication(
                job.review_id,
                job.requested_by,
                auto_resolve=bool(p.get("auto_resolve", False)),
            )
            return rep.model_dump()
        if job.job_type == "compute_ratings":
            rep = self.service.compute_ai_ratings(job.review_id, job.requested_by)
            return rep.model_dump()
        if job.job_type == "fetch_open_access_pdfs":
            rep = self.service.fetch_open_access_pdfs(
                job.review_id,
                job.requested_by,
                article_ids=p.get("article_ids"),
            )
            return rep.model_dump()
        if job.job_type == "snowballing":
            rep = self.service.run_snowballing(
                job.review_id,
                job.requested_by,
                direction=p.get("direction", "both"),
                max_seeds=int(p.get("max_seeds", 15)),
                per_seed_limit=int(p.get("per_seed_limit", 10)),
            )
            return rep.model_dump()
        if job.job_type == "export_zip":
            zip_bytes = self.service.export_scientific_zip(
                job.review_id, job.requested_by, p
            )
            exports_dir = self.service.settings.data_dir / "exports"
            exports_dir.mkdir(parents=True, exist_ok=True)
            out_path = exports_dir / f"{job.id}.zip"
            out_path.write_bytes(zip_bytes)
            return {
                "byte_length": len(zip_bytes),
                "status": "ready",
                "file_path": str(out_path),
            }
        raise ValidationError(f"Unsupported job_type: {job.job_type}")

    def process_next_job(self) -> BackgroundJobRecord | None:
        """Claim and execute a single queued job synchronously (useful for workers and tests)."""
        job = self._claim_next_job()
        if job is None:
            return None
        return self._run_claimed_job(job)

    def _run_claimed_job(self, job: BackgroundJobRecord) -> BackgroundJobRecord:

        try:
            result = self._execute_job(job)
            now = utc_now_iso()
            with self.db.connect() as conn:
                fresh = conn.execute(
                    "SELECT cancel_requested FROM background_jobs WHERE id = ?",
                    (job.id,),
                ).fetchone()
                if fresh and bool(fresh["cancel_requested"]):
                    conn.execute(
                        """
                        UPDATE background_jobs
                        SET status = 'cancelled',
                            progress_message = 'Cancelled',
                            finished_at = ?,
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (now, now, job.id),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE background_jobs
                        SET status = 'completed',
                            progress = 100,
                            progress_message = 'Completed',
                            result_json = ?,
                            error = '',
                            error_kind = '',
                            finished_at = ?,
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (json_dumps(result), now, now, job.id),
                    )
                    self.db.record_audit(
                        conn,
                        action="job.completed",
                        target_type="background_job",
                        target_id=job.id,
                        user_id=job.requested_by,
                        review_id=job.review_id,
                        details={"job_type": job.job_type, "attempts": job.attempts},
                    )
        except Exception as exc:
            now_dt = datetime.now(UTC)
            now = now_dt.isoformat()
            transient = _is_transient_exception(exc)
            error_kind = "transient" if transient else "permanent"
            can_retry = transient and job.attempts < job.max_attempts
            with self.db.connect() as conn:
                if can_retry:
                    delay_s = min(60, 2 ** job.attempts)
                    retry_at = (now_dt + timedelta(seconds=delay_s)).isoformat()
                    conn.execute(
                        """
                        UPDATE background_jobs
                        SET status = 'queued',
                            next_retry_at = ?,
                            error = ?,
                            error_kind = ?,
                            progress_message = ?,
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            retry_at,
                            str(exc),
                            error_kind,
                            f"Transient error; retry scheduled (attempt {job.attempts}/{job.max_attempts})",
                            now,
                            job.id,
                        ),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE background_jobs
                        SET status = 'failed',
                            error = ?,
                            error_kind = ?,
                            progress_message = 'Failed',
                            finished_at = ?,
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (str(exc), error_kind, now, now, job.id),
                    )
                    self.db.record_audit(
                        conn,
                        action="job.failed",
                        target_type="background_job",
                        target_id=job.id,
                        user_id=job.requested_by,
                        review_id=job.review_id,
                        details={
                            "job_type": job.job_type,
                            "error_kind": error_kind,
                            "error": str(exc)[:300],
                        },
                    )
        return self.get_job(job.review_id, job.id)

    def start_background_worker(self, *, poll_interval: float = 0.5) -> None:
        if self._worker_thread is not None and self._worker_thread.is_alive():
            return
        self.recover_interrupted_jobs()
        self._stop_event.clear()
        self._executor = ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix="crivo-job")

        def _loop() -> None:
            active_futures: set[Any] = set()
            while not self._stop_event.is_set():
                done = {f for f in active_futures if f.done()}
                active_futures -= done
                if len(active_futures) < self.max_workers:
                    job = self._claim_next_job()
                    if job is not None and self._executor is not None:
                        active_futures.add(self._executor.submit(self._run_claimed_job, job))
                        continue
                self._stop_event.wait(poll_interval)

        self._worker_thread = threading.Thread(target=_loop, daemon=True, name="crivo-job-poller")
        self._worker_thread.start()

    def stop_background_worker(self) -> None:
        self._stop_event.set()
        if self._worker_thread is not None:
            self._worker_thread.join(timeout=2.0)
        if self._executor is not None:
            self._executor.shutdown(wait=False)


def main() -> None:
    """Standalone durable worker process entrypoint (used by docker-compose worker)."""
    from crivo.service import CrivoService

    parser = argparse.ArgumentParser(description="Run Crivo SLR Background Job Worker")
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--poll-interval", type=float, default=1.0)
    args = parser.parse_args()

    settings = CrivoSettings.from_env(data_dir=args.data_dir)
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    auth.bootstrap_defaults()
    service = CrivoService(db, settings, auth)
    manager = JobQueueManager(db, service)
    manager.recover_interrupted_jobs()
    try:
        while True:
            job = manager.process_next_job()
            if job is None:
                time.sleep(args.poll_interval)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
