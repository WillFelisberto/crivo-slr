"""Identifier normalization, RapidFuzz pairwise similarity, survivor selection, and Auto-Resolver."""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from typing import Any
from urllib.parse import unquote

from rapidfuzz import fuzz

from crivo.db import Database, json_dumps, json_loads, new_id, utc_now_iso
from crivo.models import (
    ArticleRecord,
    ConsensusValue,
    DeduplicationReport,
    DedupStatus,
    DuplicatePairItem,
    PdfStatus,
    ArticleStage,
    deduplicate_clean_strings,
)

_DOI_PREFIX_RE = re.compile(
    r"^(?:https?://(?:dx\.)?doi\.org/|doi\.org/|doi:\s*)",
    re.IGNORECASE,
)
_DOI_EMBEDDED_RE = re.compile(r"(10\.\d{4,9}/[^\s\"<>]+)", re.IGNORECASE)
_PMID_URL_RE = re.compile(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)", re.IGNORECASE)
_ARXIV_PREFIX_RE = re.compile(
    r"^(?:https?://arxiv\.org/(?:abs|pdf)/|arxiv:\s*)",
    re.IGNORECASE,
)
_ARXIV_VERSION_RE = re.compile(r"v\d+$", re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_LATEX_CMD_RE = re.compile(r"\\[a-zA-Z]+\{([^}]*)\}")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
_MULTISPACE_RE = re.compile(r"\s+")


def normalize_doi(raw: str | None) -> str | None:
    """Normalize DOI to bare lowercase `10.xxxx/...` or return None if invalid/absent."""
    if not raw:
        return None
    cleaned = unquote(str(raw).strip())
    cleaned = _DOI_PREFIX_RE.sub("", cleaned).strip()
    match = _DOI_EMBEDDED_RE.search(cleaned)
    if match:
        cleaned = match.group(1)
    cleaned = cleaned.rstrip(".,;)]}>\"'")
    if not cleaned or "/" not in cleaned or not cleaned.startswith("10."):
        return None
    return cleaned.lower()


def normalize_pmid(raw: str | int | None) -> str | None:
    """Normalize PubMed ID to a pure digit string or return None."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    url_match = _PMID_URL_RE.search(text)
    if url_match:
        return url_match.group(1)
    cleaned = re.sub(r"^pmid\s*:\s*", "", text, flags=re.IGNORECASE).strip()
    if cleaned.isdigit():
        return cleaned
    return None


def normalize_arxiv_id(raw: str | None) -> str | None:
    """Normalize arXiv identifier stripping URLs, `arXiv:` prefix, `.pdf`, and `vN` version suffix."""
    if not raw:
        return None
    cleaned = str(raw).strip()
    if not cleaned:
        return None
    cleaned = _ARXIV_PREFIX_RE.sub("", cleaned).strip()
    if cleaned.lower().endswith(".pdf"):
        cleaned = cleaned[:-4]
    cleaned = _ARXIV_VERSION_RE.sub("", cleaned).strip(" /.")
    if not cleaned:
        return None
    # Reject strings that look like regular DOIs unless 10.48550/arXiv.<id>
    lower = cleaned.lower()
    if lower.startswith("10.48550/arxiv."):
        lower = lower.removeprefix("10.48550/arxiv.")
        lower = _ARXIV_VERSION_RE.sub("", lower)
    elif lower.startswith("10."):
        return None
    return lower


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def normalize_title(raw: str | None) -> str:
    """Normalize paper title for fuzzy matching (strip HTML/LaTeX/diacritics/punctuation, lowercase)."""
    if not raw:
        return ""
    text = _HTML_TAG_RE.sub(" ", str(raw))
    text = _LATEX_CMD_RE.sub(r"\1", text)
    text = text.replace("{", "").replace("}", "")
    text = _strip_accents(text).lower()
    text = _NON_ALNUM_RE.sub(" ", text)
    return _MULTISPACE_RE.sub(" ", text).strip()


def extract_first_author_surname(authors: list[str]) -> str:
    """Extract normalized surname of the first author across `Surname, Given`, `Surname AB`, and `Given Surname`."""
    if not authors:
        return ""
    first = _strip_accents(authors[0]).strip()
    if not first:
        return ""
    if "," in first:
        surname = first.split(",", 1)[0]
    else:
        parts = first.split()
        if len(parts) == 1:
            surname = parts[0]
        elif (
            len(parts) == 2
            and len(parts[1].rstrip(".")) <= 3
            and parts[1].replace(".", "").isupper()
        ):
            # PubMed short format e.g. "Silva WS"
            surname = parts[0]
        else:
            surname = parts[-1]
    cleaned = _NON_ALNUM_RE.sub("", surname.lower())
    return cleaned


def compute_pair_similarity(
    a: dict[str, Any] | ArticleRecord,
    b: dict[str, Any] | ArticleRecord,
) -> tuple[float, str]:
    """
    Compute Rayyan-style duplicate similarity score in [0.0, 1.0] and match reason.

    Weights when exact IDs do not match:
      70% normalized title + 15% publication year + 15% first author surname.
    """
    doi_a = a["doi"] if isinstance(a, dict) else a.doi
    doi_b = b["doi"] if isinstance(b, dict) else b.doi
    if doi_a and doi_b and doi_a == doi_b:
        return 1.0, "exact_doi"

    pmid_a = a["pmid"] if isinstance(a, dict) else a.pmid
    pmid_b = b["pmid"] if isinstance(b, dict) else b.pmid
    if pmid_a and pmid_b and pmid_a == pmid_b:
        return 1.0, "exact_pmid"

    arxiv_a = a["arxiv_id"] if isinstance(a, dict) else a.arxiv_id
    arxiv_b = b["arxiv_id"] if isinstance(b, dict) else b.arxiv_id
    if arxiv_a and arxiv_b and arxiv_a == arxiv_b:
        return 0.99, "exact_arxiv"

    # If both records carry distinct curated DOIs (neither is an arXiv DOI), avoid auto-merging as 1.0
    distinct_dois = (
        bool(doi_a and doi_b and doi_a != doi_b)
        and not str(doi_a).startswith("10.48550/")
        and not str(doi_b).startswith("10.48550/")
    )

    title_a = (
        a["normalized_title"]
        if isinstance(a, dict)
        else a.normalized_title
    ) or normalize_title(a["title"] if isinstance(a, dict) else a.title)
    title_b = (
        b["normalized_title"]
        if isinstance(b, dict)
        else b.normalized_title
    ) or normalize_title(b["title"] if isinstance(b, dict) else b.title)

    if not title_a or not title_b:
        return 0.0, "no_match"

    # Fast length-ratio pre-filter before calling RapidFuzz
    len_a, len_b = len(title_a), len(title_b)
    if min(len_a, len_b) / max(len_a, len_b) < 0.55:
        return 0.0, "no_match"

    title_sim = (
        max(
            fuzz.ratio(title_a, title_b),
            fuzz.token_sort_ratio(title_a, title_b),
        )
        / 100.0
    )
    if title_sim < 0.78:
        return 0.0, "no_match"

    year_a = a["year"] if isinstance(a, dict) else a.year
    year_b = b["year"] if isinstance(b, dict) else b.year
    if year_a is not None and year_b is not None:
        diff = abs(int(year_a) - int(year_b))
        if diff == 0:
            year_score = 1.0
        elif diff == 1:
            year_score = 0.70
        else:
            year_score = 0.0
    else:
        year_score = 0.85

    authors_a = a["authors"] if isinstance(a, dict) else a.authors
    authors_b = b["authors"] if isinstance(b, dict) else b.authors
    surname_a = extract_first_author_surname(authors_a)
    surname_b = extract_first_author_surname(authors_b)
    if surname_a and surname_b:
        author_score = fuzz.ratio(surname_a, surname_b) / 100.0
    else:
        author_score = 0.85

    composite = round(0.70 * title_sim + 0.15 * year_score + 0.15 * author_score, 4)
    if distinct_dois and composite >= 0.98:
        # Cap distinct-DOI records at 0.97 so they go to side-by-side manual inspection instead of blind auto-resolve
        composite = 0.97
    return min(1.0, composite), "fuzzy_metadata"


def article_completeness_score(rec: dict[str, Any]) -> tuple[float, str, str]:
    """
    Rank how rich an article record is so the best record survives deduplication.
    Higher first element wins; earlier created_at wins ties.
    """
    score = 0.0
    if rec.get("pdf_status") == PdfStatus.UPLOADED.value:
        score += 100.0
    abstract = str(rec.get("abstract") or "").strip()
    if len(abstract) >= 40:
        score += 40.0 + min(len(abstract) / 5000.0, 1.0)
    elif abstract:
        score += 10.0
    if rec.get("doi"):
        score += 25.0
    if rec.get("pmid"):
        score += 10.0
    if rec.get("arxiv_id"):
        score += 5.0
    if rec.get("keywords"):
        score += 10.0
    if rec.get("authors"):
        score += 10.0
    if rec.get("journal") and rec.get("year"):
        score += 5.0
    return score, str(rec.get("created_at") or ""), str(rec.get("id") or "")


def _pick_better_record(rec_a: dict[str, Any], rec_b: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    score_a, created_a, id_a = article_completeness_score(rec_a)
    score_b, created_b, id_b = article_completeness_score(rec_b)
    if score_a != score_b:
        return (rec_a, rec_b) if score_a > score_b else (rec_b, rec_a)
    if created_a != created_b:
        return (rec_a, rec_b) if created_a < created_b else (rec_b, rec_a)
    return (rec_a, rec_b) if id_a <= id_b else (rec_b, rec_a)


def merge_missing_metadata_into_survivor(
    conn: sqlite3.Connection,
    survivor: dict[str, Any],
    duplicate: dict[str, Any],
) -> None:
    """Enrich the surviving article with any missing fields present on the duplicate record."""
    updates: dict[str, Any] = {}
    scalar_fields = (
        "doi",
        "pmid",
        "arxiv_id",
        "year",
        "journal",
        "volume",
        "issue",
        "pages",
        "url",
        "language",
        "publication_type",
    )
    for field in scalar_fields:
        surv_val = survivor.get(field)
        dup_val = duplicate.get(field)
        if (surv_val is None or surv_val == "") and (dup_val is not None and dup_val != ""):
            updates[field] = dup_val
            survivor[field] = dup_val

    surv_abs = str(survivor.get("abstract") or "").strip()
    dup_abs = str(duplicate.get("abstract") or "").strip()
    if not surv_abs and dup_abs:
        updates["abstract"] = dup_abs
        survivor["abstract"] = dup_abs

    merged_keywords = deduplicate_clean_strings(
        [*(survivor.get("keywords") or []), *(duplicate.get("keywords") or [])]
    )
    if merged_keywords != (survivor.get("keywords") or []):
        updates["keywords"] = json_dumps(merged_keywords)
        survivor["keywords"] = merged_keywords

    merged_labels = deduplicate_clean_strings(
        [*(survivor.get("labels") or []), *(duplicate.get("labels") or [])]
    )
    if merged_labels != (survivor.get("labels") or []):
        updates["labels"] = json_dumps(merged_labels)
        survivor["labels"] = merged_labels

    if not survivor.get("authors") and duplicate.get("authors"):
        updates["authors"] = json_dumps(duplicate["authors"])
        survivor["authors"] = duplicate["authors"]

    if updates:
        assignments = ", ".join(f"{col} = ?" for col in updates)
        params = [*updates.values(), survivor["id"]]
        conn.execute(f"UPDATE articles SET {assignments} WHERE id = ?", params)


def row_to_article_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["authors"] = json_loads(row["authors"], default=[])
    data["keywords"] = json_loads(row["keywords"], default=[])
    data["labels"] = json_loads(row["labels"], default=[])
    return data


def row_to_article_record(row: sqlite3.Row) -> ArticleRecord:
    return ArticleRecord(
        id=row["id"],
        review_id=row["review_id"],
        batch_id=row["batch_id"],
        title=row["title"],
        normalized_title=row["normalized_title"],
        abstract=row["abstract"],
        authors=json_loads(row["authors"], default=[]),
        year=row["year"],
        journal=row["journal"],
        volume=row["volume"],
        issue=row["issue"],
        pages=row["pages"],
        doi=row["doi"],
        pmid=row["pmid"],
        arxiv_id=row["arxiv_id"],
        url=row["url"],
        language=row["language"],
        publication_type=row["publication_type"],
        keywords=json_loads(row["keywords"], default=[]),
        dedup_status=DedupStatus(row["dedup_status"]),
        duplicate_of_id=row["duplicate_of_id"],
        duplicate_similarity=row["duplicate_similarity"],
        ai_rating=row["ai_rating"],
        stage=ArticleStage(row["stage"]),
        consensus_tiab=ConsensusValue(row["consensus_tiab"]),
        consensus_fulltext=ConsensusValue(row["consensus_fulltext"]),
        consensus_exclusion_reason=row["consensus_exclusion_reason"],
        labels=json_loads(row["labels"], default=[]),
        pdf_status=PdfStatus(row["pdf_status"]),
        is_pilot=bool(row["is_pilot"]),
        record_status=row["record_status"] if "record_status" in row.keys() and row["record_status"] else "active",
        deleted_at=row["deleted_at"] if "deleted_at" in row.keys() else None,
        deleted_by=row["deleted_by"] if "deleted_by" in row.keys() else None,
        copied_from_review_id=row["copied_from_review_id"] if "copied_from_review_id" in row.keys() else None,
        copied_from_article_id=row["copied_from_article_id"] if "copied_from_article_id" in row.keys() else None,
        created_at=row["created_at"],
    )


def merge_article_provenance_into_survivor(
    conn: sqlite3.Connection,
    review_id: str,
    survivor_id: str,
    discarded_id: str,
) -> None:
    """Ensure the survivor article retains provenance links from all source batches of discarded duplicates."""
    now = utc_now_iso()
    for aid, orig_id in ((survivor_id, survivor_id), (discarded_id, discarded_id)):
        art_row = conn.execute(
            "SELECT batch_id, raw_payload, created_at FROM articles WHERE id = ? AND review_id = ?",
            (aid, review_id),
        ).fetchone()
        if art_row is not None and art_row["batch_id"]:
            conn.execute(
                """
                INSERT OR IGNORE INTO article_source_records (
                    id, review_id, article_id, batch_id, original_article_id,
                    source_status, raw_payload, created_at
                ) VALUES (?, ?, ?, ?, ?, 'active', ?, ?)
                """,
                (
                    new_id(),
                    review_id,
                    survivor_id,
                    art_row["batch_id"],
                    orig_id,
                    art_row["raw_payload"] or "{}",
                    art_row["created_at"] or now,
                ),
            )
    src_rows = conn.execute(
        """
        SELECT batch_id, original_article_id, source_status, raw_payload, created_at
        FROM article_source_records
        WHERE review_id = ? AND article_id = ?
        """,
        (review_id, discarded_id),
    ).fetchall()
    for sr in src_rows:
        conn.execute(
            """
            INSERT OR IGNORE INTO article_source_records (
                id, review_id, article_id, batch_id, original_article_id,
                source_status, raw_payload, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_id(),
                review_id,
                survivor_id,
                sr["batch_id"],
                sr["original_article_id"] or discarded_id,
                sr["source_status"] or "active",
                sr["raw_payload"] or "{}",
                sr["created_at"] or now,
            ),
        )


