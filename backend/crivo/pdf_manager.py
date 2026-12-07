"""PDF full-text storage, PyMuPDF per-page extraction, Bulk Auto-Matcher, Evidence Locator, and Open Access waterfall."""

from __future__ import annotations

from pathlib import Path
import re
import sqlite3
from typing import Any, Literal
from urllib.parse import quote as url_quote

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
    ArticleFullTextResponse,
    ArticlePdfInfo,
    BulkPdfMatchEntry,
    BulkPdfUnmatchedEntry,
    BulkPdfUploadReport,
    EvidenceLocationMatch,
    OpenAccessFetchReport,
    OpenAccessItemResult,
    PdfPageText,
    PdfSource,
)

_DOI_SCAN_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Z0-9]+)\b", re.IGNORECASE)
_PMID_SCAN_RE = re.compile(r"\bPMID\s*[:#]?\s*(\d{5,9})\b", re.IGNORECASE)
_ARXIV_SCAN_RE = re.compile(r"\barXiv\s*:\s*(\d{4}\.\d{4,5}(?:v\d+)?)\b", re.IGNORECASE)
_WHITESPACE_RE = re.compile(r"\s+")


def extract_pdf_pages(pdf_bytes: bytes) -> tuple[int, list[PdfPageText], str]:
    """
    Validate and extract 1-based per-page plain text and PDF metadata title using PyMuPDF (`fitz`).
    Returns `(page_count, pages, metadata_title)`.
    """
    if not pdf_bytes or not pdf_bytes.lstrip().startswith(b"%PDF-"):
        raise ValidationError("Invalid PDF payload: file does not start with %PDF- header.")

    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise ValidationError(f"Failed to open PDF document: {exc}") from exc

    try:
        if doc.page_count < 1:
            raise ValidationError("PDF document contains zero pages.")
        meta_title = str((doc.metadata or {}).get("title") or "").strip()
        pages: list[PdfPageText] = []
        for idx in range(doc.page_count):
            page = doc.load_page(idx)
            raw_text = page.get_text("text") or ""
            pages.append(PdfPageText(page=idx + 1, text=raw_text.strip()))
        return doc.page_count, pages, meta_title
    finally:
        doc.close()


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
    """Look up an article's extracted PDF pages (if any) and locate `quote`."""
    if not quote or len(quote.strip()) < 6:
        return EvidenceLocationMatch(found=False)
    with db.connect() as conn:
        row = conn.execute(
            "SELECT extracted_pages_json FROM article_pdfs WHERE article_id = ?",
            (article_id,),
        ).fetchone()
    if row is None:
        return EvidenceLocationMatch(found=False)
    raw_pages = json_loads(row["extracted_pages_json"], default=[])
    pages = [PdfPageText.model_validate(item) for item in raw_pages]
    return locate_evidence_in_pages(pages, quote)


