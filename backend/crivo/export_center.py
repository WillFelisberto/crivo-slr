"""Scientific Export Center, Screening Report, Full Audit Trail & Reproducibility ZIP (Subtask 25)."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
import zipfile
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from crivo.db import json_loads, utc_now_iso
from crivo.dedup import row_to_article_record
from crivo.extraction import render_extraction_matrix_export
from crivo.models import ArticleRecord, ArticleStage, ScreeningStage
from crivo.parsers import (
    export_bibtex,
    export_csv,
    export_enw,
    export_ris,
    sanitize_csv_cell,
)
from crivo.risk_of_bias import export_rob_assessments

ExportScope = Literal["all", "filtered", "selected", "duplicates_removed", "stage"]
ExportDecisionMode = Literal["consensus_only", "individual"]

ALL_SELECTABLE_FIELDS: tuple[str, ...] = (
    "title",
    "authors",
    "year",
    "journal",
    "doi",
    "abstract",
    "source",
    "decisions",
    "labels",
    "reasons",
    "notes",
    "pdf_status",
    "extraction",
    "risk_of_bias",
    "history",
)


class ExportCenterRequest(BaseModel):
    scope: ExportScope = "all"
    stage: ArticleStage | ScreeningStage | None = None
    article_ids: list[str] | None = None
    search: str = ""
    decision_mode: ExportDecisionMode = "individual"
    fields: list[str] = Field(default_factory=lambda: list(ALL_SELECTABLE_FIELDS))


class ExportScopePreview(BaseModel):
    model_config = ConfigDict(frozen=True)

    review_id: str
    scope: ExportScope
    blind_mode_active: bool
    total_articles: int
    deleted_duplicates_count: int
    screening_rows_count: int
    extraction_count: int
    rob_count: int
    audit_count: int


def _resolve_scoped_articles(
    conn: sqlite3.Connection,
    *,
    review_id: str,
    req: ExportCenterRequest,
) -> list[ArticleRecord]:
    params: list[Any] = [review_id]
    clauses: list[str] = ["review_id = ?", "record_status = 'active'"]

    if req.scope == "duplicates_removed":
        clauses.append("dedup_status = 'resolved_duplicate'")
    else:
        clauses.append("dedup_status != 'resolved_duplicate'")

    if req.scope == "stage" and req.stage is not None:
        st_val = req.stage.value if hasattr(req.stage, "value") else str(req.stage)
        if st_val == "tiab":
            clauses.append("stage IN ('screening', 'fulltext', 'included', 'excluded')")
        elif st_val in {"screening", "fulltext", "included", "excluded"}:
            clauses.append("stage = ?")
            params.append(st_val)

    if req.scope == "selected":
        ids = [i.strip() for i in (req.article_ids or []) if i.strip()]
        if not ids:
            return []
        placeholders = ",".join("?" for _ in ids)
        clauses.append(f"id IN ({placeholders})")
        params.extend(ids)

    if req.scope == "filtered" and req.search.strip():
        like = f"%{req.search.strip()}%"
        clauses.append("(title LIKE ? OR abstract LIKE ? OR journal LIKE ? OR doi LIKE ?)")
        params.extend([like, like, like, like])

    where_sql = " AND ".join(clauses)
    rows = conn.execute(
        f"SELECT * FROM articles WHERE {where_sql} ORDER BY created_at ASC, id ASC",
        tuple(params),
    ).fetchall()
    return [row_to_article_record(r) for r in rows]


def _article_source_map(conn: sqlite3.Connection, review_id: str) -> dict[str, str]:
    rows = conn.execute(
        """
        SELECT asr.article_id, sb.source_name
        FROM article_source_records asr
        JOIN search_batches sb ON sb.id = asr.batch_id
        WHERE asr.review_id = ? AND asr.source_status = 'active'
        ORDER BY sb.created_at ASC
        """,
        (review_id,),
    ).fetchall()
    mapping: dict[str, list[str]] = {}
    for r in rows:
        mapping.setdefault(str(r["article_id"]), []).append(str(r["source_name"]))
    return {k: "; ".join(dict.fromkeys(v)) for k, v in mapping.items()}


def _article_pdf_status_map(conn: sqlite3.Connection, review_id: str) -> dict[str, str]:
    rows = conn.execute(
        """
        SELECT article_id, COUNT(*) AS cnt
        FROM article_attachments
        WHERE review_id = ? AND status = 'active'
        GROUP BY article_id
        """,
        (review_id,),
    ).fetchall()
    att_map = {str(r["article_id"]): int(r["cnt"]) for r in rows}
    legacy_rows = conn.execute(
        """
        SELECT ap.article_id
        FROM article_pdfs ap
        JOIN articles a ON a.id = ap.article_id
        WHERE a.review_id = ?
        """,
        (review_id,),
    ).fetchall()
    for r in legacy_rows:
        aid = str(r["article_id"])
        att_map[aid] = max(att_map.get(aid, 0), 1)
    return {aid: ("attached" if cnt > 0 else "missing") for aid, cnt in att_map.items()}


def preview_export_scope(
    conn: sqlite3.Connection,
    *,
    review_id: str,
    requester_id: str,
    blind_mode: bool,
    req: ExportCenterRequest,
) -> ExportScopePreview:
    articles = _resolve_scoped_articles(conn, review_id=review_id, req=req)
    art_ids = [a.id for a in articles]

    dup_count = int(
        conn.execute(
            """
            SELECT COUNT(*) FROM articles
            WHERE review_id = ? AND record_status = 'active' AND dedup_status = 'resolved_duplicate'
            """,
            (review_id,),
        ).fetchone()[0]
    )

    screening_count = 0
    ext_count = 0
    rob_count = 0
    if art_ids:
        placeholders = ",".join("?" for _ in art_ids)
        if blind_mode:
            screening_count = int(
                conn.execute(
                    f"""
                    SELECT COUNT(*) FROM screening_decisions
                    WHERE review_id = ? AND user_id = ? AND article_id IN ({placeholders})
                    """,
                    (review_id, requester_id, *art_ids),
                ).fetchone()[0]
            )
            ext_count = int(
                conn.execute(
                    f"""
                    SELECT COUNT(*) FROM extractions
                    WHERE review_id = ? AND user_id = ? AND is_consensus = 0 AND article_id IN ({placeholders})
                    """,
                    (review_id, requester_id, *art_ids),
                ).fetchone()[0]
            )
            rob_count = int(
                conn.execute(
                    f"""
                    SELECT COUNT(*) FROM rob_assessments
                    WHERE review_id = ? AND assessor_id = ? AND is_consensus = 0 AND article_id IN ({placeholders})
                    """,
                    (review_id, requester_id, *art_ids),
                ).fetchone()[0]
            )
        else:
            screening_count = int(
                conn.execute(
                    f"""
                    SELECT COUNT(*) FROM screening_decisions
                    WHERE review_id = ? AND article_id IN ({placeholders})
                    """,
                    (review_id, *art_ids),
                ).fetchone()[0]
            )
            ext_count = int(
                conn.execute(
                    f"""
                    SELECT COUNT(*) FROM extractions
                    WHERE review_id = ? AND article_id IN ({placeholders})
                    """,
                    (review_id, *art_ids),
                ).fetchone()[0]
            )
            rob_count = int(
                conn.execute(
                    f"""
                    SELECT COUNT(*) FROM rob_assessments
                    WHERE review_id = ? AND article_id IN ({placeholders})
                    """,
                    (review_id, *art_ids),
                ).fetchone()[0]
            )

    audit_count = int(
        conn.execute("SELECT COUNT(*) FROM audit_log WHERE review_id = ?", (review_id,)).fetchone()[0]
    )
    return ExportScopePreview(
        review_id=review_id,
        scope=req.scope,
        blind_mode_active=blind_mode,
        total_articles=len(articles),
        deleted_duplicates_count=dup_count,
        screening_rows_count=screening_count,
        extraction_count=ext_count,
        rob_count=rob_count,
        audit_count=audit_count,
    )


def export_filtered_references(
    conn: sqlite3.Connection,
    *,
    review_id: str,
    fmt: Literal["ris", "bib", "enw", "csv"],
    req: ExportCenterRequest,
) -> str:
    articles = _resolve_scoped_articles(conn, review_id=review_id, req=req)
    if fmt == "ris":
        return export_ris(articles)
    if fmt == "bib":
        return export_bibtex(articles)
    if fmt == "enw":
        return export_enw(articles)
    return export_csv(articles)


def export_screening_report_csv(
    conn: sqlite3.Connection,
    *,
    review_id: str,
    requester_id: str,
    blind_mode: bool,
    req: ExportCenterRequest,
) -> str:
    """Export one-row-per-article/reviewer/stage Screening Report CSV (Blind Mode enforced)."""
    articles = _resolve_scoped_articles(conn, review_id=review_id, req=req)
    art_map = {a.id: a for a in articles}
    source_map = _article_source_map(conn, review_id)
    pdf_map = _article_pdf_status_map(conn, review_id)

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "article_id",
            "title",
            "doi",
            "year",
            "source_batches",
            "stage",
            "reviewer_username",
            "reviewer_role",
            "decision",
            "exclusion_reason",
            "labels",
            "notes",
            "evidence_quote",
            "evidence_page",
            "decided_at",
            "consensus_decision",
            "pdf_status",
        ]
    )

    if not articles:
        return buf.getvalue()

    art_ids = list(art_map.keys())
    placeholders = ",".join("?" for _ in art_ids)

    if req.decision_mode == "consensus_only" and not blind_mode:
        for art in articles:
            for st_name, cons_val in (
                ("tiab", art.consensus_tiab.value),
                ("fulltext", art.consensus_fulltext.value),
            ):
                writer.writerow(
                    [
                        sanitize_csv_cell(v)
                        for v in (
                            art.id,
                            art.title,
                            art.doi or "",
                            art.year if art.year is not None else "",
                            source_map.get(art.id, ""),
                            st_name,
                            "consensus",
                            "consensus",
                            cons_val,
                            art.consensus_exclusion_reason or "",
                            "; ".join(art.labels),
                            "",
                            "",
                            "",
                            art.created_at,
                            cons_val,
                            pdf_map.get(art.id, "missing"),
                        )
                    ]
                )
        return buf.getvalue()

    # Individual decisions (strictly filtered to requester_id when blind_mode == True)
    params: list[Any] = [review_id, *art_ids]
    user_clause = ""
    if blind_mode:
        user_clause = "AND sd.user_id = ?"
        params.append(requester_id)

    dec_rows = conn.execute(
        f"""
        SELECT sd.*, u.username AS reviewer_username,
               COALESCE(rm.role, 'member') AS reviewer_role
        FROM screening_decisions sd
        JOIN users u ON u.id = sd.user_id
        LEFT JOIN review_members rm ON rm.review_id = sd.review_id AND rm.user_id = sd.user_id
        WHERE sd.review_id = ? AND sd.article_id IN ({placeholders}) {user_clause}
        ORDER BY sd.article_id ASC, sd.stage ASC, sd.updated_at ASC
        """,
        tuple(params),
    ).fetchall()

    for r in dec_rows:
        art = art_map.get(str(r["article_id"]))
        if not art:
            continue
        labels_list = json_loads(r["labels"], []) or []
        cons_val = (
            ""
            if blind_mode
            else (
                art.consensus_tiab.value
                if r["stage"] == "tiab"
                else art.consensus_fulltext.value
            )
        )
        writer.writerow(
            [
                sanitize_csv_cell(v)
                for v in (
                    art.id,
                    art.title,
                    art.doi or "",
                    art.year if art.year is not None else "",
                    source_map.get(art.id, ""),
                    r["stage"],
                    r["reviewer_username"],
                    r["reviewer_role"],
                    r["decision"],
                    r["exclusion_reason"] or "",
                    "; ".join(str(x) for x in labels_list),
                    r["notes"] or "",
                    r["evidence_quote"] or "",
                    r["evidence_page"] if r["evidence_page"] is not None else "",
                    r["updated_at"],
                    cons_val,
                    pdf_map.get(art.id, "missing"),
                )
            ]
        )

    return buf.getvalue()


def export_deleted_duplicates_csv(
    conn: sqlite3.Connection,
    *,
    review_id: str,
) -> str:
    """Export resolved/discarded duplicates along with original metadata and resolution history."""
    rows = conn.execute(
        """
        SELECT a.id AS discarded_id, a.title, a.doi, a.authors, a.year, a.journal,
               a.duplicate_of_id AS survivor_id, a.raw_payload,
               drh.match_reason, drh.similarity, drh.timestamp AS resolved_at,
               u.username AS resolved_by_username
        FROM articles a
        LEFT JOIN duplicate_resolution_history drh
          ON drh.review_id = a.review_id AND drh.discarded_id = a.id
        LEFT JOIN users u ON u.id = drh.user_id
        WHERE a.review_id = ? AND a.dedup_status = 'resolved_duplicate'
        ORDER BY drh.timestamp DESC, a.title ASC
        """,
        (review_id,),
    ).fetchall()

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "discarded_article_id",
            "survivor_article_id",
            "original_title",
            "original_doi",
            "original_authors",
            "original_year",
            "original_journal",
            "match_reason",
            "similarity_score",
            "resolved_by",
            "resolved_at",
            "raw_payload_json",
        ]
    )
    for r in rows:
        authors = json_loads(r["authors"], []) or []
        writer.writerow(
            [
                sanitize_csv_cell(v)
                for v in (
                    r["discarded_id"],
                    r["survivor_id"] or "",
                    r["title"],
                    r["doi"] or "",
                    "; ".join(str(a) for a in authors),
                    r["year"] if r["year"] is not None else "",
                    r["journal"] or "",
                    r["match_reason"] or "",
                    r["similarity"] if r["similarity"] is not None else "",
                    r["resolved_by_username"] or "",
                    r["resolved_at"] or "",
                    r["raw_payload"] or "{}",
                )
            ]
        )
    return buf.getvalue()


def export_full_audit_log(
    conn: sqlite3.Connection,
    *,
    review_id: str,
    requester_id: str,
    blind_mode: bool,
    fmt: Literal["csv", "json"] = "json",
) -> str:
    """Export complete audit trail (without 100-entry limit) + dedup & screening history."""
    audit_rows = conn.execute(
        """
        SELECT al.*, u.username AS actor_username
        FROM audit_log al
        LEFT JOIN users u ON u.id = al.user_id
        WHERE al.review_id = ?
        ORDER BY al.created_at ASC, al.id ASC
        """,
        (review_id,),
    ).fetchall()

    audit_entries = []
    for r in audit_rows:
        details = json_loads(r["details_json"], {}) or {}
        if blind_mode and r["user_id"] and r["user_id"] != requester_id and str(r["action"]).startswith(("screening.", "extraction.", "rob.")):
            # Redact peer-specific voting/assessment details while Blind Mode is active
            details = {"redacted_by_blind_mode": True}
        audit_entries.append(
            {
                "id": r["id"],
                "action": r["action"],
                "target_type": r["target_type"],
                "target_id": r["target_id"],
                "actor_username": r["actor_username"] if not (blind_mode and r["user_id"] != requester_id) else "blinded_reviewer",
                "details": details,
                "created_at": r["created_at"],
            }
        )

    dup_rows = conn.execute(
        """
        SELECT drh.*, u.username AS resolved_by_username
        FROM duplicate_resolution_history drh
        LEFT JOIN users u ON u.id = drh.user_id
        WHERE drh.review_id = ?
        ORDER BY drh.timestamp ASC
        """,
        (review_id,),
    ).fetchall()
    dup_history = [dict(r) for r in dup_rows]

    if fmt == "json":
        return json.dumps(
            {
                "review_id": review_id,
                "blind_mode_active": blind_mode,
                "exported_at": utc_now_iso(),
                "audit_entries": audit_entries,
                "duplicate_resolution_history": dup_history,
            },
            ensure_ascii=False,
            indent=2,
        )

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["id", "created_at", "action", "target_type", "target_id", "actor_username", "details_json"])
    for e in audit_entries:
        writer.writerow(
            [
                sanitize_csv_cell(v)
                for v in (
                    e["id"],
                    e["created_at"],
                    e["action"],
                    e["target_type"],
                    e["target_id"],
                    e["actor_username"] or "",
                    json.dumps(e["details"], ensure_ascii=False),
                )
            ]
        )
    return buf.getvalue()


def export_scientific_zip_bytes(
    db: Any,
    *,
    review_id: str,
    requester_id: str,
    blind_mode: bool,
    req: ExportCenterRequest,
) -> bytes:
    """Build self-contained scientific audit & reproducibility ZIP archive."""
    with db.connect() as conn:
        articles = _resolve_scoped_articles(conn, review_id=review_id, req=req)
        preview = preview_export_scope(
            conn,
            review_id=review_id,
            requester_id=requester_id,
            blind_mode=blind_mode,
            req=req,
        )
        screening_csv = export_screening_report_csv(
            conn,
            review_id=review_id,
            requester_id=requester_id,
            blind_mode=blind_mode,
            req=req,
        )
        dups_csv = export_deleted_duplicates_csv(conn, review_id=review_id)
        rob_csv = export_rob_assessments(
            conn,
            review_id=review_id,
            requester_id=requester_id,
            blind_mode=blind_mode,
            fmt="csv",
            consensus_only=(req.decision_mode == "consensus_only" and not blind_mode),
        ).content
        audit_json = export_full_audit_log(
            conn,
            review_id=review_id,
            requester_id=requester_id,
            blind_mode=blind_mode,
            fmt="json",
        )
        audit_csv = export_full_audit_log(
            conn,
            review_id=review_id,
            requester_id=requester_id,
            blind_mode=blind_mode,
            fmt="csv",
        )

    ris_text = export_ris(articles)
    bib_text = export_bibtex(articles)
    enw_text = export_enw(articles)
    csv_text = export_csv(articles)
    extraction_csv = render_extraction_matrix_export(
        db,
        review_id=review_id,
        caller_user_id=requester_id,
        blind_mode=blind_mode,
        export_format="csv",
        consensus_only=(req.decision_mode == "consensus_only" and not blind_mode),
    )

    manifest = {
        "review_id": review_id,
        "exported_at": utc_now_iso(),
        "scope": req.scope,
        "decision_mode": req.decision_mode,
        "blind_mode_active": blind_mode,
        "counts": preview.model_dump(),
        "files": [
            "references.ris",
            "references.bib",
            "references.enw",
            "references.csv",
            "screening_report.csv",
            "deleted_duplicates.csv",
            "extraction_matrix.csv",
            "risk_of_bias.csv",
            "audit_log.json",
            "audit_log.csv",
            "README.md",
        ],
    }

    readme = (
        f"# Crivo Scientific Export Package ({review_id})\n\n"
        f"- **Exported at (UTC):** {manifest['exported_at']}\n"
        f"- **Scope:** {req.scope}\n"
        f"- **Blind Mode Active:** {blind_mode}\n"
        f"- **Articles in Scope:** {preview.total_articles}\n\n"
        "## Included Files\n"
        "- `references.ris` / `references.bib` / `references.enw` / `references.csv`: Bibliographic records with publication types.\n"
        "- `screening_report.csv`: Per-article/reviewer/stage decisions, exclusion reasons, labels, notes, quotes, and timestamps.\n"
        "- `deleted_duplicates.csv`: Discarded duplicate records with match method, similarity score, and raw metadata.\n"
        "- `extraction_matrix.csv`: Structured data extraction matrix.\n"
        "- `risk_of_bias.csv`: Independent RoB assessments with instrument version, judgments, justifications, and evidence.\n"
        "- `audit_log.json` / `audit_log.csv`: Complete append-only audit trail.\n"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("references.ris", ris_text)
        zf.writestr("references.bib", bib_text)
        zf.writestr("references.enw", enw_text)
        zf.writestr("references.csv", csv_text)
        zf.writestr("screening_report.csv", screening_csv)
        zf.writestr("deleted_duplicates.csv", dups_csv)
        zf.writestr("extraction_matrix.csv", extraction_csv)
        zf.writestr("risk_of_bias.csv", rob_csv)
        zf.writestr("audit_log.json", audit_json)
        zf.writestr("audit_log.csv", audit_csv)
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        zf.writestr("README.md", readme)
    return buf.getvalue()