def _record_duplicate_history(
    conn: sqlite3.Connection,
    *,
    review_id: str,
    survivor_id: str,
    discarded_id: str,
    involved_ids: list[str],
    similarity: float | None,
    match_reason: str,
    user_id: str | None,
    action: str,
    snapshot: dict[str, Any] | None,
) -> None:
    """Append-only duplicate resolution history record."""
    import uuid as _uuid
    from datetime import UTC, datetime
    conn.execute(
        """
        INSERT INTO duplicate_resolution_history (
            id, review_id, survivor_id, discarded_id, involved_ids_json,
            similarity, match_reason, algorithm_version, user_id, timestamp,
            snapshot_json, action
        ) VALUES (?, ?, ?, ?, ?, ?, ?, '1.0', ?, ?, ?, ?)
        """,
        (
            _uuid.uuid4().hex,
            review_id,
            survivor_id,
            discarded_id,
            json_dumps(involved_ids),
            similarity,
            match_reason,
            user_id,
            datetime.now(UTC).isoformat(),
            json_dumps(snapshot or {}),
            action,
        ),
    )


def article_has_conflicting_customizations(
    conn: sqlite3.Connection,
    review_id: str,
    article_id: str,
) -> bool:
    """Return True if article has decisions, notes, labels, extractions, PDF, or customizations."""
    # screening decisions
    n = conn.execute(
        "SELECT COUNT(*) FROM screening_decisions WHERE article_id = ?", (article_id,)
    ).fetchone()[0]
    if int(n) > 0:
        return True
    # article-level labels
    row = conn.execute(
        "SELECT labels FROM articles WHERE id = ?", (article_id,)
    ).fetchone()
    if row and json_loads(row["labels"], default=[]):
        return True
    # PDF attached
    n = conn.execute(
        "SELECT COUNT(*) FROM article_pdfs WHERE article_id = ?", (article_id,)
    ).fetchone()[0]
    if int(n) > 0:
        return True
    # extractions
    n = conn.execute(
        "SELECT COUNT(*) FROM extractions WHERE article_id = ?", (article_id,)
    ).fetchone()[0]
    if int(n) > 0:
        return True
    # stage memberships
    n = conn.execute(
        "SELECT COUNT(*) FROM article_stage_memberships WHERE article_id = ? AND status = 'active'",
        (article_id,),
    ).fetchone()[0]
    if int(n) > 0:
        return True
    # decision notes inside screening_decisions already counted; check notes field
    n = conn.execute(
        "SELECT COUNT(*) FROM screening_decisions WHERE article_id = ? AND (notes != '' OR evidence_quote != '')",
        (article_id,),
    ).fetchone()[0]
    return int(n) > 0


