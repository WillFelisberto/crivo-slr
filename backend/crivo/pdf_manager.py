"""PDF full-text storage, hardened PyMuPDF extraction, multi-attachments, OCR pipeline, PDF-as-reference, Bulk Auto-Matcher, and Open Access waterfall."""

from __future__ import annotations

import hashlib
import ipaddress
from pathlib import Path
import re
import shutil
import sqlite3
import time
from typing import Any, Callable, Literal
from urllib.parse import quote as url_quote, urlparse

import httpx
import pymupdf as fitz
from rapidfuzz import fuzz

from crivo.auth import NotFoundError, ValidationError
from crivo.config import CrivoSettings
from crivo.db import Database, json_dumps, json_loads, new_id, utc_now_iso
from crivo.dedup import (
    normalize_arxiv_id,
    normalize_doi,
    normalize_pmid,
    normalize_title,
)
from crivo.models import (
    ArticleAttachmentInfo,
    ArticleFullTextResponse,
    ArticleInput,
    ArticlePdfInfo,
    ArticleRecord,
    ArticleStage,
    AttachmentType,
    BulkPdfCandidateMatch,
    BulkPdfConfirmAssignment,
    BulkPdfMatchEntry,
    BulkPdfPreviewItem,
    BulkPdfPreviewReport,
    BulkPdfUnmatchedEntry,
    BulkPdfUploadReport,
    ConsensusValue,
    ConfirmPdfReferenceResult,
    DedupStatus,
    EvidenceLocationMatch,
    OcrRunResult,
    OpenAccessFetchReport,
    OpenAccessItemResult,
    PdfPageText,
    PdfPipelineStatus,
    PdfReferenceSuggestion,
    PdfSource,
    PdfStatus,
)
from crivo.parsers import (
    extract_pdf_identifiers_and_heuristics,
    parse_crossref_message_to_article,
    parse_openalex_work_to_article,
)

_DOI_SCAN_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Z0-9]+)\b", re.IGNORECASE)
_PMID_SCAN_RE = re.compile(r"\bPMID\s*[:#]?\s*(\d{5,9})\b", re.IGNORECASE)
_ARXIV_SCAN_RE = re.compile(r"\barXiv\s*:\s*(\d{4}\.\d{4,5}(?:v\d+)?)\b", re.IGNORECASE)
_WHITESPACE_RE = re.compile(r"\s+")

_BLOCKED_OA_HOST_MARKERS = (
    "sci-hub.",
    "libgen.",
    "z-lib.",
    "zlib.",
    "1lib.",
    "ezproxy.",
    ".ezproxy",
    "proxy.lib.",
)


def _compute_is_scanned(pages: list[PdfPageText], *, min_chars_per_page: int = 25) -> bool:
    if not pages:
        return True
    total_non_ws = sum(len("".join(p.text.split())) for p in pages)
    if total_non_ws == 0:
        return True
    return (total_non_ws / max(1, len(pages))) < float(min_chars_per_page)


def extract_pdf_document(
    pdf_bytes: bytes,
    *,
    settings: CrivoSettings | None = None,
) -> tuple[int, list[PdfPageText], dict[str, Any], str, bool]:
    """
    Validate and extract 1-based per-page plain text, metadata dict, SHA-256 hex digest,
    and scanned-PDF heuristic flag using PyMuPDF (`fitz`).

    Enforces configurable file size, page count, extracted-text-size (decompression bomb),
    encryption, and timeout limits.
    """
    max_file_bytes = settings.pdf_max_file_bytes if settings is not None else 50 * 1024 * 1024
    max_pages = settings.pdf_max_pages if settings is not None else 500
    max_chars = settings.pdf_max_extracted_chars if settings is not None else 5_000_000
    timeout_sec = settings.pdf_extract_timeout_seconds if settings is not None else 30.0
    min_chars_per_page = settings.pdf_ocr_min_chars_per_page if settings is not None else 25

    if not pdf_bytes:
        raise ValidationError("Invalid PDF payload: empty file.")
    if len(pdf_bytes) > max_file_bytes:
        raise ValidationError(
            f"PDF payload exceeds maximum allowed size ({len(pdf_bytes)} > {max_file_bytes} bytes)."
        )
    if pdf_bytes[:1024].find(b"%PDF-") == -1:
        raise ValidationError("Invalid PDF payload: file does not start with %PDF- header.")

    sha256_hex = hashlib.sha256(pdf_bytes).hexdigest()
    started = time.monotonic()

    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise ValidationError(f"Failed to open PDF document: {exc}") from exc

    try:
        if doc.is_encrypted and not doc.authenticate(""):
            raise ValidationError("Encrypted or password-protected PDF documents are not supported.")
        if doc.page_count < 1:
            raise ValidationError("PDF document contains zero pages.")
        if doc.page_count > max_pages:
            raise ValidationError(
                f"PDF exceeds maximum allowed page count ({doc.page_count} > {max_pages})."
            )

        meta_dict = dict(doc.metadata or {})
        pages: list[PdfPageText] = []
        total_chars = 0
        for idx in range(doc.page_count):
            if (time.monotonic() - started) > timeout_sec:
                raise ValidationError(
                    f"PDF text extraction exceeded timeout ({timeout_sec:.1f}s)."
                )
            page = doc.load_page(idx)
            raw_text = (page.get_text("text") or "").strip()
            total_chars += len(raw_text)
            if total_chars > max_chars:
                raise ValidationError(
                    f"PDF extracted text exceeded safety ceiling ({max_chars} characters)."
                )
            pages.append(PdfPageText(page=idx + 1, text=raw_text))

        is_scanned = _compute_is_scanned(pages, min_chars_per_page=min_chars_per_page)
        return doc.page_count, pages, meta_dict, sha256_hex, is_scanned
    finally:
        doc.close()


def extract_pdf_pages(
    pdf_bytes: bytes,
    *,
    settings: CrivoSettings | None = None,
) -> tuple[int, list[PdfPageText], str]:
    """
    Validate and extract 1-based per-page plain text and PDF metadata title using PyMuPDF (`fitz`).
    Returns `(page_count, pages, metadata_title)`.
    """
    page_count, pages, meta_dict, _, _ = extract_pdf_document(pdf_bytes, settings=settings)
    meta_title = str(meta_dict.get("title") or "").strip()
    return page_count, pages, meta_title


def _normalize_search_text(text: str) -> str:
    # Join hyphenated line wraps common in 2-column academic PDFs before collapsing spaces
    dehyphenated = re.sub(r"-\s*\n\s*", "", text)
    return _WHITESPACE_RE.sub(" ", dehyphenated).strip().casefold()


def locate_evidence_in_pages(
    pages: list[PdfPageText],
    quote: str,
) -> EvidenceLocationMatch:
    """
    Locate the 1-based PDF page containing `quote` (exact normalized match first, then fuzzy partial match).
    Powers *Click-to-Evidence* automatic page resolution.
    """
    cleaned_quote = _normalize_search_text(quote)
    if len(cleaned_quote) < 6 or not pages:
        return EvidenceLocationMatch(found=False)

    # Pass 1: exact normalized substring match
    for p in pages:
        norm_page = _normalize_search_text(p.text)
        if cleaned_quote in norm_page:
            return EvidenceLocationMatch(
                found=True,
                page=p.page,
                matched_snippet=quote.strip()[:300],
            )

    # Pass 2: fuzzy partial match across pages for quotes with minor OCR/ligature differences
    best_score = 0.0
    best_page: int | None = None
    for p in pages:
        norm_page = _normalize_search_text(p.text)
        if not norm_page:
            continue
        score = fuzz.partial_ratio(cleaned_quote, norm_page)
        if score > best_score:
            best_score = score
            best_page = p.page

    if best_score >= 88.0 and best_page is not None:
        return EvidenceLocationMatch(
            found=True,
            page=best_page,
            matched_snippet=quote.strip()[:300],
        )
    return EvidenceLocationMatch(found=False)


def locate_quote_for_article(
    db: Database,
    article_id: str,
    quote: str,
) -> EvidenceLocationMatch:
    """Look up an article's primary/active extracted PDF pages (including OCR layer if present) and locate `quote`."""
    if not quote or len(quote.strip()) < 6:
        return EvidenceLocationMatch(found=False)
    with db.connect() as conn:
        att_row = conn.execute(
            """
            SELECT extracted_pages_json, ocr_pages_json, ocr_applied
            FROM article_attachments
            WHERE article_id = ? AND status = 'active'
            ORDER BY is_primary DESC, created_at DESC, rowid DESC
            LIMIT 1
            """,
            (article_id,),
        ).fetchone()
        if att_row is not None:
            raw_ocr = json_loads(att_row["ocr_pages_json"], default=[])
            raw_native = json_loads(att_row["extracted_pages_json"], default=[])
            if att_row["ocr_applied"] and raw_ocr:
                pages = [PdfPageText.model_validate(item) for item in raw_ocr]
                hit = locate_evidence_in_pages(pages, quote)
                if hit.found:
                    return hit
            if raw_native:
                pages = [PdfPageText.model_validate(item) for item in raw_native]
                return locate_evidence_in_pages(pages, quote)

        row = conn.execute(
            "SELECT extracted_pages_json FROM article_pdfs WHERE article_id = ?",
            (article_id,),
        ).fetchone()
    if row is None:
        return EvidenceLocationMatch(found=False)
    raw_pages = json_loads(row["extracted_pages_json"], default=[])
    pages = [PdfPageText.model_validate(item) for item in raw_pages]
    return locate_evidence_in_pages(pages, quote)