def attach_pdf_to_article(
    db: Database,
    settings: CrivoSettings,
    *,
    review_id: str,
    article_id: str,
    filename: str,
    pdf_bytes: bytes,
    source: PdfSource = PdfSource.UPLOAD,
    actor_user_id: str | None = None,
) -> ArticlePdfInfo:
    """Persist PDF file on disk, extract paginated text via PyMuPDF, and link to `article_id`."""
    page_count, pages, _ = extract_pdf_pages(pdf_bytes)
    safe_original = Path(filename or f"{article_id}.pdf").name
    review_pdf_dir = (settings.pdfs_dir / review_id).resolve()
    review_pdf_dir.mkdir(parents=True, exist_ok=True)
    dest_path = review_pdf_dir / f"{article_id}.pdf"

    with db.connect() as conn:
        art_row = conn.execute(
            "SELECT id FROM articles WHERE id = ? AND review_id = ?",
            (article_id, review_id),
        ).fetchone()
        if art_row is None:
            raise NotFoundError(
                f"Article '{article_id}' not found in review '{review_id}'."
            )

        dest_path.write_bytes(pdf_bytes)

        existing = conn.execute(
            "SELECT id FROM article_pdfs WHERE article_id = ?",
            (article_id,),
        ).fetchone()
        pdf_id = str(existing["id"]) if existing else new_id()
        now = utc_now_iso()
        serialized_pages = json_dumps([p.model_dump() for p in pages])

        conn.execute(
            """
            INSERT INTO article_pdfs (
                id, article_id, file_path, original_filename,
                source, page_count, extracted_pages_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(article_id) DO UPDATE SET
                file_path = excluded.file_path,
                original_filename = excluded.original_filename,
                source = excluded.source,
                page_count = excluded.page_count,
                extracted_pages_json = excluded.extracted_pages_json,
                created_at = excluded.created_at
            """,
            (
                pdf_id,
                article_id,
                str(dest_path),
                safe_original,
                source.value,
                page_count,
                serialized_pages,
                now,
            ),
        )
        conn.execute(
            "UPDATE articles SET pdf_status = 'uploaded' WHERE id = ?",
            (article_id,),
        )
        db.record_audit(
            conn,
            action="pdf.attached",
            target_type="article",
            target_id=article_id,
            user_id=actor_user_id,
            review_id=review_id,
            details={
                "filename": safe_original,
                "source": source.value,
                "page_count": page_count,
            },
        )

    return ArticlePdfInfo(
        id=pdf_id,
        article_id=article_id,
        original_filename=safe_original,
        source=source,
        page_count=page_count,
        created_at=now,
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
    """Match an uploaded PDF to an active article via DOI/PMID/arXiv or fuzzy title similarity."""
    stem_raw = Path(filename).stem.replace("_", "/")
    front_text = f"{filename}\n{stem_raw}\n" + "\n".join(p.text for p in pages[:2])

    # 1. Exact DOI scan
    for match in _DOI_SCAN_RE.finditer(front_text):
        cand_doi = normalize_doi(match.group(1))
        if cand_doi and cand_doi in by_doi:
            art = by_doi[cand_doi]
            if art["id"] not in already_claimed:
                return art, "exact_doi", 1.0, ""

    # 2. Exact PMID scan
    for match in _PMID_SCAN_RE.finditer(front_text):
        cand_pmid = normalize_pmid(match.group(1))
        if cand_pmid and cand_pmid in by_pmid:
            art = by_pmid[cand_pmid]
            if art["id"] not in already_claimed:
                return art, "exact_pmid", 1.0, ""

    # 3. Exact arXiv scan
    for match in _ARXIV_SCAN_RE.finditer(front_text):
        cand_arxiv = normalize_arxiv_id(match.group(1))
        if cand_arxiv and cand_arxiv in by_arxiv:
            art = by_arxiv[cand_arxiv]
            if art["id"] not in already_claimed:
                return art, "exact_arxiv", 1.0, ""
    stem_arxiv = normalize_arxiv_id(Path(filename).stem)
    if stem_arxiv and stem_arxiv in by_arxiv and by_arxiv[stem_arxiv]["id"] not in already_claimed:
        return by_arxiv[stem_arxiv], "exact_arxiv", 1.0, ""

    # 4. Fuzzy title match against filename stem, PDF metadata title, and first lines of page 1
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

    best_art: dict[str, Any] | None = None
    best_sim = 0.0
    second_best_sim = 0.0

    for art in articles:
        if art["id"] in already_claimed:
            continue
        art_norm_title = art["normalized_title"] or normalize_title(art["title"])
        if not art_norm_title:
            continue
        art_sim = 0.0
        for probe in candidate_probes:
            sim = max(
                fuzz.token_sort_ratio(probe, art_norm_title),
                fuzz.partial_ratio(art_norm_title, probe)
                if len(probe) >= len(art_norm_title) * 0.85
                else 0.0,
            ) / 100.0
            if sim > art_sim:
                art_sim = sim
        if art_sim > best_sim:
            second_best_sim = best_sim
            best_sim = art_sim
            best_art = art
        elif art_sim > second_best_sim:
            second_best_sim = art_sim

    if best_art is not None and best_sim >= 0.85:
        if second_best_sim >= 0.85 and (best_sim - second_best_sim) < 0.03:
            return None, None, best_sim, "Ambiguous title match across multiple articles."
        return best_art, "fuzzy_title", round(best_sim, 4), ""

    return None, None, best_sim, "No matching DOI, PMID, arXiv ID, or title (>=85%) found."


def bulk_match_and_attach_pdfs(
    db: Database,
    settings: CrivoSettings,
    *,
    review_id: str,
    files: list[tuple[str, bytes]],
    actor_user_id: str | None = None,
) -> BulkPdfUploadReport:
    """Auto-match multiple uploaded PDFs to review articles and attach all high-confidence matches."""
    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT id, title, normalized_title, doi, pmid, arxiv_id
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

    matched: list[BulkPdfMatchEntry] = []
    unmatched: list[BulkPdfUnmatchedEntry] = []
    claimed: set[str] = set()

    for filename, pdf_bytes in files:
        try:
            _, pages, meta_title = extract_pdf_pages(pdf_bytes)
        except ValidationError as exc:
            unmatched.append(
                BulkPdfUnmatchedEntry(filename=filename, reason=exc.message)
            )
            continue

        art, method, conf, fail_reason = _match_single_pdf_to_corpus(
            filename,
            pages,
            meta_title,
            articles,
            by_doi,
            by_pmid,
            by_arxiv,
            claimed,
        )
        if art is None or method is None:
            unmatched.append(
                BulkPdfUnmatchedEntry(filename=filename, reason=fail_reason)
            )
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
                match_method=method,
                confidence=conf,
            )
        )

    return BulkPdfUploadReport(
        review_id=review_id,
        total_files=len(files),
        matched_count=len(matched),
        matched=matched,
        unmatched=unmatched,
    )