def group_has_conflicting_customizations(
    conn: sqlite3.Connection,
    review_id: str,
    article_ids: list[str],
) -> bool:
    """Return True if ANY record in the duplicate group has conflicting customizations."""
    return any(
        article_has_conflicting_customizations(conn, review_id, aid)
        for aid in article_ids
    )


def has_reconciliation_conflict(
    conn: sqlite3.Connection,
    review_id: str,
    survivor_id: str,
    discarded_id: str,
    stage: str,
) -> bool:
    """Two records with diverging votes from same reviewer on same stage -> reconciliation conflict."""
    rows = conn.execute(
        """
        SELECT user_id, decision FROM screening_decisions
        WHERE article_id = ? AND stage = ? AND review_id = ?
        """,
        (survivor_id, stage, review_id),
    ).fetchall()
    survivor_votes = {str(r["user_id"]): str(r["decision"]) for r in rows}
    rows = conn.execute(
        """
        SELECT user_id, decision FROM screening_decisions
        WHERE article_id = ? AND stage = ? AND review_id = ?
        """,
        (discarded_id, stage, review_id),
    ).fetchall()
    for r in rows:
        uid = str(r["user_id"])
        if uid in survivor_votes and survivor_votes[uid] != str(r["decision"]):
            return True
    return False