def _row_to_attachment_info(row: sqlite3.Row) -> ArticleAttachmentInfo:
    return ArticleAttachmentInfo(
        id=str(row["id"]),
        review_id=str(row["review_id"]),
        article_id=str(row["article_id"]),
        attachment_type=AttachmentType(str(row["attachment_type"])),
        original_filename=str(row["original_filename"]),
        sha256=str(row["sha256"]),
        size_bytes=int(row["size_bytes"] or 0),
        source=PdfSource(str(row["source"])),
        version=int(row["version"] or 1),
        is_primary=bool(row["is_primary"]),
        pipeline_status=PdfPipelineStatus(str(row["pipeline_status"])),
        pipeline_error=str(row["pipeline_error"] or ""),
        page_count=int(row["page_count"] or 0),
        ocr_applied=bool(row["ocr_applied"]),
        ocr_provider=str(row["ocr_provider"] or ""),
        ocr_error=str(row["ocr_error"] or ""),
        library_file_id=row["library_file_id"],
        uploaded_by=row["uploaded_by"],
        replaced_by_id=row["replaced_by_id"],
        status=str(row["status"] or "active"),  # type: ignore[arg-type]
        removed_at=row["removed_at"],
        removed_by=row["removed_by"],
        created_at=str(row["created_at"]),
    )


def _legacy_article_pdf_source(source: str) -> str:
    if source in ("upload", "unpaywall", "openalex", "europepmc", "arxiv"):
        return source
    return "upload"


def _sync_primary_article_pdf(conn: sqlite3.Connection, article_id: str) -> sqlite3.Row | None:
    """
    Ensure one active attachment is marked `is_primary = 1` (if any exist) and
    synchronize the backward-compatible `article_pdfs` + `articles.pdf_status` rows.
    """
    active_rows = conn.execute(
        """
        SELECT * FROM article_attachments
        WHERE article_id = ? AND status = 'active'
        ORDER BY is_primary DESC, created_at DESC, rowid DESC
        """,
        (article_id,),
    ).fetchall()

    if not active_rows:
        conn.execute("DELETE FROM article_pdfs WHERE article_id = ?", (article_id,))
        conn.execute("UPDATE articles SET pdf_status = 'none' WHERE id = ?", (article_id,))
        return None

    primary = active_rows[0]
    if not int(primary["is_primary"]):
        conn.execute(
            "UPDATE article_attachments SET is_primary = 1 WHERE id = ?",
            (primary["id"],),
        )
    conn.execute(
        "UPDATE article_attachments SET is_primary = 0 WHERE article_id = ? AND status = 'active' AND id != ?",
        (article_id, primary["id"]),
    )

    native_raw = str(primary["extracted_pages_json"] or "[]")
    ocr_raw = str(primary["ocr_pages_json"] or "[]")
    effective_pages_json = ocr_raw if (int(primary["ocr_applied"]) and ocr_raw != "[]") else native_raw
    legacy_source = _legacy_article_pdf_source(str(primary["source"]))

    conn.execute(
        """
        INSERT INTO article_pdfs (
            id, article_id, file_path, original_filename,
            source, page_count, extracted_pages_json, library_file_id, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(article_id) DO UPDATE SET
            id = excluded.id,
            file_path = excluded.file_path,
            original_filename = excluded.original_filename,
            source = excluded.source,
            page_count = excluded.page_count,
            extracted_pages_json = excluded.extracted_pages_json,
            library_file_id = excluded.library_file_id,
            created_at = excluded.created_at
        """,
        (
            str(primary["id"]),
            article_id,
            str(primary["file_path"]),
            str(primary["original_filename"]),
            legacy_source,
            int(primary["page_count"] or 0),
            effective_pages_json,
            primary["library_file_id"],
            str(primary["created_at"]),
        ),
    )
    conn.execute(
        "UPDATE articles SET pdf_status = 'uploaded' WHERE id = ?",
        (article_id,),
    )
    return primary


def add_article_attachment(
    db: Database,
    settings: CrivoSettings,
    *,
    review_id: str,
    article_id: str,
    filename: str,
    pdf_bytes: bytes,
    attachment_type: AttachmentType = AttachmentType.PUBLISHED,
    source: PdfSource = PdfSource.UPLOAD,
    is_primary: bool | None = None,
    library_file_id: str | None = None,
    actor_user_id: str | None = None,
) -> ArticleAttachmentInfo:
    """Validate, hash, extract text/scan-state, store, and register a new article PDF attachment."""
    page_count, pages, _, sha256_hex, is_scanned = extract_pdf_document(
        pdf_bytes, settings=settings
    )
    safe_original = Path(filename or f"{article_id}.pdf").name
    attachment_id = new_id()
    review_pdf_dir = (settings.pdfs_dir / review_id).resolve()
    review_pdf_dir.mkdir(parents=True, exist_ok=True)
    primary_legacy_path = review_pdf_dir / f"{article_id}.pdf"
    pipeline_status = (
        PdfPipelineStatus.OCR_PENDING if is_scanned else PdfPipelineStatus.READY
    )
    now = utc_now_iso()
    serialized_pages = json_dumps([p.model_dump() for p in pages])

    with db.connect() as conn:
        art_row = conn.execute(
            """
            SELECT id, COALESCE(record_status, 'active') AS record_status
            FROM articles
            WHERE id = ? AND review_id = ?
            """,
            (article_id, review_id),
        ).fetchone()
        if art_row is None:
            raise NotFoundError(
                f"Article '{article_id}' not found in review '{review_id}'."
            )
        if str(art_row["record_status"]) == "deleted":
            raise ValidationError("Cannot attach PDF to a trashed article.")

        existing_active = conn.execute(
            "SELECT COUNT(*) FROM article_attachments WHERE article_id = ? AND status = 'active'",
            (article_id,),
        ).fetchone()[0]
        max_ver_row = conn.execute(
            "SELECT COALESCE(MAX(version), 0) FROM article_attachments WHERE article_id = ? AND attachment_type = ?",
            (article_id, attachment_type.value),
        ).fetchone()
        next_version = int(max_ver_row[0] or 0) + 1

        effective_primary = (
            bool(is_primary)
            if is_primary is not None
            else (int(existing_active or 0) == 0)
        )
        if effective_primary:
            conn.execute(
                "UPDATE article_attachments SET is_primary = 0 WHERE article_id = ? AND status = 'active'",
                (article_id,),
            )

        use_legacy_name = (
            attachment_type == AttachmentType.PUBLISHED
            and effective_primary
            and int(existing_active or 0) == 0
            and not primary_legacy_path.exists()
        )
        dest_path = (
            primary_legacy_path
            if use_legacy_name
            else (review_pdf_dir / f"{article_id}_{attachment_id}.pdf")
        )
        dest_path.write_bytes(pdf_bytes)

        conn.execute(
            """
            INSERT INTO article_attachments (
                id, review_id, article_id, attachment_type, file_path,
                original_filename, sha256, size_bytes, source, version,
                is_primary, pipeline_status, pipeline_error, page_count,
                extracted_pages_json, ocr_pages_json, ocr_applied, ocr_provider,
                ocr_error, library_file_id, uploaded_by, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, '[]', 0, '', '', ?, ?, 'active', ?)
            """,
            (
                attachment_id,
                review_id,
                article_id,
                attachment_type.value,
                str(dest_path),
                safe_original,
                sha256_hex,
                len(pdf_bytes),
                source.value,
                next_version,
                1 if effective_primary else 0,
                pipeline_status.value,
                page_count,
                serialized_pages,
                library_file_id,
                actor_user_id,
                now,
            ),
        )
        _sync_primary_article_pdf(conn, article_id)
        db.record_audit(
            conn,
            action="pdf.attachment_added",
            target_type="article",
            target_id=article_id,
            user_id=actor_user_id,
            review_id=review_id,
            details={
                "attachment_id": attachment_id,
                "attachment_type": attachment_type.value,
                "filename": safe_original,
                "sha256": sha256_hex,
                "size_bytes": len(pdf_bytes),
                "source": source.value,
                "version": next_version,
                "is_primary": effective_primary,
                "pipeline_status": pipeline_status.value,
                "page_count": page_count,
            },
        )
        saved_row = conn.execute(
            "SELECT * FROM article_attachments WHERE id = ?",
            (attachment_id,),
        ).fetchone()
    assert saved_row is not None
    return _row_to_attachment_info(saved_row)


def attach_pdf_to_article(
    db: Database,
    settings: CrivoSettings,
    *,
    review_id: str,
    article_id: str,
    filename: str,
    pdf_bytes: bytes,
    source: PdfSource = PdfSource.UPLOAD,
    attachment_type: AttachmentType = AttachmentType.PUBLISHED,
    is_primary: bool = True,
    actor_user_id: str | None = None,
) -> ArticlePdfInfo:
    """Persist PDF file on disk, extract paginated text via PyMuPDF, and link as primary/attachment to `article_id`."""
    att = add_article_attachment(
        db,
        settings,
        review_id=review_id,
        article_id=article_id,
        filename=filename,
        pdf_bytes=pdf_bytes,
        attachment_type=attachment_type,
        source=source,
        is_primary=is_primary,
        actor_user_id=actor_user_id,
    )
    return ArticlePdfInfo(
        id=att.id,
        article_id=article_id,
        original_filename=att.original_filename,
        source=att.source,
        page_count=att.page_count,
        created_at=att.created_at,
        sha256=att.sha256,
        attachment_type=att.attachment_type.value,
        version=att.version,
        is_primary=att.is_primary,
        pipeline_status=att.pipeline_status.value,
        ocr_applied=att.ocr_applied,
    )


def list_article_attachments(
    db: Database,
    review_id: str,
    article_id: str,
    *,
    include_inactive: bool = False,
) -> list[ArticleAttachmentInfo]:
    """List attachments for `article_id` (active only by default, or full history with `include_inactive=True`)."""
    with db.connect() as conn:
        art = conn.execute(
            "SELECT id FROM articles WHERE id = ? AND review_id = ?",
            (article_id, review_id),
        ).fetchone()
        if art is None:
            raise NotFoundError(f"Article '{article_id}' not found in review '{review_id}'.")

        where_status = "" if include_inactive else "AND status = 'active'"
        rows = conn.execute(
            f"""
            SELECT * FROM article_attachments
            WHERE article_id = ? AND review_id = ? {where_status}
            ORDER BY CASE status WHEN 'active' THEN 0 WHEN 'replaced' THEN 1 ELSE 2 END,
                     is_primary DESC, version DESC, created_at DESC
            """,
            (article_id, review_id),
        ).fetchall()
    return [_row_to_attachment_info(r) for r in rows]


