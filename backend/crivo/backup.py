"""Portable Review Backup & Restore (`.crivo.json` and `.zip` with PDF binaries)."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any
import zipfile

from crivo.auth import AuthService, NotFoundError, ValidationError
from crivo.config import CrivoSettings
from crivo.db import Database, json_dumps, json_loads, new_id, utc_now_iso
from crivo.models import ReviewBackupSummary, ReviewRole

BACKUP_FORMAT_VERSION = 1


def export_review_backup_payload(
    db: Database,
    review_id: str,
    *,
    include_pdfs: bool = True,
) -> tuple[dict[str, Any], list[tuple[str, Path]]]:
    """
    Serialize an entire review (metadata, protocol, extraction_schema, search_batches,
    articles, screening_decisions, extractions, article_pdfs metadata, audit_log) into a
    portable JSON-serializable dict plus `(archive_rel_path, disk_path)` pairs for `.zip` bundling.
    """
    with db.connect() as conn:
        rev_row = conn.execute(
            "SELECT * FROM reviews WHERE id = ?", (review_id,)
        ).fetchone()
        if rev_row is None:
            raise NotFoundError(f"Review '{review_id}' not found.")

        member_rows = conn.execute(
            """
            SELECT rm.role, rm.added_at, u.id AS user_id, u.username, u.email, u.display_name, u.is_system_agent
            FROM review_members rm
            JOIN users u ON u.id = rm.user_id
            WHERE rm.review_id = ?
            """,
            (review_id,),
        ).fetchall()

        batch_rows = conn.execute(
            "SELECT * FROM search_batches WHERE review_id = ? ORDER BY created_at ASC",
            (review_id,),
        ).fetchall()
        article_rows = conn.execute(
            "SELECT * FROM articles WHERE review_id = ? ORDER BY created_at ASC",
            (review_id,),
        ).fetchall()
        decision_rows = conn.execute(
            "SELECT * FROM screening_decisions WHERE review_id = ? ORDER BY updated_at ASC",
            (review_id,),
        ).fetchall()
        schema_row = conn.execute(
            "SELECT * FROM extraction_schemas WHERE review_id = ?",
            (review_id,),
        ).fetchone()
        extraction_rows = conn.execute(
            "SELECT * FROM extractions WHERE review_id = ? ORDER BY updated_at ASC",
            (review_id,),
        ).fetchall()
        pdf_rows = conn.execute(
            """
            SELECT ap.*
            FROM article_pdfs ap
            JOIN articles a ON a.id = ap.article_id
            WHERE a.review_id = ?
            """,
            (review_id,),
        ).fetchall()
        audit_rows = conn.execute(
            "SELECT * FROM audit_log WHERE review_id = ? ORDER BY created_at ASC",
            (review_id,),
        ).fetchall()

    pdf_files_to_bundle: list[tuple[str, Path]] = []
    pdf_entries: list[dict[str, Any]] = []
    for pr in pdf_rows:
        p_dict = dict(pr)
        disk_path = Path(str(pr["file_path"]))
        rel_name = f"pdfs/{pr['article_id']}.pdf"
        p_dict["archive_path"] = rel_name
        p_dict["extracted_pages_json"] = json_loads(pr["extracted_pages_json"], default=[])
        pdf_entries.append(p_dict)
        if include_pdfs and disk_path.is_file():
            pdf_files_to_bundle.append((rel_name, disk_path))

    review_dict = dict(rev_row)
    for json_col in (
        "framework_data",
        "research_questions",
        "inclusion_criteria",
        "exclusion_criteria",
        "exclusion_reasons",
        "labels_catalog",
        "keywords_include",
        "keywords_exclude",
    ):
        review_dict[json_col] = json_loads(review_dict[json_col], default=[])
    review_dict["blind_mode"] = bool(review_dict["blind_mode"])

    articles_out: list[dict[str, Any]] = []
    for ar in article_rows:
        ad = dict(ar)
        ad["authors"] = json_loads(ad["authors"], default=[])
        ad["keywords"] = json_loads(ad["keywords"], default=[])
        ad["labels"] = json_loads(ad["labels"], default=[])
        ad["raw_payload"] = json_loads(ad["raw_payload"], default={})
        ad["is_pilot"] = bool(ad["is_pilot"])
        articles_out.append(ad)

    decisions_out: list[dict[str, Any]] = []
    for dr in decision_rows:
        dd = dict(dr)
        dd["criteria_checks"] = json_loads(dd["criteria_checks"], default={})
        dd["labels"] = json_loads(dd["labels"], default=[])
        decisions_out.append(dd)

    extractions_out: list[dict[str, Any]] = []
    for er in extraction_rows:
        ed = dict(er)
        ed["values_json"] = json_loads(ed["values_json"], default={})
        ed["is_consensus"] = bool(ed["is_consensus"])
        extractions_out.append(ed)

    schema_out: dict[str, Any] | None = None
    if schema_row is not None:
        schema_out = dict(schema_row)
        schema_out["fields_json"] = json_loads(schema_out["fields_json"], default=[])

    payload: dict[str, Any] = {
        "crivo_backup_version": BACKUP_FORMAT_VERSION,
        "exported_at": utc_now_iso(),
        "review": review_dict,
        "members": [dict(mr) for mr in member_rows],
        "search_batches": [dict(br) for br in batch_rows],
        "articles": articles_out,
        "screening_decisions": decisions_out,
        "extraction_schema": schema_out,
        "extractions": extractions_out,
        "article_pdfs": pdf_entries,
        "audit_log": [
            {
                **dict(al),
                "details_json": json_loads(al["details_json"], default={}),
            }
            for al in audit_rows
        ],
    }
    return payload, pdf_files_to_bundle


def export_review_backup_json(db: Database, review_id: str) -> str:
    payload, _ = export_review_backup_payload(db, review_id, include_pdfs=False)
    return json.dumps(payload, ensure_ascii=False, indent=2)


def export_review_backup_zip(db: Database, review_id: str) -> bytes:
    payload, pdf_files = export_review_backup_payload(db, review_id, include_pdfs=True)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("review.crivo.json", json.dumps(payload, ensure_ascii=False, indent=2))
        for rel_path, disk_path in pdf_files:
            zf.write(disk_path, arcname=rel_path)
    return buf.getvalue()


def restore_review_backup_bytes(
    db: Database,
    settings: CrivoSettings,
    auth: AuthService,
    *,
    caller_user_id: str,
    raw_bytes: bytes,
    title_override: str | None = None,
) -> ReviewBackupSummary:
    """
    Restore a review from either a `.crivo.json` UTF-8 payload or a `.zip` archive
    (with embedded PDFs). Assigns `caller_user_id` as Owner and remaps all UUIDs cleanly.
    """
    pdf_blobs: dict[str, bytes] = {}
    if raw_bytes[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(raw_bytes), mode="r") as zf:
                if "review.crivo.json" not in zf.namelist():
                    raise ValidationError("Backup ZIP is missing 'review.crivo.json'.")
                payload = json.loads(zf.read("review.crivo.json").decode("utf-8"))
                for name in zf.namelist():
                    if name.startswith("pdfs/") and name.endswith(".pdf"):
                        pdf_blobs[name] = zf.read(name)
        except (zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValidationError(f"Invalid backup ZIP archive: {exc}") from exc
    else:
        try:
            payload = json.loads(raw_bytes.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValidationError(f"Invalid .crivo.json backup file: {exc}") from exc

    if not isinstance(payload, dict) or "review" not in payload:
        raise ValidationError("Unrecognized Crivo backup structure.")

    rev_data = payload["review"]
    new_review_id = new_id()
    now = utc_now_iso()
    title = (title_override or str(rev_data.get("title") or "Restored Review")).strip()

    # Map old user IDs -> existing local users (or fallback to caller_user_id)
    agent = auth.get_system_agent()
    user_id_map: dict[str, str] = {}
    with db.connect() as conn:
        existing_users = conn.execute("SELECT id, username, email, is_system_agent FROM users").fetchall()
        by_username = {str(u["username"]).casefold(): str(u["id"]) for u in existing_users}
        by_email = {str(u["email"]).casefold(): str(u["id"]) for u in existing_users}

        for m in payload.get("members") or []:
            old_uid = str(m.get("user_id") or "")
            if not old_uid:
                continue
            if m.get("is_system_agent"):
                user_id_map[old_uid] = agent.id
                continue
            uname = str(m.get("username") or "").casefold()
            uemail = str(m.get("email") or "").casefold()
            if uname in by_username:
                user_id_map[old_uid] = by_username[uname]
            elif uemail in by_email:
                user_id_map[old_uid] = by_email[uemail]
            else:
                user_id_map[old_uid] = caller_user_id

        conn.execute(
            """
            INSERT INTO reviews (
                id, title, description, framework, framework_data,
                research_questions, inclusion_criteria, exclusion_criteria,
                exclusion_reasons, labels_catalog, keywords_include, keywords_exclude,
                blind_mode, required_reviewers, created_by, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_review_id,
                title,
                str(rev_data.get("description") or ""),
                str(rev_data.get("framework") or "PICO"),
                json_dumps(rev_data.get("framework_data") or {}),
                json_dumps(rev_data.get("research_questions") or []),
                json_dumps(rev_data.get("inclusion_criteria") or []),
                json_dumps(rev_data.get("exclusion_criteria") or []),
                json_dumps(rev_data.get("exclusion_reasons") or []),
                json_dumps(rev_data.get("labels_catalog") or []),
                json_dumps(rev_data.get("keywords_include") or []),
                json_dumps(rev_data.get("keywords_exclude") or []),
                1 if rev_data.get("blind_mode", True) else 0,
                int(rev_data.get("required_reviewers") or 2),
                caller_user_id,
                now,
                now,
            ),
        )

        # Ensure caller is Owner + restore mapped members
        conn.execute(
            "INSERT INTO review_members (review_id, user_id, role, added_at) VALUES (?, ?, ?, ?)",
            (new_review_id, caller_user_id, ReviewRole.OWNER.value, now),
        )
        added_members: set[str] = {caller_user_id}
        for m in payload.get("members") or []:
            mapped_uid = user_id_map.get(str(m.get("user_id") or ""))
            if mapped_uid and mapped_uid not in added_members:
                role = str(m.get("role") or ReviewRole.REVIEWER.value)
                if mapped_uid == agent.id and role == ReviewRole.OWNER.value:
                    role = ReviewRole.REVIEWER.value
                conn.execute(
                    "INSERT INTO review_members (review_id, user_id, role, added_at) VALUES (?, ?, ?, ?)",
                    (new_review_id, mapped_uid, role, now),
                )
                added_members.add(mapped_uid)

        batch_id_map: dict[str, str] = {}
        for b in payload.get("search_batches") or []:
            old_bid = str(b["id"])
            new_bid = new_id()
            batch_id_map[old_bid] = new_bid
            conn.execute(
                """
                INSERT INTO search_batches (
                    id, review_id, source_name, source_type, search_query,
                    filename, file_format, records_imported, created_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_bid,
                    new_review_id,
                    str(b.get("source_name") or "Restored"),
                    str(b.get("source_type") or "database"),
                    str(b.get("search_query") or ""),
                    str(b.get("filename") or ""),
                    str(b.get("file_format") or "mcp"),
                    int(b.get("records_imported") or 0),
                    user_id_map.get(str(b.get("created_by") or ""), caller_user_id),
                    str(b.get("created_at") or now),
                ),
            )

        article_id_map: dict[str, str] = {}
        articles_list = payload.get("articles") or []
        for a in articles_list:
            old_aid = str(a["id"])
            new_aid = new_id()
            article_id_map[old_aid] = new_aid
            mapped_batch = batch_id_map.get(str(a.get("batch_id") or ""))
            conn.execute(
                """
                INSERT INTO articles (
                    id, review_id, batch_id, title, normalized_title, abstract,
                    authors, year, journal, volume, issue, pages,
                    doi, pmid, arxiv_id, url, language, publication_type,
                    keywords, raw_payload, dedup_status, duplicate_of_id,
                    duplicate_similarity, ai_rating, stage, consensus_tiab,
                    consensus_fulltext, consensus_exclusion_reason, labels,
                    pdf_status, is_pilot, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_aid,
                    new_review_id,
                    mapped_batch,
                    str(a.get("title") or ""),
                    str(a.get("normalized_title") or ""),
                    str(a.get("abstract") or ""),
                    json_dumps(a.get("authors") or []),
                    a.get("year"),
                    str(a.get("journal") or ""),
                    str(a.get("volume") or ""),
                    str(a.get("issue") or ""),
                    str(a.get("pages") or ""),
                    a.get("doi"),
                    a.get("pmid"),
                    a.get("arxiv_id"),
                    str(a.get("url") or ""),
                    str(a.get("language") or ""),
                    str(a.get("publication_type") or ""),
                    json_dumps(a.get("keywords") or []),
                    json_dumps(a.get("raw_payload") or {}),
                    str(a.get("dedup_status") or "unique"),
                    a.get("duplicate_similarity"),
                    a.get("ai_rating"),
                    str(a.get("stage") or "screening"),
                    str(a.get("consensus_tiab") or "undecided"),
                    str(a.get("consensus_fulltext") or "undecided"),
                    a.get("consensus_exclusion_reason"),
                    json_dumps(a.get("labels") or []),
                    str(a.get("pdf_status") or "none"),
                    1 if a.get("is_pilot") else 0,
                    str(a.get("created_at") or now),
                ),
            )

        # Second pass for duplicate_of_id foreign keys
        for a in articles_list:
            old_dup_of = a.get("duplicate_of_id")
            if old_dup_of and str(old_dup_of) in article_id_map:
                conn.execute(
                    "UPDATE articles SET duplicate_of_id = ? WHERE id = ?",
                    (article_id_map[str(old_dup_of)], article_id_map[str(a["id"])]),
                )

        decisions_restored = 0
        for d in payload.get("screening_decisions") or []:
            mapped_aid = article_id_map.get(str(d.get("article_id") or ""))
            mapped_uid = user_id_map.get(str(d.get("user_id") or ""), caller_user_id)
            if not mapped_aid:
                continue
            conn.execute(
                """
                INSERT OR IGNORE INTO screening_decisions (
                    id, article_id, review_id, user_id, stage, decision,
                    exclusion_reason, criteria_checks, labels, notes,
                    evidence_quote, evidence_page, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id(),
                    mapped_aid,
                    new_review_id,
                    mapped_uid,
                    str(d.get("stage") or "tiab"),
                    str(d.get("decision") or "maybe"),
                    d.get("exclusion_reason"),
                    json_dumps(d.get("criteria_checks") or {}),
                    json_dumps(d.get("labels") or []),
                    str(d.get("notes") or ""),
                    str(d.get("evidence_quote") or ""),
                    d.get("evidence_page"),
                    str(d.get("updated_at") or now),
                ),
            )
            decisions_restored += 1

        schema_data = payload.get("extraction_schema")
        if isinstance(schema_data, dict):
            conn.execute(
                """
                INSERT INTO extraction_schemas (id, review_id, version, fields_json, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    new_id(),
                    new_review_id,
                    int(schema_data.get("version") or 1),
                    json_dumps(schema_data.get("fields_json") or []),
                    str(schema_data.get("updated_at") or now),
                ),
            )

        extractions_restored = 0
        for e in payload.get("extractions") or []:
            mapped_aid = article_id_map.get(str(e.get("article_id") or ""))
            mapped_uid = user_id_map.get(str(e.get("user_id") or ""), caller_user_id)
            if not mapped_aid:
                continue
            conn.execute(
                """
                INSERT OR IGNORE INTO extractions (
                    id, article_id, review_id, user_id, is_consensus,
                    values_json, quality_total_score, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id(),
                    mapped_aid,
                    new_review_id,
                    mapped_uid,
                    1 if e.get("is_consensus") else 0,
                    json_dumps(e.get("values_json") or {}),
                    e.get("quality_total_score"),
                    str(e.get("updated_at") or now),
                ),
            )
            extractions_restored += 1

        pdfs_restored = 0
        dest_dir = (settings.pdfs_dir / new_review_id).resolve()
        for p in payload.get("article_pdfs") or []:
            mapped_aid = article_id_map.get(str(p.get("article_id") or ""))
            if not mapped_aid:
                continue
            archive_path = str(p.get("archive_path") or "")
            disk_file = dest_dir / f"{mapped_aid}.pdf"
            if archive_path in pdf_blobs:
                dest_dir.mkdir(parents=True, exist_ok=True)
                disk_file.write_bytes(pdf_blobs[archive_path])
            conn.execute(
                """
                INSERT INTO article_pdfs (
                    id, article_id, file_path, original_filename,
                    source, page_count, extracted_pages_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id(),
                    mapped_aid,
                    str(disk_file),
                    str(p.get("original_filename") or f"{mapped_aid}.pdf"),
                    str(p.get("source") or "upload"),
                    int(p.get("page_count") or 0),
                    json_dumps(p.get("extracted_pages_json") or []),
                    str(p.get("created_at") or now),
                ),
            )
            pdfs_restored += 1

        db.record_audit(
            conn,
            action="review.restored_from_backup",
            target_type="review",
            target_id=new_review_id,
            user_id=caller_user_id,
            review_id=new_review_id,
            details={
                "source_review_id": rev_data.get("id"),
                "articles_restored": len(article_id_map),
                "pdfs_restored": pdfs_restored,
            },
        )

    return ReviewBackupSummary(
        review_id=new_review_id,
        title=title,
        batches_restored=len(batch_id_map),
        articles_restored=len(article_id_map),
        decisions_restored=decisions_restored,
        extractions_restored=extractions_restored,
        pdfs_restored=pdfs_restored,
    )