def _blocking_key(rec: dict[str, Any]) -> tuple:
    """Blocking key for candidate generation to avoid O(n^2)."""
    doi = rec.get("doi") or ""
    pmid = rec.get("pmid") or ""
    arxiv = rec.get("arxiv_id") or ""
    year = rec.get("year") or ""
    title_tokens = sorted(set((rec.get("normalized_title") or "").split()))[:5]
    author = extract_first_author_surname(rec.get("authors") or [])
    return (doi, pmid, arxiv, str(year), tuple(title_tokens), author)


def execute_deduplication(
    db: Database,
    review_id: str,
    *,
    flag_threshold: float = 0.85,
    auto_resolve: bool = False,
    auto_resolve_threshold: float = 0.98,
    actor_user_id: str | None = None,
) -> DeduplicationReport:
    """
    Scan non-resolved articles in `review_id`, cluster duplicates, flag pending pairs,
    and (when `auto_resolve=True`) resolve exact/high-confidence duplicates automatically.
    """
    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM articles
            WHERE review_id = ?
              AND dedup_status != 'resolved_duplicate'
              AND COALESCE(record_status, 'active') = 'active'
            ORDER BY created_at ASC, id ASC
            """,
            (review_id,),
        ).fetchall()

        records = [row_to_article_dict(r) for r in rows]
        by_id = {r["id"]: r for r in records}
        n = len(records)

        # Reset previously unconfirmed pending flags before recomputing fresh best matches
        for rec in records:
            if rec["dedup_status"] == DedupStatus.PENDING_DUPLICATE.value:
                rec["dedup_status"] = DedupStatus.UNIQUE.value
                rec["duplicate_of_id"] = None
                rec["duplicate_similarity"] = None
                conn.execute(
                    """
                    UPDATE articles
                    SET dedup_status = 'unique', duplicate_of_id = NULL, duplicate_similarity = NULL
                    WHERE id = ?
                    """,
                    (rec["id"],),
                )

        # Collect candidate edges >= flag_threshold (skipping pairs where BOTH were marked not_duplicate)
        edges: list[tuple[float, str, str, str]] = []
        # Candidate pairs: use blocking for large corpora to avoid O(n^2)
        candidate_pairs: list[tuple[int, int]] = []
        if n <= 50:
            for i in range(n):
                for j in range(i + 1, n):
                    candidate_pairs.append((i, j))
        else:
            # Blocking by exact identifiers + year + author + title token
            blocks: dict[tuple, list[int]] = {}
            for i, rec in enumerate(records):
                # exact ID blocks
                if rec.get("doi"):
                    blocks.setdefault(("doi", rec["doi"]), []).append(i)
                if rec.get("pmid"):
                    blocks.setdefault(("pmid", rec["pmid"]), []).append(i)
                if rec.get("arxiv_id"):
                    blocks.setdefault(("arxiv", rec["arxiv_id"]), []).append(i)
                # fuzzy block: year + author + first title token
                year = rec.get("year") or ""
                author = extract_first_author_surname(rec.get("authors") or [])
                tokens = (rec.get("normalized_title") or "").split()
                first_tok = tokens[0] if tokens else ""
                blocks.setdefault(("fuzzy", str(year), author, first_tok), []).append(i)
            seen_pairs: set[tuple[int, int]] = set()
            for members in blocks.values():
                members.sort()
                for a in range(len(members)):
                    for b in range(a + 1, len(members)):
                        i, j = members[a], members[b]
                        if (i, j) not in seen_pairs:
                            seen_pairs.add((i, j))
                            candidate_pairs.append((i, j))
        for i, j in candidate_pairs:
            rec_a = records[i]
            rec_b = records[j]
            if (
                rec_a["dedup_status"] == DedupStatus.NOT_DUPLICATE.value
                and rec_b["dedup_status"] == DedupStatus.NOT_DUPLICATE.value
            ):
                continue
            sim, reason = compute_pair_similarity(rec_a, rec_b)
            if sim >= flag_threshold:
                edges.append((sim, reason, rec_a["id"], rec_b["id"]))

        # Sort highest confidence first
        edges.sort(key=lambda item: item[0], reverse=True)

        # Union-find to route transitive duplicates to a single canonical survivor
        parent: dict[str, str] = {r["id"]: r["id"] for r in records}

        def find_root(item_id: str) -> str:
            while parent[item_id] != item_id:
                parent[item_id] = parent[parent[item_id]]
                item_id = parent[item_id]
            return item_id

        auto_resolved_count = 0
        pending_count = 0

        for sim, reason, id_a, id_b in edges:
            root_a = find_root(id_a)
            root_b = find_root(id_b)
            if root_a == root_b:
                continue

            rec_root_a = by_id[root_a]
            rec_root_b = by_id[root_b]
            survivor, dup = _pick_better_record(rec_root_a, rec_root_b)

            # Never override a record explicitly marked not_duplicate by a human reviewer
            if dup["dedup_status"] == DedupStatus.NOT_DUPLICATE.value:
                continue

            # Antes de auto-resolver, verificar se qualquer registro do grupo
            # possui decisões, notas, labels, extrações, PDF, ou eventos de customização.
            # Se possuir, não fazer auto-merge silencioso; exigir revisão humana.
            group_members = [survivor["id"], dup["id"]]
            # include already-clustered members
            cluster_members = [rid for rid, root in parent.items() if find_root(rid) == survivor["id"]]
            group_members = sorted(set(group_members + cluster_members + [survivor["id"], dup["id"]]))
            group_has_customs = group_has_conflicting_customizations(
                conn, review_id, group_members
            )
            # reconciliation conflict: same reviewer diverging votes on same stage
            recon_conflict = any(
                has_reconciliation_conflict(conn, review_id, survivor["id"], member, stage)
                for stage in ("tiab", "fulltext")
                for member in group_members
                if member != survivor["id"]
            )

            is_auto = (
                auto_resolve
                and not group_has_customs
                and not recon_conflict
                and (
                    sim >= auto_resolve_threshold
                    or reason in ("exact_doi", "exact_pmid")
                )
            )
            parent[dup["id"]] = survivor["id"]

            if is_auto:
                merge_missing_metadata_into_survivor(conn, survivor, dup)
                merge_article_provenance_into_survivor(conn, review_id, survivor["id"], dup["id"])
                dup["dedup_status"] = DedupStatus.RESOLVED_DUPLICATE.value
                dup["duplicate_of_id"] = survivor["id"]
                dup["duplicate_similarity"] = sim
                # Preserve PDFs: never delete article_pdfs rows. Keep duplicate's PDFs accessible.
                conn.execute(
                    """
                    UPDATE articles
                    SET dedup_status = 'resolved_duplicate',
                        duplicate_of_id = ?,
                        duplicate_similarity = ?
                    WHERE id = ?
                    """,
                    (survivor["id"], sim, dup["id"]),
                )
                # duplicate_resolution_history (transactional, append-only)
                _record_duplicate_history(
                    conn,
                    review_id=review_id,
                    survivor_id=survivor["id"],
                    discarded_id=dup["id"],
                    involved_ids=group_members,
                    similarity=sim,
                    match_reason=reason,
                    user_id=actor_user_id,
                    action="auto_merge",
                    snapshot=dup,
                )
                auto_resolved_count += 1
            else:
                dup["dedup_status"] = DedupStatus.PENDING_DUPLICATE.value
                dup["duplicate_of_id"] = survivor["id"]
                dup["duplicate_similarity"] = sim
                conn.execute(
                    """
                    UPDATE articles
                    SET dedup_status = 'pending_duplicate',
                        duplicate_of_id = ?,
                        duplicate_similarity = ?
                    WHERE id = ?
                    """,
                    (survivor["id"], sim, dup["id"]),
                )
                pending_count += 1

        resolved_total = int(
            conn.execute(
                "SELECT COUNT(*) FROM articles WHERE review_id = ? AND dedup_status = 'resolved_duplicate' AND COALESCE(record_status, 'active') = 'active'",
                (review_id,),
            ).fetchone()[0]
        )
        unique_remaining = int(
            conn.execute(
                "SELECT COUNT(*) FROM articles WHERE review_id = ? AND dedup_status IN ('unique', 'not_duplicate') AND COALESCE(record_status, 'active') = 'active'",
                (review_id,),
            ).fetchone()[0]
        )

        db.record_audit(
            conn,
            action="dedup.executed",
            target_type="review",
            target_id=review_id,
            user_id=actor_user_id,
            review_id=review_id,
            details={
                "total_scanned": n,
                "auto_resolve": auto_resolve,
                "auto_resolved_count": auto_resolved_count,
                "pending_duplicates_count": pending_count,
            },
        )

    return DeduplicationReport(
        review_id=review_id,
        total_scanned=n,
        auto_resolved_count=auto_resolved_count,
        pending_duplicates_count=pending_count,
        unique_remaining_count=unique_remaining,
        resolved_total_in_review=resolved_total,
    )


def fetch_duplicate_pairs(db: Database, review_id: str) -> list[DuplicatePairItem]:
    """Return pending duplicate pairs ordered from highest to lowest similarity."""
    with db.connect() as conn:
        dup_rows = conn.execute(
            """
            SELECT * FROM articles
            WHERE review_id = ?
              AND dedup_status = 'pending_duplicate'
              AND duplicate_of_id IS NOT NULL
              AND COALESCE(record_status, 'active') = 'active'
            ORDER BY duplicate_similarity DESC, created_at ASC
            """,
            (review_id,),
        ).fetchall()

        pairs: list[DuplicatePairItem] = []
        for dup_row in dup_rows:
            surv_row = conn.execute(
                "SELECT * FROM articles WHERE id = ?",
                (dup_row["duplicate_of_id"],),
            ).fetchone()
            if surv_row is None:
                continue
            dup_rec = row_to_article_record(dup_row)
            surv_rec = row_to_article_record(surv_row)
            sim, reason = compute_pair_similarity(dup_rec, surv_rec)
            effective_sim = (
                float(dup_row["duplicate_similarity"])
                if dup_row["duplicate_similarity"] is not None
                else sim
            )
            pairs.append(
                DuplicatePairItem(
                    duplicate=dup_rec,
                    survivor=surv_rec,
                    similarity=round(effective_sim, 4),
                    similarity_pct=round(effective_sim * 100.0, 1),
                    match_reason=reason,
                )
            )
    return pairs
