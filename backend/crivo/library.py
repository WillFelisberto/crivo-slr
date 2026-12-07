"""Personal My Library backend: private PDF storage, SHA-256 deduplication, quotas, review linking, and items."""

from __future__ import annotations

import hashlib
from pathlib import Path
import sqlite3
from typing import Any

from crivo.auth import AuthService, ConflictError, NotFoundError, ValidationError
from crivo.config import CrivoSettings
from crivo.db import Database, json_dumps, json_loads, new_id, utc_now_iso
from crivo.dedup import normalize_arxiv_id, normalize_doi, normalize_pmid, normalize_title
from crivo.models import (
    ArticlePdfInfo,
    BulkLibraryAttachEntry,
    BulkLibraryAttachReport,
    BulkLibraryAttachUnmatched,
    LibraryDeletePreview,
    LibraryFileRecord,
    LibraryItemCreateRequest,
    LibraryItemRecord,
    LibraryQuotaInfo,
    LibraryReviewLinkInfo,
    LibraryUploadResult,
    PdfPageText,
    PdfSource,
    Permission,
)
from crivo.pdf_manager import (
    _ARXIV_SCAN_RE,
    _DOI_SCAN_RE,
    _PMID_SCAN_RE,
    _compute_is_scanned,
    _match_single_pdf_to_corpus,
    _sync_primary_article_pdf,
    extract_pdf_pages,
)


def _detect_identifiers(
    filename: str, pages: list[PdfPageText]
) -> tuple[str | None, str | None, str | None]:
    stem_raw = Path(filename).stem.replace("_", "/")
    front_text = f"{filename}\n{stem_raw}\n" + "\n".join(p.text for p in pages[:2])

    detected_doi: str | None = None
    for m in _DOI_SCAN_RE.finditer(front_text):
        detected_doi = normalize_doi(m.group(1))
        if detected_doi:
            break

    detected_pmid: str | None = None
    for m in _PMID_SCAN_RE.finditer(front_text):
        detected_pmid = normalize_pmid(m.group(1))
        if detected_pmid:
            break

    detected_arxiv: str | None = None
    for m in _ARXIV_SCAN_RE.finditer(front_text):
        detected_arxiv = normalize_arxiv_id(m.group(1))
        if detected_arxiv:
            break
    if not detected_arxiv:
        detected_arxiv = normalize_arxiv_id(Path(filename).stem)

    return detected_doi, detected_pmid, detected_arxiv


def _resolve_library_path(settings: CrivoSettings, storage_key: str) -> Path:
    root = settings.library_dir.resolve()
    resolved = (root / storage_key).resolve()
    if not resolved.is_relative_to(root):
        raise ValidationError("Invalid library storage path.")
    return resolved


def _compute_quota_in_tx(
    conn: sqlite3.Connection, settings: CrivoSettings, user_id: str
) -> LibraryQuotaInfo:
    row = conn.execute(
        """
        SELECT COALESCE(SUM(size_bytes), 0) AS used_bytes,
               COUNT(*) AS file_count
        FROM library_files
        WHERE user_id = ?
        """,
        (user_id,),
    ).fetchone()
    unique_row = conn.execute(
        """
        SELECT COALESCE(SUM(size_bytes), 0) AS unique_bytes
        FROM (
            SELECT DISTINCT storage_key, size_bytes
            FROM library_files
            WHERE user_id = ?
        )
        """,
        (user_id,),
    ).fetchone()
    used_bytes = int(row["used_bytes"] or 0)
    unique_disk_bytes = int(unique_row["unique_bytes"] or 0)
    file_count = int(row["file_count"] or 0)
    quota_bytes = max(1, int(settings.library_user_quota_bytes))
    percent_used = round(min(100.0, (used_bytes / quota_bytes) * 100.0), 2)
    return LibraryQuotaInfo(
        used_bytes=used_bytes,
        unique_disk_bytes=unique_disk_bytes,
        quota_bytes=quota_bytes,
        max_file_bytes=int(settings.library_max_file_bytes),
        file_count=file_count,
        percent_used=percent_used,
    )