def set_primary_attachment(
    db: Database,
    *,
    review_id: str,
    article_id: str,
    attachment_id: str,
    actor_user_id: str | None = None,
) -> ArticleAttachmentInfo:
    """Promote an active attachment to be the article's primary full-text document."""
    with db.connect() as conn:
        row = conn.execute(
            """
            SELECT * FROM article_attachments
            WHERE id = ? AND article_id = ? AND review_id = ?
            """,
            (attachment_id, article_id, review_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Attachment '{attachment_id}' not found on article '{article_id}'.")
        if str(row["status"]) != "active":
            raise ValidationError("Only an active attachment can be set as primary.")

        conn.execute(
            "UPDATE article_attachments SET is_primary = 0 WHERE article_id = ? AND status = 'active'",
            (article_id,),
        )
        conn.execute(
            "UPDATE article_attachments SET is_primary = 1 WHERE id = ?",
            (attachment_id,),
        )
        _sync_primary_article_pdf(conn, article_id)
        db.record_audit(
            conn,
            action="pdf.primary_changed",
            target_type="article",
            target_id=article_id,
            user_id=actor_user_id,
            review_id=review_id,
            details={"attachment_id": attachment_id, "sha256": str(row["sha256"])},
        )
        updated = conn.execute(
            "SELECT * FROM article_attachments WHERE id = ?",
            (attachment_id,),
        ).fetchone()
    assert updated is not None
    return _row_to_attachment_info(updated)


def replace_article_attachment(
    db: Database,
    settings: CrivoSettings,
    *,
    review_id: str,
    article_id: str,
    attachment_id: str,
    filename: str,
    pdf_bytes: bytes,
    source: PdfSource = PdfSource.UPLOAD,
    actor_user_id: str | None = None,
) -> ArticleAttachmentInfo:
    """
    Replace an existing attachment with a new version while preserving full history (`replaced_by_id`)
    and never deleting screening decisions or extractions.
    """
    page_count, pages, _, sha256_hex, is_scanned = extract_pdf_document(
        pdf_bytes, settings=settings
    )
    safe_original = Path(filename or f"{article_id}.pdf").name
    new_att_id = new_id()
    review_pdf_dir = (settings.pdfs_dir / review_id).resolve()
    review_pdf_dir.mkdir(parents=True, exist_ok=True)
    dest_path = review_pdf_dir / f"{article_id}_{new_att_id}.pdf"
    pipeline_status = (
        PdfPipelineStatus.OCR_PENDING if is_scanned else PdfPipelineStatus.READY
    )
    now = utc_now_iso()
    serialized_pages = json_dumps([p.model_dump() for p in pages])

    with db.connect() as conn:
        old_row = conn.execute(
            """
            SELECT * FROM article_attachments
            WHERE id = ? AND article_id = ? AND review_id = ?
            """,
            (attachment_id, article_id, review_id),
        ).fetchone()
        if old_row is None:
            raise NotFoundError(f"Attachment '{attachment_id}' not found on article '{article_id}'.")
        if str(old_row["status"]) != "active":
            raise ValidationError("Cannot replace an attachment that is already replaced or removed.")

        was_primary = bool(old_row["is_primary"])
        new_version = int(old_row["version"] or 1) + 1
        dest_path.write_bytes(pdf_bytes)

        conn.execute(
            """
            INSERT INTO article_attachments (
                id, review_id, article_id, attachment_type, file_path,
                original_filename, sha256, size_bytes, source, version,
                is_primary, pipeline_status, pipeline_error, page_count,
                extracted_pages_json, ocr_pages_json, ocr_applied, ocr_provider,
                ocr_error, library_file_id, uploaded_by, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, '[]', 0, '', '', NULL, ?, 'active', ?)
            """,
            (
                new_att_id,
                review_id,
                article_id,
                str(old_row["attachment_type"]),
                str(dest_path),
                safe_original,
                sha256_hex,
                len(pdf_bytes),
                source.value,
                new_version,
                1 if was_primary else 0,
                pipeline_status.value,
                page_count,
                serialized_pages,
                actor_user_id,
                now,
            ),
        )
        conn.execute(
            """
            UPDATE article_attachments
            SET status = 'replaced', is_primary = 0, replaced_by_id = ?
            WHERE id = ?
            """,
            (new_att_id, attachment_id),
        )
        _sync_primary_article_pdf(conn, article_id)
        db.record_audit(
            conn,
            action="pdf.attachment_replaced",
            target_type="article",
            target_id=article_id,
            user_id=actor_user_id,
            review_id=review_id,
            details={
                "old_attachment_id": attachment_id,
                "new_attachment_id": new_att_id,
                "old_sha256": str(old_row["sha256"]),
                "new_sha256": sha256_hex,
                "new_version": new_version,
                "source": source.value,
            },
        )
        saved = conn.execute(
            "SELECT * FROM article_attachments WHERE id = ?",
            (new_att_id,),
        ).fetchone()
    assert saved is not None
    return _row_to_attachment_info(saved)


def remove_article_attachment(
    db: Database,
    *,
    review_id: str,
    article_id: str,
    attachment_id: str,
    reason: str = "",
    actor_user_id: str | None = None,
) -> ArticleAttachmentInfo:
    """
    Soft-remove an attachment with audit history while promoting any remaining active attachment
    to primary. NEVER deletes or alters screening decisions, annotations, or extractions.
    """
    now = utc_now_iso()
    with db.connect() as conn:
        row = conn.execute(
            """
            SELECT * FROM article_attachments
            WHERE id = ? AND article_id = ? AND review_id = ?
            """,
            (attachment_id, article_id, review_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Attachment '{attachment_id}' not found on article '{article_id}'.")
        if str(row["status"]) != "active":
            return _row_to_attachment_info(row)

        conn.execute(
            """
            UPDATE article_attachments
            SET status = 'removed', is_primary = 0, removed_at = ?, removed_by = ?
            WHERE id = ?
            """,
            (now, actor_user_id, attachment_id),
        )
        lib_file_id = row["library_file_id"]
        if lib_file_id:
            still_linked = int(
                conn.execute(
                    """
                    SELECT COUNT(*) FROM article_attachments
                    WHERE article_id = ? AND library_file_id = ? AND status = 'active'
                    """,
                    (article_id, lib_file_id),
                ).fetchone()[0]
            )
            if still_linked == 0:
                conn.execute(
                    "DELETE FROM library_review_links WHERE article_id = ? AND library_file_id = ?",
                    (article_id, lib_file_id),
                )

        _sync_primary_article_pdf(conn, article_id)
        db.record_audit(
            conn,
            action="pdf.attachment_removed",
            target_type="article",
            target_id=article_id,
            user_id=actor_user_id,
            review_id=review_id,
            details={
                "attachment_id": attachment_id,
                "filename": str(row["original_filename"]),
                "sha256": str(row["sha256"]),
                "reason": reason.strip(),
            },
        )
        updated = conn.execute(
            "SELECT * FROM article_attachments WHERE id = ?",
            (attachment_id,),
        ).fetchone()
    assert updated is not None
    return _row_to_attachment_info(updated)


# -----------------------------------------------------------------------------
# OCR Pipeline (Non-destructive derived text layer)
# -----------------------------------------------------------------------------


def _default_ocr_pages(pdf_bytes: bytes, page_count: int) -> tuple[str, list[PdfPageText]]:
    try:
        import pytesseract  # type: ignore[import-untyped]
        from PIL import Image  # type: ignore[import-untyped]
        import io
    except ImportError as exc:
        raise RuntimeError(
            "Optional OCR dependencies ('pytesseract' and 'Pillow') are not installed."
        ) from exc

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        ocr_pages: list[PdfPageText] = []
        for idx in range(doc.page_count):
            pix = doc.load_page(idx).get_pixmap(dpi=200)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            txt = (pytesseract.image_to_string(img) or "").strip()
            ocr_pages.append(PdfPageText(page=idx + 1, text=txt))
        return "pytesseract", ocr_pages
    finally:
        doc.close()


def run_ocr_on_attachment(
    db: Database,
    *,
    review_id: str,
    article_id: str,
    attachment_id: str,
    actor_user_id: str | None = None,
    ocr_fn: Callable[[bytes, int], list[PdfPageText]] | None = None,
    provider_name: str | None = None,
) -> OcrRunResult:
    """
    Run optional OCR on an existing attachment without modifying the original PDF bytes or SHA-256.
    On OCR failure, records `ocr_error` while keeping the original attachment active and readable.
    """
    with db.connect() as conn:
        row = conn.execute(
            """
            SELECT * FROM article_attachments
            WHERE id = ? AND article_id = ? AND review_id = ?
            """,
            (attachment_id, article_id, review_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Attachment '{attachment_id}' not found on article '{article_id}'.")
        if str(row["status"]) != "active":
            raise ValidationError("OCR can only be executed on an active attachment.")
        fpath = Path(str(row["file_path"]))
        if not fpath.is_file():
            raise NotFoundError(f"Original PDF file missing on disk for attachment '{attachment_id}'.")
        original_sha = str(row["sha256"])
        page_count = int(row["page_count"] or 0)

    pdf_bytes = fpath.read_bytes()
    actual_sha_before = hashlib.sha256(pdf_bytes).hexdigest()

    try:
        if ocr_fn is not None:
            resolved_provider = provider_name or "custom_ocr"
            ocr_pages = ocr_fn(pdf_bytes, page_count)
        else:
            resolved_provider, ocr_pages = _default_ocr_pages(pdf_bytes, page_count)

        normalized_pages = [
            p if isinstance(p, PdfPageText) else PdfPageText.model_validate(p)
            for p in ocr_pages
        ]
        chars_extracted = sum(len("".join(p.text.split())) for p in normalized_pages)
        if chars_extracted == 0:
            raise RuntimeError("OCR produced zero text characters.")

        actual_sha_after = hashlib.sha256(fpath.read_bytes()).hexdigest()
        sha_preserved = actual_sha_before == original_sha == actual_sha_after

        with db.connect() as conn:
            conn.execute(
                """
                UPDATE article_attachments
                SET ocr_pages_json = ?,
                    ocr_applied = 1,
                    ocr_provider = ?,
                    ocr_error = '',
                    pipeline_status = 'ready',
                    pipeline_error = ''
                WHERE id = ?
                """,
                (
                    json_dumps([p.model_dump() for p in normalized_pages]),
                    resolved_provider,
                    attachment_id,
                ),
            )
            _sync_primary_article_pdf(conn, article_id)
            db.record_audit(
                conn,
                action="pdf.ocr_completed",
                target_type="article",
                target_id=article_id,
                user_id=actor_user_id,
                review_id=review_id,
                details={
                    "attachment_id": attachment_id,
                    "ocr_provider": resolved_provider,
                    "chars_extracted": chars_extracted,
                    "sha256": original_sha,
                },
            )
            updated = conn.execute(
                "SELECT * FROM article_attachments WHERE id = ?",
                (attachment_id,),
            ).fetchone()
        assert updated is not None
        return OcrRunResult(
            attachment=_row_to_attachment_info(updated),
            success=True,
            ocr_provider=resolved_provider,
            chars_extracted=chars_extracted,
            error="",
            sha256_preserved=sha_preserved,
            original_readable=fpath.is_file(),
        )
    except Exception as exc:
        err_msg = str(exc) or exc.__class__.__name__
        actual_sha_after = hashlib.sha256(fpath.read_bytes()).hexdigest() if fpath.is_file() else ""
        sha_preserved = actual_sha_after == original_sha
        with db.connect() as conn:
            conn.execute(
                """
                UPDATE article_attachments
                SET ocr_error = ?,
                    pipeline_error = ?
                WHERE id = ?
                """,
                (err_msg[:1000], err_msg[:1000], attachment_id),
            )
            db.record_audit(
                conn,
                action="pdf.ocr_failed",
                target_type="article",
                target_id=article_id,
                user_id=actor_user_id,
                review_id=review_id,
                details={
                    "attachment_id": attachment_id,
                    "error": err_msg[:500],
                    "sha256": original_sha,
                },
            )
            updated = conn.execute(
                "SELECT * FROM article_attachments WHERE id = ?",
                (attachment_id,),
            ).fetchone()
        assert updated is not None
        return OcrRunResult(
            attachment=_row_to_attachment_info(updated),
            success=False,
            ocr_provider=provider_name or "",
            chars_extracted=0,
            error=err_msg,
            sha256_preserved=sha_preserved,
            original_readable=fpath.is_file(),
        )


# -----------------------------------------------------------------------------
# Staging & PDF-as-New-Reference Workflow
# -----------------------------------------------------------------------------


def _staging_paths(settings: CrivoSettings, staging_id: str) -> tuple[Path, Path]:
    staging_dir = (settings.pdfs_dir / "_staging").resolve()
    staging_dir.mkdir(parents=True, exist_ok=True)
    return staging_dir / f"{staging_id}.pdf", staging_dir / f"{staging_id}.json"


def _save_staged_pdf(
    settings: CrivoSettings,
    *,
    review_id: str,
    user_id: str,
    filename: str,
    pdf_bytes: bytes,
    sha256_hex: str,
) -> str:
    staging_id = new_id()
    pdf_path, meta_path = _staging_paths(settings, staging_id)
    pdf_path.write_bytes(pdf_bytes)
    meta_path.write_text(
        json_dumps(
            {
                "staging_id": staging_id,
                "review_id": review_id,
                "user_id": user_id,
                "filename": Path(filename or "document.pdf").name,
                "sha256": sha256_hex,
                "created_at": utc_now_iso(),
            }
        ),
        encoding="utf-8",
    )
    return staging_id


def _load_staged_pdf(
    settings: CrivoSettings,
    *,
    staging_id: str,
    review_id: str,
    user_id: str,
    consume: bool = False,
) -> tuple[str, bytes]:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", staging_id):
        raise ValidationError("Invalid staging_id.")
    pdf_path, meta_path = _staging_paths(settings, staging_id)
    if not pdf_path.is_file() or not meta_path.is_file():
        raise NotFoundError(f"Staged PDF '{staging_id}' not found or already consumed.")
    meta = json_loads(meta_path.read_text(encoding="utf-8"), default={})
    if str(meta.get("review_id")) != review_id:
        raise ValidationError("Staged PDF does not belong to this review.")
    if str(meta.get("user_id")) != user_id:
        raise ValidationError("Staged PDF belongs to a different user.")
    pdf_bytes = pdf_path.read_bytes()
    orig_filename = str(meta.get("filename") or "document.pdf")
    if consume:
        pdf_path.unlink(missing_ok=True)
        meta_path.unlink(missing_ok=True)
    return orig_filename, pdf_bytes


def _lookup_bibliographic_metadata_by_doi(
    doi: str,
    *,
    http_client: httpx.Client | None = None,
    detected_pmid: str | None = None,
    detected_arxiv_id: str | None = None,
) -> tuple[ArticleInput | None, str]:
    """Query CrossRef and OpenAlex (authorized public scholarly APIs) for a unique DOI."""
    encoded = url_quote(doi, safe="/")
    owns_client = http_client is None
    client = http_client or httpx.Client(
        timeout=15.0,
        headers={"User-Agent": "CrivoSLR/0.1 (Open-Source SLR; mailto:crivo@open-slr.org)"},
    )
    try:
        # 1. CrossRef
        try:
            resp = client.get(f"https://api.crossref.org/works/{encoded}", follow_redirects=True)
            if resp.status_code == 200:
                payload = resp.json()
                message = payload.get("message")
                if isinstance(message, dict) and message.get("title"):
                    return (
                        parse_crossref_message_to_article(
                            message,
                            fallback_doi=doi,
                            fallback_pmid=detected_pmid,
                            fallback_arxiv_id=detected_arxiv_id,
                        ),
                        "crossref",
                    )
        except (httpx.HTTPError, ValueError):
            pass

        # 2. OpenAlex fallback
        try:
            resp = client.get(
                f"https://api.openalex.org/works/https://doi.org/{encoded}",
                follow_redirects=True,
            )
            if resp.status_code == 200:
                work = resp.json()
                if isinstance(work, dict) and (work.get("title") or work.get("display_name")):
                    return (
                        parse_openalex_work_to_article(
                            work,
                            fallback_doi=doi,
                            fallback_pmid=detected_pmid,
                            fallback_arxiv_id=detected_arxiv_id,
                        ),
                        "openalex",
                    )
        except (httpx.HTTPError, ValueError):
            pass
    finally:
        if owns_client:
            client.close()

    return None, "pdf_heuristic"


def inspect_pdf_as_reference(
    db: Database,
    settings: CrivoSettings,
    *,
    review_id: str,
    user_id: str,
    filename: str,
    pdf_bytes: bytes,
    http_client: httpx.Client | None = None,
) -> PdfReferenceSuggestion:
    """
    Analyze an uploaded PDF to prepare a bibliographic reference suggestion.
    NEVER auto-inserts into `articles`; always requires explicit confirmation via `confirm_pdf_as_reference`.
    """
    page_count, pages, meta_dict, sha256_hex, is_scanned = extract_pdf_document(
        pdf_bytes, settings=settings
    )
    pipeline_status = (
        PdfPipelineStatus.OCR_PENDING if is_scanned else PdfPipelineStatus.READY
    )
    heuristics = extract_pdf_identifiers_and_heuristics(filename, pages, meta_dict)
    candidate_dois: list[str] = list(heuristics["candidate_dois"])
    detected_doi: str | None = heuristics["detected_doi"]
    detected_pmid: str | None = heuristics["detected_pmid"]
    detected_arxiv_id: str | None = heuristics["detected_arxiv_id"]

    warnings: list[str] = []
    if is_scanned:
        warnings.append("PDF appears scanned or has minimal selectable text; OCR is recommended after import.")

    heuristic_article = ArticleInput(
        title=str(heuristics["title"] or Path(filename).stem or "Uploaded PDF"),
        abstract=str(heuristics["abstract"] or ""),
        authors=list(heuristics["authors"] or []),
        year=heuristics["year"],
        doi=detected_doi,
        pmid=detected_pmid,
        arxiv_id=detected_arxiv_id,
        keywords=list(heuristics["keywords"] or []),
    )

    metadata_source = "pdf_heuristic"
    suggested_article = heuristic_article
    status: Literal[
        "ready_for_confirmation",
        "missing_doi",
        "ambiguous_doi",
        "metadata_not_found",
    ]

    if len(candidate_dois) == 0:
        status = "missing_doi"
        warnings.append("No DOI detected in PDF; verify bibliographic fields manually before confirming.")
    elif len(candidate_dois) > 1:
        status = "ambiguous_doi"
        warnings.append(
            f"Multiple distinct DOIs detected ({', '.join(candidate_dois[:4])}); select or enter the exact DOI before confirming."
        )
    else:
        assert detected_doi is not None
        fetched, metadata_source = _lookup_bibliographic_metadata_by_doi(
            detected_doi,
            http_client=http_client,
            detected_pmid=detected_pmid,
            detected_arxiv_id=detected_arxiv_id,
        )
        if fetched is not None:
            suggested_article = fetched
            status = "ready_for_confirmation"
        else:
            status = "metadata_not_found"
            warnings.append(
                f"DOI {detected_doi} was detected, but online lookup returned no metadata; review heuristic fields before confirming."
            )

    # Check if an active article in this review already has the suggested DOI
    dup_id: str | None = None
    dup_title: str | None = None
    check_doi = suggested_article.doi or detected_doi
    if check_doi:
        with db.connect() as conn:
            dup_row = conn.execute(
                """
                SELECT id, title FROM articles
                WHERE review_id = ?
                  AND doi = ?
                  AND dedup_status != 'resolved_duplicate'
                  AND COALESCE(record_status, 'active') = 'active'
                LIMIT 1
                """,
                (review_id, check_doi),
            ).fetchone()
            if dup_row is not None:
                dup_id = str(dup_row["id"])
                dup_title = str(dup_row["title"])
                warnings.append(f"Possible duplicate already in review: '{dup_title}'.")

    staging_id = _save_staged_pdf(
        settings,
        review_id=review_id,
        user_id=user_id,
        filename=filename,
        pdf_bytes=pdf_bytes,
        sha256_hex=sha256_hex,
    )

    return PdfReferenceSuggestion(
        staging_id=staging_id,
        filename=Path(filename or "document.pdf").name,
        sha256=sha256_hex,
        size_bytes=len(pdf_bytes),
        page_count=page_count,
        pipeline_status=pipeline_status,
        status=status,
        requires_confirmation=True,
        detected_doi=detected_doi,
        candidate_dois=candidate_dois,
        detected_pmid=detected_pmid,
        detected_arxiv_id=detected_arxiv_id,
        metadata_source=metadata_source,
        suggested_article=suggested_article,
        duplicate_article_id=dup_id,
        duplicate_article_title=dup_title,
        warnings=warnings,
    )


def confirm_pdf_as_reference(
    db: Database,
    settings: CrivoSettings,
    *,
    review_id: str,
    user_id: str,
    staging_id: str,
    article: ArticleInput,
    confirm: bool = True,
    attachment_type: AttachmentType = AttachmentType.PUBLISHED,
    source_name: str = "PDF Import",
) -> ConfirmPdfReferenceResult:
    """Confirm a staged PDF reference suggestion: create batch + article + provenance + primary attachment."""
    if not confirm:
        raise ValidationError("Explicit human confirmation (confirm=True) is required before importing a PDF reference.")

    orig_filename, pdf_bytes = _load_staged_pdf(
        settings,
        staging_id=staging_id,
        review_id=review_id,
        user_id=user_id,
        consume=True,
    )

    batch_id = new_id()
    article_id = new_id()
    now = utc_now_iso()
    norm_title = normalize_title(article.title)
    norm_doi_val = normalize_doi(article.doi)
    norm_pmid_val = normalize_pmid(article.pmid)
    norm_arxiv_val = normalize_arxiv_id(article.arxiv_id)

    with db.connect() as conn:
        conn.execute(
            """
            INSERT INTO search_batches (
                id, review_id, source_name, source_type, search_query,
                filename, file_format, records_imported, status, created_by, created_at
            ) VALUES (?, ?, ?, 'other', '', ?, 'pdf', 1, 'active', ?, ?)
            """,
            (batch_id, review_id, source_name, orig_filename, user_id, now),
        )
        conn.execute(
            """
            INSERT INTO articles (
                id, review_id, batch_id, title, normalized_title, abstract,
                authors, year, journal, volume, issue, pages,
                doi, pmid, arxiv_id, url, language, publication_type,
                keywords, raw_payload, dedup_status, stage, consensus_tiab,
                consensus_fulltext, labels, pdf_status, record_status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'unique', 'screening', 'undecided', 'undecided', '[]', 'none', 'active', ?)
            """,
            (
                article_id,
                review_id,
                batch_id,
                article.title,
                norm_title,
                article.abstract,
                json_dumps(article.authors),
                article.year,
                article.journal,
                article.volume,
                article.issue,
                article.pages,
                norm_doi_val,
                norm_pmid_val,
                norm_arxiv_val,
                article.url,
                article.language,
                article.publication_type,
                json_dumps(article.keywords),
                json_dumps(article.raw_payload or {}),
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO article_source_records (
                id, review_id, article_id, batch_id, original_article_id,
                source_status, raw_payload, created_at
            ) VALUES (?, ?, ?, ?, ?, 'active', ?, ?)
            """,
            (new_id(), review_id, article_id, batch_id, article_id, json_dumps(article.raw_payload or {}), now),
        )
        db.record_audit(
            conn,
            action="pdf.reference_imported",
            target_type="article",
            target_id=article_id,
            user_id=user_id,
            review_id=review_id,
            details={"batch_id": batch_id, "filename": orig_filename, "doi": norm_doi_val},
        )

    attachment = add_article_attachment(
        db,
        settings,
        review_id=review_id,
        article_id=article_id,
        filename=orig_filename,
        pdf_bytes=pdf_bytes,
        attachment_type=attachment_type,
        source=PdfSource.PDF_IMPORT,
        is_primary=True,
        actor_user_id=user_id,
    )

    with db.connect() as conn:
        art_row = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
    assert art_row is not None
    article_record = ArticleRecord(
        id=str(art_row["id"]),
        review_id=str(art_row["review_id"]),
        batch_id=art_row["batch_id"],
        title=str(art_row["title"]),
        normalized_title=str(art_row["normalized_title"]),
        abstract=str(art_row["abstract"]),
        authors=json_loads(art_row["authors"], default=[]),
        year=art_row["year"],
        journal=str(art_row["journal"]),
        volume=str(art_row["volume"]),
        issue=str(art_row["issue"]),
        pages=str(art_row["pages"]),
        doi=art_row["doi"],
        pmid=art_row["pmid"],
        arxiv_id=art_row["arxiv_id"],
        url=str(art_row["url"]),
        language=str(art_row["language"]),
        publication_type=str(art_row["publication_type"]),
        keywords=json_loads(art_row["keywords"], default=[]),
        dedup_status=DedupStatus(str(art_row["dedup_status"])),
        duplicate_of_id=art_row["duplicate_of_id"],
        duplicate_similarity=art_row["duplicate_similarity"],
        ai_rating=art_row["ai_rating"],
        stage=ArticleStage(str(art_row["stage"])),
        consensus_tiab=ConsensusValue(str(art_row["consensus_tiab"])),
        consensus_fulltext=ConsensusValue(str(art_row["consensus_fulltext"])),
        consensus_exclusion_reason=art_row["consensus_exclusion_reason"],
        labels=json_loads(art_row["labels"], default=[]),
        pdf_status=PdfStatus(str(art_row["pdf_status"])),
        is_pilot=bool(art_row["is_pilot"]),
        record_status=str(art_row["record_status"] or "active"),  # type: ignore[arg-type]
        deleted_at=art_row["deleted_at"],
        deleted_by=art_row["deleted_by"],
        copied_from_review_id=art_row["copied_from_review_id"],
        copied_from_article_id=art_row["copied_from_article_id"],
        created_at=str(art_row["created_at"]),
    )
    return ConfirmPdfReferenceResult(article=article_record, attachment=attachment, batch_id=batch_id)


# -----------------------------------------------------------------------------
# Matching & Bulk Auto-Match + Preview/Confirm
# -----------------------------------------------------------------------------


def _score_pdf_candidates(
    filename: str,
    pages: list[PdfPageText],
    meta_dict: dict[str, Any],
    articles: list[dict[str, Any]],
    by_doi: dict[str, dict[str, Any]],
    by_pmid: dict[str, dict[str, Any]],
    by_arxiv: dict[str, dict[str, Any]],
    already_claimed: set[str],
) -> tuple[
    Literal["matched", "ambiguous", "unmatched"],
    dict[str, Any] | None,
    str | None,
    float,
    str,
    list[BulkPdfCandidateMatch],
]:
    """
    Score a PDF against active corpus articles.
    Priority: DOI -> PMID -> arXiv -> fuzzy title+author+year.
    Divergent DOI Guard: if the PDF explicitly declares DOI(s) AND a candidate article has a
    non-empty DOI that does NOT intersect the PDF's DOIs, never match that article by fuzzy title.
    """
    heuristics = extract_pdf_identifiers_and_heuristics(filename, pages, meta_dict)
    pdf_dois: list[str] = list(heuristics["candidate_dois"])
    pdf_doi_set = set(pdf_dois)

    # 1. Exact DOI scan (check if multiple distinct DOIs match different unclaimed articles)
    matched_doi_arts: list[dict[str, Any]] = []
    seen_art_ids: set[str] = set()
    for cand_doi in pdf_dois:
        if cand_doi in by_doi:
            art = by_doi[cand_doi]
            if art["id"] not in already_claimed and art["id"] not in seen_art_ids:
                seen_art_ids.add(art["id"])
                matched_doi_arts.append(art)

    if len(matched_doi_arts) == 1:
        art = matched_doi_arts[0]
        cand = BulkPdfCandidateMatch(
            article_id=str(art["id"]),
            article_title=str(art["title"]),
            year=art.get("year"),
            doi=art.get("doi"),
            match_method="exact_doi",
            confidence=1.0,
            reason="Exact DOI match",
        )
        return "matched", art, "exact_doi", 1.0, "", [cand]
    if len(matched_doi_arts) > 1:
        cands = [
            BulkPdfCandidateMatch(
                article_id=str(a["id"]),
                article_title=str(a["title"]),
                year=a.get("year"),
                doi=a.get("doi"),
                match_method="exact_doi",
                confidence=0.95,
                reason="Multiple PDF DOIs match different review articles",
            )
            for a in matched_doi_arts[:5]
        ]
        return "ambiguous", None, None, 0.95, "Multiple distinct DOIs in PDF match multiple articles.", cands

    # 2. Exact PMID scan
    stem_raw = Path(filename).stem.replace("_", "/")
    front_text = f"{filename}\n{stem_raw}\n" + "\n".join(p.text for p in pages[:2])
    for match in _PMID_SCAN_RE.finditer(front_text):
        cand_pmid = normalize_pmid(match.group(1))
        if cand_pmid and cand_pmid in by_pmid:
            art = by_pmid[cand_pmid]
            if art["id"] not in already_claimed:
                cand = BulkPdfCandidateMatch(
                    article_id=str(art["id"]),
                    article_title=str(art["title"]),
                    year=art.get("year"),
                    doi=art.get("doi"),
                    match_method="exact_pmid",
                    confidence=1.0,
                    reason="Exact PMID match",
                )
                return "matched", art, "exact_pmid", 1.0, "", [cand]

    # 3. Exact arXiv scan
    for match in _ARXIV_SCAN_RE.finditer(front_text):
        cand_arxiv = normalize_arxiv_id(match.group(1))
        if cand_arxiv and cand_arxiv in by_arxiv:
            art = by_arxiv[cand_arxiv]
            if art["id"] not in already_claimed:
                cand = BulkPdfCandidateMatch(
                    article_id=str(art["id"]),
                    article_title=str(art["title"]),
                    year=art.get("year"),
                    doi=art.get("doi"),
                    match_method="exact_arxiv",
                    confidence=1.0,
                    reason="Exact arXiv match",
                )
                return "matched", art, "exact_arxiv", 1.0, "", [cand]
    stem_arxiv = normalize_arxiv_id(Path(filename).stem)
    if stem_arxiv and stem_arxiv in by_arxiv and by_arxiv[stem_arxiv]["id"] not in already_claimed:
        art = by_arxiv[stem_arxiv]
        cand = BulkPdfCandidateMatch(
            article_id=str(art["id"]),
            article_title=str(art["title"]),
            year=art.get("year"),
            doi=art.get("doi"),
            match_method="exact_arxiv",
            confidence=1.0,
            reason="Exact arXiv filename match",
        )
        return "matched", art, "exact_arxiv", 1.0, "", [cand]

    # 4. Fuzzy title (+ year & first-author corroboration), strictly honoring Divergent DOI Guard
    meta_title = str(meta_dict.get("title") or "").strip()
    candidate_probes: list[str] = []
    clean_stem = normalize_title(Path(filename).stem.replace("_", " ").replace("-", " "))
    if len(clean_stem) >= 12:
        candidate_probes.append(clean_stem)
    norm_meta = normalize_title(meta_title)
    if len(norm_meta) >= 12:
        candidate_probes.append(norm_meta)
    if pages and pages[0].text:
        first_lines = [
            ln.strip() for ln in pages[0].text.splitlines() if len(ln.strip()) >= 15
        ][:4]
        if first_lines:
            candidate_probes.append(normalize_title(" ".join(first_lines[:2])))
            candidate_probes.append(normalize_title(first_lines[0]))

    pdf_year = heuristics.get("year")
    scored: list[tuple[float, dict[str, Any], str]] = []
    divergent_doi_skipped = False

    for art in articles:
        if art["id"] in already_claimed:
            continue
        art_doi = normalize_doi(str(art.get("doi") or ""))
        if pdf_doi_set and art_doi and art_doi not in pdf_doi_set:
            # Divergent DOI Guard: never attach by title similarity when both have conflicting DOIs
            divergent_doi_skipped = True
            continue

        art_norm_title = art.get("normalized_title") or normalize_title(art["title"])
        if not art_norm_title:
            continue
        title_sim = 0.0
        for probe in candidate_probes:
            sim = max(
                fuzz.token_sort_ratio(probe, art_norm_title),
                fuzz.partial_ratio(art_norm_title, probe)
                if len(probe) >= len(art_norm_title) * 0.85
                else 0.0,
            ) / 100.0
            if sim > title_sim:
                title_sim = sim

        if title_sim < 0.65:
            continue

        bonus = 0.0
        reasons: list[str] = [f"Title {round(title_sim * 100)}%"]
        if pdf_year is not None and art.get("year") is not None and int(pdf_year) == int(art["year"]):
            bonus += 0.02
            reasons.append("year match")
        art_authors = art.get("authors")
        if isinstance(art_authors, str):
            art_authors = json_loads(art_authors, default=[])
        if isinstance(art_authors, list) and art_authors and front_text:
            first_surname = str(art_authors[0]).split(",")[0].split()[-1].strip().casefold()
            if len(first_surname) >= 3 and first_surname in front_text.casefold():
                bonus += 0.02
                reasons.append("author match")

        final_score = round(min(0.99, title_sim + bonus), 4)
        scored.append((final_score, art, ", ".join(reasons)))

    scored.sort(key=lambda item: item[0], reverse=True)
    top_candidates = [
        BulkPdfCandidateMatch(
            article_id=str(a["id"]),
            article_title=str(a["title"]),
            year=a.get("year"),
            doi=a.get("doi"),
            match_method="fuzzy_title",
            confidence=score,
            reason=why,
        )
        for score, a, why in scored[:4]
    ]

    if not scored:
        reason = (
            "Candidate articles rejected due to divergent DOI."
            if divergent_doi_skipped
            else "No matching DOI, PMID, arXiv ID, or title (>=85%) found."
        )
        return "unmatched", None, None, 0.0, reason, []

    best_score, best_art, _ = scored[0]
    second_score = scored[1][0] if len(scored) > 1 else 0.0

    if best_score >= 0.85:
        if second_score >= 0.85 and (best_score - second_score) < 0.03:
            return (
                "ambiguous",
                None,
                "fuzzy_title",
                best_score,
                "Ambiguous title match across multiple articles.",
                top_candidates,
            )
        return "matched", best_art, "fuzzy_title", best_score, "", top_candidates

    if best_score >= 0.70:
        return (
            "ambiguous",
            best_art,
            "fuzzy_title",
            best_score,
            "Low/moderate confidence title match; human confirmation required.",
            top_candidates,
        )

    return (
        "unmatched",
        None,
        None,
        best_score,
        "No matching DOI, PMID, arXiv ID, or title (>=85%) found.",
        top_candidates,
    )


def _match_single_pdf_to_corpus(
    filename: str,
    pages: list[PdfPageText],
    meta_title: str,
    articles: list[dict[str, Any]],
    by_doi: dict[str, dict[str, Any]],
    by_pmid: dict[str, dict[str, Any]],
    by_arxiv: dict[str, dict[str, Any]],
    already_claimed: set[str],
) -> tuple[dict[str, Any] | None, Literal["exact_doi", "exact_pmid", "exact_arxiv", "fuzzy_title"] | None, float, str]:
    """Backward-compatible wrapper around `_score_pdf_candidates` for My Library & existing callers."""
    status, art, method, conf, reason, _ = _score_pdf_candidates(
        filename,
        pages,
        {"title": meta_title},
        articles,
        by_doi,
        by_pmid,
        by_arxiv,
        already_claimed,
    )
    if status == "matched" and art is not None and method is not None:
        return art, method, conf, ""  # type: ignore[return-value]
    return None, None, conf, reason


def _load_active_review_articles_for_matching(
    db: Database, review_id: str
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT id, title, normalized_title, authors, year, doi, pmid, arxiv_id
            FROM articles
            WHERE review_id = ?
              AND dedup_status != 'resolved_duplicate'
              AND COALESCE(record_status, 'active') = 'active'
            """,
            (review_id,),
        ).fetchall()
    articles = [dict(r) for r in rows]
    by_doi = {str(a["doi"]): a for a in articles if a.get("doi")}
    by_pmid = {str(a["pmid"]): a for a in articles if a.get("pmid")}
    by_arxiv = {str(a["arxiv_id"]): a for a in articles if a.get("arxiv_id")}
    return articles, by_doi, by_pmid, by_arxiv


def preview_bulk_pdf_matches(
    db: Database,
    settings: CrivoSettings,
    *,
    review_id: str,
    user_id: str,
    files: list[tuple[str, bytes]],
) -> BulkPdfPreviewReport:
    """Validate, stage, and classify a batch of PDFs as matched/ambiguous/unmatched/failed before attaching."""
    articles, by_doi, by_pmid, by_arxiv = _load_active_review_articles_for_matching(db, review_id)
    claimed: set[str] = set()
    items: list[BulkPdfPreviewItem] = []
    matched_count = 0
    ambiguous_count = 0
    unmatched_count = 0
    failed_count = 0

    for filename, pdf_bytes in files:
        safe_name = Path(filename or "document.pdf").name
        try:
            page_count, pages, meta_dict, sha256_hex, is_scanned = extract_pdf_document(
                pdf_bytes, settings=settings
            )
        except ValidationError as exc:
            failed_count += 1
            items.append(
                BulkPdfPreviewItem(
                    filename=safe_name,
                    size_bytes=len(pdf_bytes or b""),
                    pipeline_status=PdfPipelineStatus.FAILED,
                    pipeline_error=exc.message,
                    match_status="failed",
                    reason=exc.message,
                )
            )
            continue

        pipeline_status = (
            PdfPipelineStatus.OCR_PENDING if is_scanned else PdfPipelineStatus.READY
        )
        staging_id = _save_staged_pdf(
            settings,
            review_id=review_id,
            user_id=user_id,
            filename=safe_name,
            pdf_bytes=pdf_bytes,
            sha256_hex=sha256_hex,
        )
        status, art, method, conf, reason, candidates = _score_pdf_candidates(
            safe_name,
            pages,
            meta_dict,
            articles,
            by_doi,
            by_pmid,
            by_arxiv,
            claimed,
        )
        if status == "matched" and art is not None:
            claimed.add(str(art["id"]))
            matched_count += 1
        elif status == "ambiguous":
            ambiguous_count += 1
        else:
            unmatched_count += 1

        items.append(
            BulkPdfPreviewItem(
                staging_id=staging_id,
                filename=safe_name,
                sha256=sha256_hex,
                size_bytes=len(pdf_bytes),
                page_count=page_count,
                pipeline_status=pipeline_status,
                match_status=status,
                suggested_article_id=str(art["id"]) if art is not None else None,
                suggested_article_title=str(art["title"]) if art is not None else None,
                match_method=method,
                confidence=conf,
                reason=reason,
                candidates=candidates,
            )
        )

    return BulkPdfPreviewReport(
        review_id=review_id,
        total_files=len(files),
        matched_count=matched_count,
        ambiguous_count=ambiguous_count,
        unmatched_count=unmatched_count,
        failed_count=failed_count,
        items=items,
    )


def confirm_bulk_pdf_matches(
    db: Database,
    settings: CrivoSettings,
    *,
    review_id: str,
    user_id: str,
    assignments: list[BulkPdfConfirmAssignment],
) -> list[ArticleAttachmentInfo]:
    """Attach manually confirmed / reviewed bulk PDF assignments from staging."""
    attached: list[ArticleAttachmentInfo] = []
    for item in assignments:
        orig_filename, pdf_bytes = _load_staged_pdf(
            settings,
            staging_id=item.staging_id,
            review_id=review_id,
            user_id=user_id,
            consume=True,
        )
        att = add_article_attachment(
            db,
            settings,
            review_id=review_id,
            article_id=item.article_id,
            filename=orig_filename,
            pdf_bytes=pdf_bytes,
            attachment_type=item.attachment_type,
            source=PdfSource.UPLOAD,
            is_primary=item.is_primary,
            actor_user_id=user_id,
        )
        attached.append(att)
    return attached


def bulk_match_and_attach_pdfs(
    db: Database,
    settings: CrivoSettings,
    *,
    review_id: str,
    files: list[tuple[str, bytes]],
    actor_user_id: str | None = None,
) -> BulkPdfUploadReport:
    """Auto-match multiple uploaded PDFs to review articles and attach only unambiguous high-confidence matches."""
    articles, by_doi, by_pmid, by_arxiv = _load_active_review_articles_for_matching(db, review_id)

    matched: list[BulkPdfMatchEntry] = []
    unmatched: list[BulkPdfUnmatchedEntry] = []
    ambiguous: list[BulkPdfPreviewItem] = []
    items: list[BulkPdfPreviewItem] = []
    claimed: set[str] = set()
    failed_count = 0

    for filename, pdf_bytes in files:
        safe_name = Path(filename or "document.pdf").name
        try:
            page_count, pages, meta_dict, sha256_hex, is_scanned = extract_pdf_document(
                pdf_bytes, settings=settings
            )
        except ValidationError as exc:
            failed_count += 1
            unmatched.append(BulkPdfUnmatchedEntry(filename=filename, reason=exc.message))
            items.append(
                BulkPdfPreviewItem(
                    filename=safe_name,
                    size_bytes=len(pdf_bytes or b""),
                    pipeline_status=PdfPipelineStatus.FAILED,
                    pipeline_error=exc.message,
                    match_status="failed",
                    reason=exc.message,
                )
            )
            continue

        pipeline_status = (
            PdfPipelineStatus.OCR_PENDING if is_scanned else PdfPipelineStatus.READY
        )
        status, art, method, conf, reason, candidates = _score_pdf_candidates(
            safe_name,
            pages,
            meta_dict,
            articles,
            by_doi,
            by_pmid,
            by_arxiv,
            claimed,
        )

        if status != "matched" or art is None or method is None:
            unmatched.append(BulkPdfUnmatchedEntry(filename=filename, reason=reason))
            preview_item = BulkPdfPreviewItem(
                filename=safe_name,
                sha256=sha256_hex,
                size_bytes=len(pdf_bytes),
                page_count=page_count,
                pipeline_status=pipeline_status,
                match_status=status,
                suggested_article_id=str(art["id"]) if art is not None else None,
                suggested_article_title=str(art["title"]) if art is not None else None,
                match_method=method,
                confidence=conf,
                reason=reason,
                candidates=candidates,
            )
            items.append(preview_item)
            if status == "ambiguous":
                ambiguous.append(preview_item)
            continue

        attach_pdf_to_article(
            db,
            settings,
            review_id=review_id,
            article_id=str(art["id"]),
            filename=filename,
            pdf_bytes=pdf_bytes,
            source=PdfSource.UPLOAD,
            actor_user_id=actor_user_id,
        )
        claimed.add(str(art["id"]))
        matched.append(
            BulkPdfMatchEntry(
                filename=filename,
                article_id=str(art["id"]),
                article_title=str(art["title"]),
                match_method=method,  # type: ignore[arg-type]
                confidence=conf,
            )
        )
        items.append(
            BulkPdfPreviewItem(
                filename=safe_name,
                sha256=sha256_hex,
                size_bytes=len(pdf_bytes),
                page_count=page_count,
                pipeline_status=pipeline_status,
                match_status="matched",
                suggested_article_id=str(art["id"]),
                suggested_article_title=str(art["title"]),
                match_method=method,
                confidence=conf,
                candidates=candidates,
            )
        )

    return BulkPdfUploadReport(
        review_id=review_id,
        total_files=len(files),
        matched_count=len(matched),
        matched=matched,
        unmatched=unmatched,
        ambiguous_count=len(ambiguous),
        ambiguous=ambiguous,
        failed_count=failed_count,
        items=items,
    )


def read_article_fulltext(
    db: Database,
    article_id: str,
    *,
    attachment_id: str | None = None,
    prefer_ocr: bool = True,
    pages: list[int] | None = None,
) -> ArticleFullTextResponse:
    """Read paginated plain text from an article's specific or primary attachment (preferring OCR layer when available)."""
    with db.connect() as conn:
        if attachment_id is not None:
            att_row = conn.execute(
                """
                SELECT aa.*, a.title
                FROM article_attachments aa
                JOIN articles a ON a.id = aa.article_id
                WHERE aa.id = ? AND aa.article_id = ? AND aa.status = 'active'
                """,
                (attachment_id, article_id),
            ).fetchone()
        else:
            att_row = conn.execute(
                """
                SELECT aa.*, a.title
                FROM article_attachments aa
                JOIN articles a ON a.id = aa.article_id
                WHERE aa.article_id = ? AND aa.status = 'active'
                ORDER BY aa.is_primary DESC, aa.created_at DESC, aa.rowid DESC
                LIMIT 1
                """,
                (article_id,),
            ).fetchone()

        if att_row is not None:
            raw_native = json_loads(att_row["extracted_pages_json"], default=[])
            raw_ocr = json_loads(att_row["ocr_pages_json"], default=[])
            text_source: Literal["native", "ocr", "empty"] = "native"
            if prefer_ocr and int(att_row["ocr_applied"] or 0) and raw_ocr:
                chosen_raw = raw_ocr
                text_source = "ocr"
            else:
                chosen_raw = raw_native
                if not chosen_raw or all(not str(item.get("text") or "").strip() for item in chosen_raw):
                    text_source = "empty"

            all_pages = [PdfPageText.model_validate(item) for item in chosen_raw]
            selected_pages = (
                [p for p in all_pages if p.page in set(pages)] if pages is not None else all_pages
            )
            return ArticleFullTextResponse(
                article_id=article_id,
                title=str(att_row["title"]),
                original_filename=str(att_row["original_filename"]),
                source=PdfSource(str(att_row["source"])),
                page_count=int(att_row["page_count"] or 0),
                pages=selected_pages,
                attachment_id=str(att_row["id"]),
                sha256=str(att_row["sha256"]),
                pipeline_status=str(att_row["pipeline_status"] or "ready"),
                ocr_applied=bool(att_row["ocr_applied"]),
                ocr_provider=str(att_row["ocr_provider"] or ""),
                text_source=text_source,
            )

        # Fallback to legacy article_pdfs table
        row = conn.execute(
            """
            SELECT
                ap.original_filename,
                ap.source,
                ap.page_count,
                ap.extracted_pages_json,
                a.title
            FROM article_pdfs ap
            JOIN articles a ON a.id = ap.article_id
            WHERE ap.article_id = ?
            """,
            (article_id,),
        ).fetchone()
    if row is None:
        raise NotFoundError(f"No PDF is attached to article '{article_id}'.")

    all_pages = [
        PdfPageText.model_validate(item)
        for item in json_loads(row["extracted_pages_json"], default=[])
    ]
    selected_pages = (
        [p for p in all_pages if p.page in set(pages)] if pages is not None else all_pages
    )
    return ArticleFullTextResponse(
        article_id=article_id,
        title=str(row["title"]),
        original_filename=str(row["original_filename"]),
        source=PdfSource(row["source"]),
        page_count=int(row["page_count"]),
        pages=selected_pages,
    )


def get_article_pdf_file_info(
    db: Database,
    article_id: str,
    *,
    attachment_id: str | None = None,
) -> tuple[Path, str, PdfSource, int]:
    """Return `(file_path, original_filename, source, page_count)` for an attached PDF or specific attachment."""
    with db.connect() as conn:
        if attachment_id is not None:
            att_row = conn.execute(
                """
                SELECT file_path, original_filename, source, page_count
                FROM article_attachments
                WHERE id = ? AND article_id = ? AND status = 'active'
                """,
                (attachment_id, article_id),
            ).fetchone()
            if att_row is None:
                raise NotFoundError(
                    f"Attachment '{attachment_id}' not found on article '{article_id}'."
                )
            path = Path(str(att_row["file_path"]))
            if not path.is_file():
                raise NotFoundError(f"PDF file missing on disk for attachment '{attachment_id}'.")
            return (
                path,
                str(att_row["original_filename"]),
                PdfSource(str(att_row["source"])),
                int(att_row["page_count"] or 0),
            )

        att_row = conn.execute(
            """
            SELECT file_path, original_filename, source, page_count
            FROM article_attachments
            WHERE article_id = ? AND status = 'active'
            ORDER BY is_primary DESC, created_at DESC, rowid DESC
            LIMIT 1
            """,
            (article_id,),
        ).fetchone()
        if att_row is not None:
            path = Path(str(att_row["file_path"]))
            if not path.is_file():
                raise NotFoundError(f"PDF file missing on disk for article '{article_id}'.")
            return (
                path,
                str(att_row["original_filename"]),
                PdfSource(str(att_row["source"])),
                int(att_row["page_count"] or 0),
            )

        row = conn.execute(
            "SELECT file_path, original_filename, source, page_count FROM article_pdfs WHERE article_id = ?",
            (article_id,),
        ).fetchone()
    if row is None:
        raise NotFoundError(f"No PDF is attached to article '{article_id}'.")
    path = Path(row["file_path"])
    if not path.is_file():
        raise NotFoundError(f"PDF file missing on disk for article '{article_id}'.")
    return path, str(row["original_filename"]), PdfSource(row["source"]), int(row["page_count"])


# -----------------------------------------------------------------------------
# Free Open Access PDF Retrieval Waterfall (arXiv -> Unpaywall -> OpenAlex -> Europe PMC)
# Strict legal allowlist / no paywall bypass or institutional proxy hopping
# -----------------------------------------------------------------------------


def _is_allowed_oa_url(url: str) -> bool:
    """Validate URL scheme and reject private/loopback networks and unauthorized paywall-bypass hosts."""
    if not url:
        return False
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
        return False
    for blocked in _BLOCKED_OA_HOST_MARKERS:
        if blocked in host:
            return False
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return False
    except ValueError:
        pass
    return True


def _try_download_pdf(
    client: httpx.Client,
    url: str,
    *,
    max_file_bytes: int = 50 * 1024 * 1024,
) -> bytes | None:
    if not _is_allowed_oa_url(url):
        return None
    try:
        resp = client.get(url, follow_redirects=True)
        final_url = str(resp.url) if getattr(resp, "url", None) else url
        if final_url and not _is_allowed_oa_url(final_url):
            return None
        if (
            resp.status_code == 200
            and len(resp.content) <= max_file_bytes
            and resp.content.lstrip()[:1024].startswith(b"%PDF-")
        ):
            return resp.content
    except httpx.HTTPError:
        return None
    return None


def _resolve_oa_pdf_for_article(
    client: httpx.Client,
    article: sqlite3.Row | dict[str, Any],
    *,
    unpaywall_email: str,
    max_file_bytes: int = 50 * 1024 * 1024,
) -> tuple[bytes | None, PdfSource | None, str]:
    doi = article["doi"]
    pmid = article["pmid"]
    arxiv_id = article["arxiv_id"]

    # 1. arXiv direct PDF
    if arxiv_id:
        pdf_bytes = _try_download_pdf(
            client, f"https://arxiv.org/pdf/{arxiv_id}.pdf", max_file_bytes=max_file_bytes
        )
        if pdf_bytes:
            return pdf_bytes, PdfSource.ARXIV, f"https://arxiv.org/pdf/{arxiv_id}.pdf"

    # 2. Unpaywall API
    if doi:
        encoded_doi = url_quote(str(doi), safe="/")
        try:
            r = client.get(
                f"https://api.unpaywall.org/v2/{encoded_doi}",
                params={"email": unpaywall_email},
                follow_redirects=True,
            )
            if r.status_code == 200:
                payload = r.json()
                candidates: list[str] = []
                best_loc = payload.get("best_oa_location") or {}
                if best_loc.get("url_for_pdf"):
                    candidates.append(str(best_loc["url_for_pdf"]))
                for loc in payload.get("oa_locations") or []:
                    if loc.get("url_for_pdf"):
                        candidates.append(str(loc["url_for_pdf"]))
                for cand_url in candidates:
                    pdf_bytes = _try_download_pdf(
                        client, cand_url, max_file_bytes=max_file_bytes
                    )
                    if pdf_bytes:
                        return pdf_bytes, PdfSource.UNPAYWALL, cand_url
        except (httpx.HTTPError, ValueError):
            pass

    # 3. OpenAlex API
    if doi:
        try:
            r = client.get(
                f"https://api.openalex.org/works/https://doi.org/{doi}",
                follow_redirects=True,
            )
            if r.status_code == 200:
                payload = r.json()
                oa_candidates: list[str] = []
                best_oa = payload.get("best_oa_location") or {}
                if best_oa.get("pdf_url"):
                    oa_candidates.append(str(best_oa["pdf_url"]))
                oa_info = payload.get("open_access") or {}
                if oa_info.get("oa_url"):
                    oa_candidates.append(str(oa_info["oa_url"]))
                for cand_url in oa_candidates:
                    pdf_bytes = _try_download_pdf(
                        client, cand_url, max_file_bytes=max_file_bytes
                    )
                    if pdf_bytes:
                        return pdf_bytes, PdfSource.OPENALEX, cand_url
        except (httpx.HTTPError, ValueError):
            pass

    # 4. Europe PMC API (supports DOI and PMID)
    if doi or pmid:
        epmc_query = f'DOI:"{doi}"' if doi else f"EXT_ID:{pmid} AND SRC:MED"
        try:
            r = client.get(
                "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                params={"query": epmc_query, "format": "json", "pageSize": "1"},
                follow_redirects=True,
            )
            if r.status_code == 200:
                results = ((r.json().get("resultList") or {}).get("result")) or []
                if results:
                    pmcid = results[0].get("pmcid")
                    if pmcid:
                        epmc_pdf_url = (
                            f"https://europepmc.org/backend/ptpmcrender.fcgi?accid={pmcid}&blobtype=pdf"
                        )
                        pdf_bytes = _try_download_pdf(
                            client, epmc_pdf_url, max_file_bytes=max_file_bytes
                        )
                        if pdf_bytes:
                            return pdf_bytes, PdfSource.EUROPEPMC, epmc_pdf_url
        except (httpx.HTTPError, ValueError):
            pass

    return None, None, "No Open Access PDF found across arXiv, Unpaywall, OpenAlex, or Europe PMC."


def fetch_open_access_pdfs_for_review(
    db: Database,
    settings: CrivoSettings,
    *,
    review_id: str,
    article_ids: list[str] | None = None,
    unpaywall_email: str = "crivo@open-slr.org",
    http_client: httpx.Client | None = None,
    actor_user_id: str | None = None,
) -> OpenAccessFetchReport:
    """Query free Open Access aggregators to automatically retrieve and attach PDFs."""
    with db.connect() as conn:
        if article_ids:
            placeholders = ",".join("?" for _ in article_ids)
            rows = conn.execute(
                f"""
                SELECT id, title, doi, pmid, arxiv_id, pdf_status
                FROM articles
                WHERE review_id = ?
                  AND dedup_status != 'resolved_duplicate'
                  AND COALESCE(record_status, 'active') = 'active'
                  AND id IN ({placeholders})
                ORDER BY created_at ASC
                """,
                [review_id, *article_ids],
            ).fetchall()
        else:
            # Default: prioritize fulltext/included studies, or all active studies if none promoted yet
            rows = conn.execute(
                """
                SELECT id, title, doi, pmid, arxiv_id, pdf_status
                FROM articles
                WHERE review_id = ?
                  AND dedup_status != 'resolved_duplicate'
                  AND COALESCE(record_status, 'active') = 'active'
                  AND stage IN ('fulltext', 'included')
                ORDER BY created_at ASC
                """,
                (review_id,),
            ).fetchall()
            if not rows:
                rows = conn.execute(
                    """
                    SELECT id, title, doi, pmid, arxiv_id, pdf_status
                    FROM articles
                    WHERE review_id = ?
                      AND dedup_status != 'resolved_duplicate'
                      AND COALESCE(record_status, 'active') = 'active'
                    ORDER BY created_at ASC
                    """,
                    (review_id,),
                ).fetchall()

    owns_client = http_client is None
    client = http_client or httpx.Client(
        timeout=20.0,
        headers={"User-Agent": "CrivoSLR/0.1 (Open-Source SLR; mailto:crivo@open-slr.org)"},
    )

    results: list[OpenAccessItemResult] = []
    downloaded_count = 0
    already_count = 0
    not_found_count = 0

    try:
        for row in rows:
            aid = str(row["id"])
            title = str(row["title"])
            if row["pdf_status"] == "uploaded":
                already_count += 1
                results.append(
                    OpenAccessItemResult(
                        article_id=aid,
                        title=title,
                        status="already_uploaded",
                        detail="PDF already attached.",
                    )
                )
                continue

            if not (row["doi"] or row["pmid"] or row["arxiv_id"]):
                not_found_count += 1
                results.append(
                    OpenAccessItemResult(
                        article_id=aid,
                        title=title,
                        status="not_found",
                        detail="Missing DOI, PMID, and arXiv ID.",
                    )
                )
                continue

            pdf_bytes, source, detail = _resolve_oa_pdf_for_article(
                client,
                row,
                unpaywall_email=unpaywall_email,
                max_file_bytes=settings.pdf_max_file_bytes,
            )
            if pdf_bytes and source is not None:
                try:
                    attach_pdf_to_article(
                        db,
                        settings,
                        review_id=review_id,
                        article_id=aid,
                        filename=f"{aid}_{source.value}.pdf",
                        pdf_bytes=pdf_bytes,
                        source=source,
                        actor_user_id=actor_user_id,
                    )
                    downloaded_count += 1
                    results.append(
                        OpenAccessItemResult(
                            article_id=aid,
                            title=title,
                            status="downloaded",
                            source=source,
                            detail=detail,
                        )
                    )
                except ValidationError as exc:
                    not_found_count += 1
                    results.append(
                        OpenAccessItemResult(
                            article_id=aid,
                            title=title,
                            status="error",
                            detail=exc.message,
                        )
                    )
            else:
                not_found_count += 1
                results.append(
                    OpenAccessItemResult(
                        article_id=aid,
                        title=title,
                        status="not_found",
                        detail=detail,
                    )
                )
    finally:
        if owns_client:
            client.close()

    return OpenAccessFetchReport(
        review_id=review_id,
        attempted_count=len(rows),
        downloaded_count=downloaded_count,
        already_uploaded_count=already_count,
        not_found_count=not_found_count,
        results=results,
    )