def read_article_fulltext(
    db: Database,
    article_id: str,
    *,
    pages: list[int] | None = None,
) -> ArticleFullTextResponse:
    """Read paginated plain text extracted from an article's attached PDF."""
    with db.connect() as conn:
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
    if pages is not None:
        wanted = set(pages)
        selected_pages = [p for p in all_pages if p.page in wanted]
    else:
        selected_pages = all_pages

    return ArticleFullTextResponse(
        article_id=article_id,
        title=str(row["title"]),
        original_filename=str(row["original_filename"]),
        source=PdfSource(row["source"]),
        page_count=int(row["page_count"]),
        pages=selected_pages,
    )


def get_article_pdf_file_info(db: Database, article_id: str) -> tuple[Path, str, PdfSource, int]:
    """Return `(file_path, original_filename, source, page_count)` for an attached PDF."""
    with db.connect() as conn:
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
# -----------------------------------------------------------------------------


def _try_download_pdf(client: httpx.Client, url: str) -> bytes | None:
    if not url:
        return None
    try:
        resp = client.get(url, follow_redirects=True)
        if resp.status_code == 200 and resp.content.lstrip().startswith(b"%PDF-"):
            return resp.content
    except httpx.HTTPError:
        return None
    return None


def _resolve_oa_pdf_for_article(
    client: httpx.Client,
    article: sqlite3.Row | dict[str, Any],
    *,
    unpaywall_email: str,
) -> tuple[bytes | None, PdfSource | None, str]:
    doi = article["doi"]
    pmid = article["pmid"]
    arxiv_id = article["arxiv_id"]

    # 1. arXiv direct PDF
    if arxiv_id:
        pdf_bytes = _try_download_pdf(client, f"https://arxiv.org/pdf/{arxiv_id}.pdf")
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
                    pdf_bytes = _try_download_pdf(client, cand_url)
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
                    pdf_bytes = _try_download_pdf(client, cand_url)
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
                        pdf_bytes = _try_download_pdf(client, epmc_pdf_url)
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
                client, row, unpaywall_email=unpaywall_email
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