def _fetch_links_for_files(
    conn: sqlite3.Connection, user_id: str, file_ids: list[str]
) -> dict[str, list[LibraryReviewLinkInfo]]:
    if not file_ids:
        return {}
    placeholders = ",".join("?" for _ in file_ids)
    rows = conn.execute(
        f"""
        SELECT lrl.id, lrl.library_file_id, lrl.review_id, lrl.article_id, lrl.created_at,
               r.title AS review_title, a.title AS article_title
        FROM library_review_links lrl
        JOIN reviews r ON r.id = lrl.review_id
        JOIN articles a ON a.id = lrl.article_id
        WHERE lrl.user_id = ? AND lrl.library_file_id IN ({placeholders})
          AND COALESCE(a.record_status, 'active') = 'active'
          AND r.deleted_at IS NULL
        ORDER BY lrl.created_at DESC
        """,
        [user_id, *file_ids],
    ).fetchall()
    grouped: dict[str, list[LibraryReviewLinkInfo]] = {}
    for r in rows:
        info = LibraryReviewLinkInfo(
            id=str(r["id"]),
            library_file_id=str(r["library_file_id"]),
            review_id=str(r["review_id"]),
            review_title=str(r["review_title"]),
            article_id=str(r["article_id"]),
            article_title=str(r["article_title"]),
            created_at=str(r["created_at"]),
        )
        grouped.setdefault(info.library_file_id, []).append(info)
    return grouped


def _row_to_library_file(
    row: sqlite3.Row, links: list[LibraryReviewLinkInfo] | None = None
) -> LibraryFileRecord:
    return LibraryFileRecord(
        id=str(row["id"]),
        user_id=str(row["user_id"]),
        sha256=str(row["sha256"]),
        size_bytes=int(row["size_bytes"]),
        mime_type=str(row["mime_type"]),
        original_filename=str(row["original_filename"]),
        display_name=str(row["display_name"]),
        page_count=int(row["page_count"] or 0),
        extraction_status=str(row["extraction_status"] or "ready"),  # type: ignore[arg-type]
        metadata_title=str(row["metadata_title"] or ""),
        detected_doi=row["detected_doi"],
        detected_pmid=row["detected_pmid"],
        detected_arxiv_id=row["detected_arxiv_id"],
        links=links if links is not None else [],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def get_library_quota(
    db: Database, settings: CrivoSettings, user_id: str
) -> LibraryQuotaInfo:
    with db.connect() as conn:
        return _compute_quota_in_tx(conn, settings, user_id)


def upload_library_file(
    db: Database,
    settings: CrivoSettings,
    *,
    user_id: str,
    filename: str,
    pdf_bytes: bytes,
    display_name: str | None = None,
    allow_duplicate: bool = False,
) -> LibraryUploadResult:
    """Validate, hash-deduplicate per user, enforce quota, and store a private PDF in My Library."""
    if not pdf_bytes:
        raise ValidationError("Empty PDF upload is not allowed.")
    size_bytes = len(pdf_bytes)
    if size_bytes > settings.library_max_file_bytes:
        raise ValidationError(
            f"File size ({size_bytes} bytes) exceeds maximum allowed limit ({settings.library_max_file_bytes} bytes)."
        )

    safe_original = Path(filename or "document.pdf").name
    clean_display = (display_name or safe_original).strip() or safe_original

    # Validate PDF magic signature + parse pages cleanly via PyMuPDF
    page_count, pages, meta_title = extract_pdf_pages(pdf_bytes)
    detected_doi, detected_pmid, detected_arxiv = _detect_identifiers(safe_original, pages)
    sha256 = hashlib.sha256(pdf_bytes).hexdigest()
    now = utc_now_iso()

    with db.connect() as conn:
        if settings.library_dedup_by_hash and not allow_duplicate:
            existing = conn.execute(
                """
                SELECT * FROM library_files
                WHERE user_id = ? AND sha256 = ?
                ORDER BY created_at ASC
                LIMIT 1
                """,
                (user_id, sha256),
            ).fetchone()
            if existing is not None:
                links_map = _fetch_links_for_files(conn, user_id, [str(existing["id"])])
                quota = _compute_quota_in_tx(conn, settings, user_id)
                return LibraryUploadResult(
                    file=_row_to_library_file(existing, links_map.get(str(existing["id"]), [])),
                    deduplicated=True,
                    quota=quota,
                )

        quota_before = _compute_quota_in_tx(conn, settings, user_id)
        if quota_before.used_bytes + size_bytes > settings.library_user_quota_bytes:
            raise ValidationError(
                f"Library storage quota exceeded: used {quota_before.used_bytes} + {size_bytes} > {settings.library_user_quota_bytes} bytes."
            )

        file_id = new_id()
        storage_key = (
            f"{user_id}/{sha256}.pdf"
            if settings.library_dedup_by_hash
            else f"{user_id}/{file_id}.pdf"
        )
        dest_path = _resolve_library_path(settings, storage_key)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        if not dest_path.exists():
            dest_path.write_bytes(pdf_bytes)

        serialized_pages = json_dumps([p.model_dump() for p in pages])
        conn.execute(
            """
            INSERT INTO library_files (
                id, user_id, sha256, size_bytes, mime_type, original_filename, display_name,
                storage_key, page_count, extraction_status, extracted_pages_json,
                metadata_title, detected_doi, detected_pmid, detected_arxiv_id,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'application/pdf', ?, ?, ?, ?, 'ready', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                file_id,
                user_id,
                sha256,
                size_bytes,
                safe_original,
                clean_display,
                storage_key,
                page_count,
                serialized_pages,
                meta_title,
                detected_doi,
                detected_pmid,
                detected_arxiv,
                now,
                now,
            ),
        )
        db.record_audit(
            conn,
            action="library.file_uploaded",
            target_type="library_file",
            target_id=file_id,
            user_id=user_id,
            review_id=None,
            details={
                "filename": safe_original,
                "sha256": sha256,
                "size_bytes": size_bytes,
                "page_count": page_count,
            },
        )
        created_row = conn.execute(
            "SELECT * FROM library_files WHERE id = ? AND user_id = ?",
            (file_id, user_id),
        ).fetchone()
        assert created_row is not None
        quota_after = _compute_quota_in_tx(conn, settings, user_id)

    return LibraryUploadResult(
        file=_row_to_library_file(created_row, []),
        deduplicated=False,
        quota=quota_after,
    )


def list_library_files(
    db: Database,
    *,
    user_id: str,
    search: str = "",
    limit: int = 200,
    offset: int = 0,
) -> list[LibraryFileRecord]:
    clauses = ["user_id = ?"]
    params: list[Any] = [user_id]
    if search.strip():
        sq = f"%{search.strip()}%"
        clauses.append(
            "(display_name LIKE ? OR original_filename LIKE ? OR metadata_title LIKE ? OR detected_doi LIKE ?)"
        )
        params.extend([sq, sq, sq, sq])
    where_sql = " AND ".join(clauses)
    params.extend([max(1, limit), max(0, offset)])
    with db.connect() as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM library_files
            WHERE {where_sql}
            ORDER BY created_at DESC, rowid DESC
            LIMIT ? OFFSET ?
            """,
            params,
        ).fetchall()
        links_map = _fetch_links_for_files(conn, user_id, [str(r["id"]) for r in rows])
    return [_row_to_library_file(r, links_map.get(str(r["id"]), [])) for r in rows]


def get_library_file(db: Database, *, user_id: str, file_id: str) -> LibraryFileRecord:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT * FROM library_files WHERE id = ? AND user_id = ?",
            (file_id, user_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Library file '{file_id}' not found.")
        links_map = _fetch_links_for_files(conn, user_id, [file_id])
    return _row_to_library_file(row, links_map.get(file_id, []))


def get_library_file_path(
    db: Database, settings: CrivoSettings, *, user_id: str, file_id: str
) -> tuple[Path, str]:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT storage_key, display_name, original_filename FROM library_files WHERE id = ? AND user_id = ?",
            (file_id, user_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Library file '{file_id}' not found.")
    path = _resolve_library_path(settings, str(row["storage_key"]))
    if not path.exists():
        raise NotFoundError(f"Physical file missing for library record '{file_id}'.")
    download_name = str(row["original_filename"] or f"{row['display_name']}.pdf")
    return path, download_name


def rename_library_file(
    db: Database, *, user_id: str, file_id: str, display_name: str
) -> LibraryFileRecord:
    cleaned = display_name.strip()
    if not cleaned:
        raise ValidationError("Display name cannot be empty.")
    now = utc_now_iso()
    with db.connect() as conn:
        row = conn.execute(
            "SELECT id FROM library_files WHERE id = ? AND user_id = ?",
            (file_id, user_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Library file '{file_id}' not found.")
        conn.execute(
            "UPDATE library_files SET display_name = ?, updated_at = ? WHERE id = ? AND user_id = ?",
            (cleaned, now, file_id, user_id),
        )
        db.record_audit(
            conn,
            action="library.file_renamed",
            target_type="library_file",
            target_id=file_id,
            user_id=user_id,
            review_id=None,
            details={"display_name": cleaned},
        )
    return get_library_file(db, user_id=user_id, file_id=file_id)


def preview_library_file_deletion(
    db: Database, *, user_id: str, file_id: str
) -> LibraryDeletePreview:
    rec = get_library_file(db, user_id=user_id, file_id=file_id)
    return LibraryDeletePreview(
        file_id=rec.id,
        display_name=rec.display_name,
        affected_links_count=len(rec.links),
        affected_links=rec.links,
    )


def delete_library_file(
    db: Database,
    settings: CrivoSettings,
    *,
    user_id: str,
    file_id: str,
    force: bool = False,
) -> dict[str, Any]:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT id, storage_key, display_name FROM library_files WHERE id = ? AND user_id = ?",
            (file_id, user_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Library file '{file_id}' not found.")

        links_map = _fetch_links_for_files(conn, user_id, [file_id])
        active_links = links_map.get(file_id, [])
        if active_links and not force:
            raise ConflictError(
                f"Library file '{row['display_name']}' is currently attached to {len(active_links)} review article(s). Pass force=true to detach and delete."
            )

        affected_att_rows = conn.execute(
            "SELECT DISTINCT article_id FROM article_attachments WHERE library_file_id = ? AND status = 'active'",
            (file_id,),
        ).fetchall()
        affected_pdf_rows = conn.execute(
            "SELECT article_id FROM article_pdfs WHERE library_file_id = ?",
            (file_id,),
        ).fetchall()
        affected_art_ids = list(
            dict.fromkeys(
                [str(r["article_id"]) for r in affected_att_rows]
                + [str(r["article_id"]) for r in affected_pdf_rows]
            )
        )
        now_del = utc_now_iso()
        if affected_art_ids:
            conn.execute(
                """
                UPDATE article_attachments
                SET status = 'removed', is_primary = 0, removed_at = ?, removed_by = ?
                WHERE library_file_id = ? AND status = 'active'
                """,
                (now_del, user_id, file_id),
            )
            conn.execute(
                "DELETE FROM article_pdfs WHERE library_file_id = ?",
                (file_id,),
            )
            for aid in affected_art_ids:
                _sync_primary_article_pdf(conn, aid)

        storage_key = str(row["storage_key"])
        conn.execute(
            "DELETE FROM library_files WHERE id = ? AND user_id = ?",
            (file_id, user_id),
        )
        remaining_refs = int(
            conn.execute(
                "SELECT COUNT(*) FROM library_files WHERE user_id = ? AND storage_key = ?",
                (user_id, storage_key),
            ).fetchone()[0]
        )
        db.record_audit(
            conn,
            action="library.file_deleted",
            target_type="library_file",
            target_id=file_id,
            user_id=user_id,
            review_id=None,
            details={
                "display_name": str(row["display_name"]),
                "detached_articles": len(affected_art_ids),
            },
        )

    if remaining_refs == 0:
        try:
            _resolve_library_path(settings, storage_key).unlink(missing_ok=True)
        except OSError:
            pass

    return {
        "deleted": True,
        "file_id": file_id,
        "detached_articles_count": len(affected_art_ids),
    }


def attach_library_file_to_article(
    db: Database,
    settings: CrivoSettings,
    auth: AuthService,
    *,
    user_id: str,
    file_id: str,
    review_id: str,
    article_id: str,
) -> ArticlePdfInfo:
    """Attach a user's My Library PDF to a review article without duplicating bytes on disk."""
    auth.require_permission(review_id, user_id, Permission.SCREEN_AND_EXTRACT)
    now = utc_now_iso()

    with db.connect() as conn:
        lib_row = conn.execute(
            "SELECT * FROM library_files WHERE id = ? AND user_id = ?",
            (file_id, user_id),
        ).fetchone()
        if lib_row is None:
            raise NotFoundError(f"Library file '{file_id}' not found.")

        art_row = conn.execute(
            """
            SELECT id, COALESCE(record_status, 'active') AS record_status
            FROM articles
            WHERE id = ? AND review_id = ?
            """,
            (article_id, review_id),
        ).fetchone()
        if art_row is None:
            raise NotFoundError(f"Article '{article_id}' not found in review '{review_id}'.")
        if art_row["record_status"] == "deleted":
            raise ValidationError("Cannot attach PDF to a trashed article.")

        abs_path = _resolve_library_path(settings, str(lib_row["storage_key"]))
        if not abs_path.exists():
            raise NotFoundError(f"Physical file missing for library record '{file_id}'.")

        # Remove any stale link on this article before re-linking
        conn.execute(
            "DELETE FROM library_review_links WHERE article_id = ? AND review_id = ?",
            (article_id, review_id),
        )
        conn.execute(
            "UPDATE article_attachments SET is_primary = 0 WHERE article_id = ? AND status = 'active'",
            (article_id,),
        )
        pdf_id = new_id()
        pages_raw = json_loads(lib_row["extracted_pages_json"], default=[])
        pages_objs = [PdfPageText.model_validate(item) for item in pages_raw]
        is_scanned = _compute_is_scanned(
            pages_objs, min_chars_per_page=settings.pdf_ocr_min_chars_per_page
        )
        pipeline_status = "ocr_pending" if is_scanned else "ready"
        ver_row = conn.execute(
            "SELECT COALESCE(MAX(version), 0) FROM article_attachments WHERE article_id = ? AND attachment_type = 'published'",
            (article_id,),
        ).fetchone()
        next_ver = int(ver_row[0] or 0) + 1

        conn.execute(
            """
            INSERT INTO article_attachments (
                id, review_id, article_id, attachment_type, file_path,
                original_filename, sha256, size_bytes, source, version,
                is_primary, pipeline_status, pipeline_error, page_count,
                extracted_pages_json, ocr_pages_json, ocr_applied, ocr_provider,
                ocr_error, library_file_id, uploaded_by, status, created_at
            ) VALUES (?, ?, ?, 'published', ?, ?, ?, ?, 'library', ?, 1, ?, '', ?, ?, '[]', 0, '', '', ?, ?, 'active', ?)
            """,
            (
                pdf_id,
                review_id,
                article_id,
                str(abs_path),
                str(lib_row["original_filename"]),
                str(lib_row["sha256"]),
                int(lib_row["size_bytes"] or 0),
                next_ver,
                pipeline_status,
                int(lib_row["page_count"] or 0),
                str(lib_row["extracted_pages_json"] or "[]"),
                file_id,
                user_id,
                now,
            ),
        )
        _sync_primary_article_pdf(conn, article_id)
        conn.execute(
            """
            INSERT OR IGNORE INTO library_review_links (
                id, library_file_id, user_id, review_id, article_id, attached_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (new_id(), file_id, user_id, review_id, article_id, user_id, now),
        )
        db.record_audit(
            conn,
            action="library.file_attached",
            target_type="article",
            target_id=article_id,
            user_id=user_id,
            review_id=review_id,
            details={
                "attachment_id": pdf_id,
                "library_file_id": file_id,
                "sha256": str(lib_row["sha256"]),
                "filename": str(lib_row["original_filename"]),
            },
        )

    return ArticlePdfInfo(
        id=pdf_id,
        article_id=article_id,
        original_filename=str(lib_row["original_filename"]),
        source=PdfSource.UPLOAD,
        page_count=int(lib_row["page_count"] or 0),
        created_at=now,
        sha256=str(lib_row["sha256"]),
        attachment_type="published",
        version=next_ver,
        is_primary=True,
        pipeline_status=pipeline_status,
        ocr_applied=False,
    )


def detach_article_pdf(
    db: Database,
    auth: AuthService,
    *,
    user_id: str,
    review_id: str,
    article_id: str,
) -> dict[str, Any]:
    """Detach an attached PDF (preserving My Library file and bytes intact)."""
    auth.require_permission(review_id, user_id, Permission.SCREEN_AND_EXTRACT)
    with db.connect() as conn:
        art_row = conn.execute(
            "SELECT id FROM articles WHERE id = ? AND review_id = ?",
            (article_id, review_id),
        ).fetchone()
        if art_row is None:
            raise NotFoundError(f"Article '{article_id}' not found in review '{review_id}'.")

        pdf_row = conn.execute(
            "SELECT id, library_file_id FROM article_pdfs WHERE article_id = ?",
            (article_id,),
        ).fetchone()
        conn.execute(
            """
            UPDATE article_attachments
            SET status = 'removed', is_primary = 0, removed_at = ?, removed_by = ?
            WHERE article_id = ? AND status = 'active'
            """,
            (utc_now_iso(), user_id, article_id),
        )
        conn.execute("DELETE FROM article_pdfs WHERE article_id = ?", (article_id,))
        conn.execute(
            "DELETE FROM library_review_links WHERE article_id = ? AND review_id = ?",
            (article_id, review_id),
        )
        conn.execute(
            "UPDATE articles SET pdf_status = 'none' WHERE id = ?",
            (article_id,),
        )
        db.record_audit(
            conn,
            action="article.pdf_detached",
            target_type="article",
            target_id=article_id,
            user_id=user_id,
            review_id=review_id,
            details={
                "had_pdf": pdf_row is not None,
                "library_file_id": pdf_row["library_file_id"] if pdf_row else None,
            },
        )
    return {
        "detached": True,
        "article_id": article_id,
        "preserved_in_library": bool(pdf_row and pdf_row["library_file_id"]),
    }


def bulk_attach_library_files_to_review(
    db: Database,
    settings: CrivoSettings,
    auth: AuthService,
    *,
    user_id: str,
    review_id: str,
    file_ids: list[str] | None = None,
) -> BulkLibraryAttachReport:
    """Match user's My Library PDFs against active review articles and attach without byte duplication."""
    auth.require_permission(review_id, user_id, Permission.SCREEN_AND_EXTRACT)
    with db.connect() as conn:
        if file_ids:
            placeholders = ",".join("?" for _ in file_ids)
            lib_rows = conn.execute(
                f"""
                SELECT * FROM library_files
                WHERE user_id = ? AND id IN ({placeholders})
                ORDER BY created_at DESC
                """,
                [user_id, *file_ids],
            ).fetchall()
        else:
            lib_rows = conn.execute(
                "SELECT * FROM library_files WHERE user_id = ? ORDER BY created_at DESC",
                (user_id,),
            ).fetchall()

        art_rows = conn.execute(
            """
            SELECT id, title, normalized_title, doi, pmid, arxiv_id
            FROM articles
            WHERE review_id = ?
              AND dedup_status != 'resolved_duplicate'
              AND COALESCE(record_status, 'active') = 'active'
            """,
            (review_id,),
        ).fetchall()

    articles = [dict(r) for r in art_rows]
    by_doi = {str(a["doi"]): a for a in articles if a.get("doi")}
    by_pmid = {str(a["pmid"]): a for a in articles if a.get("pmid")}
    by_arxiv = {str(a["arxiv_id"]): a for a in articles if a.get("arxiv_id")}

    matched: list[BulkLibraryAttachEntry] = []
    unmatched: list[BulkLibraryAttachUnmatched] = []
    claimed: set[str] = set()

    for lr in lib_rows:
        fid = str(lr["id"])
        fname = str(lr["original_filename"])
        raw_pages = json_loads(lr["extracted_pages_json"], default=[])
        pages = [PdfPageText.model_validate(item) for item in raw_pages]
        art, method, conf, fail_reason = _match_single_pdf_to_corpus(
            fname,
            pages,
            str(lr["metadata_title"] or ""),
            articles,
            by_doi,
            by_pmid,
            by_arxiv,
            claimed,
        )
        if art is None or method is None:
            unmatched.append(
                BulkLibraryAttachUnmatched(
                    file_id=fid,
                    filename=fname,
                    reason=fail_reason or "No matching article found.",
                )
            )
            continue

        attach_library_file_to_article(
            db,
            settings,
            auth,
            user_id=user_id,
            file_id=fid,
            review_id=review_id,
            article_id=str(art["id"]),
        )
        claimed.add(str(art["id"]))
        matched.append(
            BulkLibraryAttachEntry(
                file_id=fid,
                filename=fname,
                article_id=str(art["id"]),
                article_title=str(art["title"]),
                match_method=method,
                confidence=conf,
            )
        )

    return BulkLibraryAttachReport(
        review_id=review_id,
        total_files_checked=len(lib_rows),
        matched_count=len(matched),
        unmatched_count=len(unmatched),
        matched=matched,
        unmatched=unmatched,
    )


# -----------------------------------------------------------------------------
# Personal Bibliographic Items
# -----------------------------------------------------------------------------


def _row_to_library_item(row: sqlite3.Row) -> LibraryItemRecord:
    return LibraryItemRecord(
        id=str(row["id"]),
        user_id=str(row["user_id"]),
        library_file_id=row["library_file_id"],
        title=str(row["title"]),
        abstract=str(row["abstract"] or ""),
        authors=json_loads(row["authors"], default=[]),
        year=row["year"],
        journal=str(row["journal"] or ""),
        doi=row["doi"],
        pmid=row["pmid"],
        arxiv_id=row["arxiv_id"],
        url=str(row["url"] or ""),
        tags=json_loads(row["tags"], default=[]),
        notes=str(row["notes"] or ""),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def create_library_item(
    db: Database, *, user_id: str, req: LibraryItemCreateRequest
) -> LibraryItemRecord:
    now = utc_now_iso()
    item_id = new_id()
    with db.connect() as conn:
        if req.library_file_id:
            lib_row = conn.execute(
                "SELECT id FROM library_files WHERE id = ? AND user_id = ?",
                (req.library_file_id, user_id),
            ).fetchone()
            if lib_row is None:
                raise NotFoundError(f"Library file '{req.library_file_id}' not found.")

        conn.execute(
            """
            INSERT INTO library_items (
                id, user_id, library_file_id, title, normalized_title, abstract,
                authors, year, journal, doi, pmid, arxiv_id, url, tags, notes,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item_id,
                user_id,
                req.library_file_id,
                req.title,
                normalize_title(req.title),
                req.abstract.strip(),
                json_dumps(req.authors),
                req.year,
                req.journal.strip(),
                normalize_doi(req.doi),
                normalize_pmid(req.pmid),
                normalize_arxiv_id(req.arxiv_id),
                req.url.strip(),
                json_dumps(req.tags),
                req.notes.strip(),
                now,
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM library_items WHERE id = ? AND user_id = ?",
            (item_id, user_id),
        ).fetchone()
        assert row is not None
    return _row_to_library_item(row)


def list_library_items(
    db: Database, *, user_id: str, search: str = "", limit: int = 200, offset: int = 0
) -> list[LibraryItemRecord]:
    clauses = ["user_id = ?"]
    params: list[Any] = [user_id]
    if search.strip():
        sq = f"%{search.strip()}%"
        clauses.append("(title LIKE ? OR abstract LIKE ? OR doi LIKE ? OR tags LIKE ?)")
        params.extend([sq, sq, sq, sq])
    where_sql = " AND ".join(clauses)
    params.extend([max(1, limit), max(0, offset)])
    with db.connect() as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM library_items
            WHERE {where_sql}
            ORDER BY created_at DESC, rowid DESC
            LIMIT ? OFFSET ?
            """,
            params,
        ).fetchall()
    return [_row_to_library_item(r) for r in rows]


def delete_library_item(db: Database, *, user_id: str, item_id: str) -> dict[str, Any]:
    with db.connect() as conn:
        cur = conn.execute(
            "DELETE FROM library_items WHERE id = ? AND user_id = ?",
            (item_id, user_id),
        )
        if cur.rowcount == 0:
            raise NotFoundError(f"Library item '{item_id}' not found.")
    return {"deleted": True, "item_id": item_id}
