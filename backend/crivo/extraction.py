"""Dynamic Data Extraction & Quality Assessment engine (SLR Matrix, Kitchenham, RoB 2, Newcastle-Ottawa, Blind Mode & Matrix Export)."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from typing import Any, Literal

from pydantic import ValidationError as PydanticValidationError

from crivo.auth import NotFoundError, ValidationError
from crivo.db import Database, json_dumps, json_loads, new_id, utc_now_iso
from crivo.models import (
    ArticleExtractionsView,
    ExtractionFieldDef,
    ExtractionFieldType,
    ExtractionFieldValue,
    ExtractionRecord,
    ExtractionSchemaRecord,
    ExtractionSectionType,
    ExtractionTemplateId,
)
from crivo.pdf_manager import locate_quote_for_article

_KITCHENHAM_SCORES = {"Yes": 1.0, "Partially": 0.5, "No": 0.0}
_ROB2_SCORES = {"Low risk": 1.0, "Some concerns": 0.5, "High risk": 0.0}
_NOS_1STAR = {"1 star": 1.0, "0 stars": 0.0}
_NOS_2STAR = {"2 stars": 2.0, "1 star": 1.0, "0 stars": 0.0}

BUILTIN_EXTRACTION_TEMPLATES: dict[ExtractionTemplateId, list[ExtractionFieldDef]] = {
    ExtractionTemplateId.SLR_MATRIX: [
        ExtractionFieldDef(
            id="study_objective",
            label="Study Objective / Research Goal",
            section=ExtractionSectionType.EXTRACTION,
            field_type=ExtractionFieldType.TEXTAREA,
            required=True,
        ),
        ExtractionFieldDef(
            id="study_design",
            label="Study Design",
            section=ExtractionSectionType.EXTRACTION,
            field_type=ExtractionFieldType.SELECT,
            options=[
                "Experimental / RCT",
                "Quasi-Experimental",
                "Observational / Cohort",
                "Case-Control / Cross-Sectional",
                "Empirical Benchmark / Simulation",
                "Case Study / Industrial",
                "Survey / Qualitative",
                "Other",
            ],
        ),
        ExtractionFieldDef(
            id="population_dataset",
            label="Population / Sample / Dataset",
            section=ExtractionSectionType.EXTRACTION,
            field_type=ExtractionFieldType.TEXTAREA,
        ),
        ExtractionFieldDef(
            id="intervention_method",
            label="Intervention / Proposed Method",
            section=ExtractionSectionType.EXTRACTION,
            field_type=ExtractionFieldType.TEXTAREA,
        ),
        ExtractionFieldDef(
            id="comparator_baseline",
            label="Comparator / Baseline",
            section=ExtractionSectionType.EXTRACTION,
            field_type=ExtractionFieldType.TEXTAREA,
        ),
        ExtractionFieldDef(
            id="main_outcomes",
            label="Main Findings & Quantitative Outcomes",
            section=ExtractionSectionType.EXTRACTION,
            field_type=ExtractionFieldType.TEXTAREA,
            required=True,
        ),
        ExtractionFieldDef(
            id="limitations",
            label="Limitations / Threats to Validity",
            section=ExtractionSectionType.EXTRACTION,
            field_type=ExtractionFieldType.TEXTAREA,
        ),
    ],
    ExtractionTemplateId.KITCHENHAM_QA: [
        ExtractionFieldDef(
            id="qa_aims",
            label="QA-1: Are the research aims clearly stated?",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["Yes", "Partially", "No"],
            option_scores=_KITCHENHAM_SCORES,
        ),
        ExtractionFieldDef(
            id="qa_design",
            label="QA-2: Is the study design appropriate for the research questions?",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["Yes", "Partially", "No"],
            option_scores=_KITCHENHAM_SCORES,
        ),
        ExtractionFieldDef(
            id="qa_sample",
            label="QA-3: Are datasets, benchmarks, or participants adequately described?",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["Yes", "Partially", "No"],
            option_scores=_KITCHENHAM_SCORES,
        ),
        ExtractionFieldDef(
            id="qa_baselines",
            label="QA-4: Are comparison baselines clearly specified and fairly configured?",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["Yes", "Partially", "No"],
            option_scores=_KITCHENHAM_SCORES,
        ),
        ExtractionFieldDef(
            id="qa_metrics",
            label="QA-5: Are evaluation measures well defined and appropriate?",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["Yes", "Partially", "No"],
            option_scores=_KITCHENHAM_SCORES,
        ),
        ExtractionFieldDef(
            id="qa_analysis",
            label="QA-6: Is the empirical/statistical analysis sufficiently rigorous?",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["Yes", "Partially", "No"],
            option_scores=_KITCHENHAM_SCORES,
        ),
        ExtractionFieldDef(
            id="qa_threats",
            label="QA-7: Are threats to validity and limitations explicitly discussed?",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["Yes", "Partially", "No"],
            option_scores=_KITCHENHAM_SCORES,
        ),
        ExtractionFieldDef(
            id="qa_reproducibility",
            label="QA-8: Are replication artifacts, code, or data publicly available?",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["Yes", "Partially", "No"],
            option_scores=_KITCHENHAM_SCORES,
        ),
    ],
    ExtractionTemplateId.COCHRANE_ROB2: [
        ExtractionFieldDef(
            id="rob_d1_randomization",
            label="RoB D1: Bias arising from the randomization process",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["Low risk", "Some concerns", "High risk"],
            option_scores=_ROB2_SCORES,
        ),
        ExtractionFieldDef(
            id="rob_d2_deviations",
            label="RoB D2: Bias due to deviations from intended interventions",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["Low risk", "Some concerns", "High risk"],
            option_scores=_ROB2_SCORES,
        ),
        ExtractionFieldDef(
            id="rob_d3_missing_data",
            label="RoB D3: Bias due to missing outcome data",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["Low risk", "Some concerns", "High risk"],
            option_scores=_ROB2_SCORES,
        ),
        ExtractionFieldDef(
            id="rob_d4_measurement",
            label="RoB D4: Bias in measurement of the outcome",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["Low risk", "Some concerns", "High risk"],
            option_scores=_ROB2_SCORES,
        ),
        ExtractionFieldDef(
            id="rob_d5_reporting",
            label="RoB D5: Bias in selection of the reported result",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["Low risk", "Some concerns", "High risk"],
            option_scores=_ROB2_SCORES,
        ),
        ExtractionFieldDef(
            id="rob_overall",
            label="RoB Overall Judgement",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["Low risk", "Some concerns", "High risk"],
            option_scores={},
        ),
    ],
    ExtractionTemplateId.NEWCASTLE_OTTAWA: [
        ExtractionFieldDef(
            id="nos_s1_representativeness",
            label="NOS Selection S1: Representativeness of the exposed cohort (max 1★)",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["1 star", "0 stars"],
            option_scores=_NOS_1STAR,
        ),
        ExtractionFieldDef(
            id="nos_s2_non_exposed",
            label="NOS Selection S2: Selection of the non-exposed cohort (max 1★)",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["1 star", "0 stars"],
            option_scores=_NOS_1STAR,
        ),
        ExtractionFieldDef(
            id="nos_s3_exposure",
            label="NOS Selection S3: Ascertainment of exposure (max 1★)",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["1 star", "0 stars"],
            option_scores=_NOS_1STAR,
        ),
        ExtractionFieldDef(
            id="nos_s4_baseline_outcome",
            label="NOS Selection S4: Outcome of interest not present at start (max 1★)",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["1 star", "0 stars"],
            option_scores=_NOS_1STAR,
        ),
        ExtractionFieldDef(
            id="nos_c1_comparability",
            label="NOS Comparability C1: Comparability of cohorts on design/analysis (max 2★)",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["2 stars", "1 star", "0 stars"],
            option_scores=_NOS_2STAR,
        ),
        ExtractionFieldDef(
            id="nos_o1_assessment",
            label="NOS Outcome O1: Assessment of outcome (max 1★)",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["1 star", "0 stars"],
            option_scores=_NOS_1STAR,
        ),
        ExtractionFieldDef(
            id="nos_o2_followup_length",
            label="NOS Outcome O2: Follow-up long enough for outcomes to occur (max 1★)",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["1 star", "0 stars"],
            option_scores=_NOS_1STAR,
        ),
        ExtractionFieldDef(
            id="nos_o3_followup_adequacy",
            label="NOS Outcome O3: Adequacy of follow-up of cohorts (max 1★)",
            section=ExtractionSectionType.QUALITY,
            field_type=ExtractionFieldType.SELECT,
            options=["1 star", "0 stars"],
            option_scores=_NOS_1STAR,
        ),
    ],
}


def compute_max_quality_score(fields: list[ExtractionFieldDef]) -> float:
    total = 0.0
    for f in fields:
        if f.option_scores:
            total += max(f.option_scores.values())
    return round(total, 2)


def validate_and_dedup_fields(
    raw_fields: list[ExtractionFieldDef | dict[str, Any]],
) -> list[ExtractionFieldDef]:
    parsed: list[ExtractionFieldDef] = []
    seen_ids: set[str] = set()
    for raw in raw_fields:
        try:
            item = (
                raw
                if isinstance(raw, ExtractionFieldDef)
                else ExtractionFieldDef.model_validate(raw)
            )
        except PydanticValidationError as exc:
            raise ValidationError(str(exc)) from exc
        fid_fold = item.id.casefold()
        if fid_fold in seen_ids:
            raise ValidationError(f"Duplicate extraction field id '{item.id}'.")
        seen_ids.add(fid_fold)
        parsed.append(item)
    return parsed


def _row_to_schema_record(row: sqlite3.Row) -> ExtractionSchemaRecord:
    fields = [
        ExtractionFieldDef.model_validate(item)
        for item in json_loads(row["fields_json"], default=[])
    ]
    return ExtractionSchemaRecord(
        id=str(row["id"]),
        review_id=str(row["review_id"]),
        version=int(row["version"]),
        fields=fields,
        max_quality_score=compute_max_quality_score(fields),
        updated_at=str(row["updated_at"]),
    )


def get_review_extraction_schema(
    db: Database, review_id: str
) -> ExtractionSchemaRecord | None:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT * FROM extraction_schemas WHERE review_id = ?",
            (review_id,),
        ).fetchone()
    return _row_to_schema_record(row) if row is not None else None


def save_review_extraction_schema(
    db: Database,
    review_id: str,
    *,
    fields: list[ExtractionFieldDef | dict[str, Any]],
    actor_user_id: str | None = None,
) -> ExtractionSchemaRecord:
    validated = validate_and_dedup_fields(fields)
    now = utc_now_iso()
    serialized = json_dumps([f.model_dump() for f in validated])

    with db.connect() as conn:
        existing = conn.execute(
            "SELECT id, version FROM extraction_schemas WHERE review_id = ?",
            (review_id,),
        ).fetchone()
        if existing is None:
            schema_id = new_id()
            version = 1
            conn.execute(
                """
                INSERT INTO extraction_schemas (id, review_id, version, fields_json, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (schema_id, review_id, version, serialized, now),
            )
        else:
            schema_id = str(existing["id"])
            version = int(existing["version"]) + 1
            conn.execute(
                """
                UPDATE extraction_schemas
                SET version = ?, fields_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (version, serialized, now, schema_id),
            )

        db.record_audit(
            conn,
            action="extraction_schema.saved",
            target_type="extraction_schema",
            target_id=schema_id,
            user_id=actor_user_id,
            review_id=review_id,
            details={"version": version, "field_count": len(validated)},
        )
        saved_row = conn.execute(
            "SELECT * FROM extraction_schemas WHERE id = ?", (schema_id,)
        ).fetchone()
        assert saved_row is not None
        return _row_to_schema_record(saved_row)


def apply_templates_to_review(
    db: Database,
    review_id: str,
    *,
    templates: list[ExtractionTemplateId | str],
    append_to_existing: bool = False,
    actor_user_id: str | None = None,
) -> ExtractionSchemaRecord:
    if not templates:
        raise ValidationError("At least one template must be specified.")

    combined: list[ExtractionFieldDef] = []
    seen: set[str] = set()

    if append_to_existing:
        current = get_review_extraction_schema(db, review_id)
        if current:
            for f in current.fields:
                combined.append(f)
                seen.add(f.id.casefold())

    for raw_tpl in templates:
        try:
            tpl_id = (
                raw_tpl
                if isinstance(raw_tpl, ExtractionTemplateId)
                else ExtractionTemplateId(str(raw_tpl).strip().lower())
            )
        except ValueError as exc:
            raise ValidationError(
                f"Unknown extraction template '{raw_tpl}'. Valid templates: "
                f"{[t.value for t in ExtractionTemplateId]}."
            ) from exc

        for f in BUILTIN_EXTRACTION_TEMPLATES[tpl_id]:
            if f.id.casefold() not in seen:
                combined.append(f)
                seen.add(f.id.casefold())

    return save_review_extraction_schema(
        db,
        review_id,
        fields=combined,
        actor_user_id=actor_user_id,
    )


def _normalize_submitted_values(
    db: Database,
    article_id: str,
    raw_values: dict[str, Any],
    schema: ExtractionSchemaRecord | None,
) -> tuple[dict[str, ExtractionFieldValue], float | None]:
    """
    Normalize input values into `ExtractionFieldValue` entries, auto-locate missing
    `evidence_page` from attached PDFs when `evidence_quote` is present, and compute `quality_total_score`.
    """
    field_map = {f.id: f for f in schema.fields} if schema else {}
    normalized: dict[str, ExtractionFieldValue] = {}

    for key, raw_val in raw_values.items():
        field_id = str(key).strip()
        if not field_id:
            continue
        if isinstance(raw_val, ExtractionFieldValue):
            fval = raw_val
        elif isinstance(raw_val, dict) and (
            "value" in raw_val or "evidence_quote" in raw_val or "evidence_page" in raw_val
        ):
            try:
                fval = ExtractionFieldValue.model_validate(raw_val)
            except PydanticValidationError as exc:
                raise ValidationError(f"Invalid value for field '{field_id}': {exc}") from exc
        else:
            fval = ExtractionFieldValue(value=raw_val)

        # Validate select options if schema defines options
        fdef = field_map.get(field_id)
        if (
            fdef
            and fdef.field_type == ExtractionFieldType.SELECT
            and fdef.options
            and fval.value not in (None, "")
            and str(fval.value) not in fdef.options
        ):
            raise ValidationError(
                f"Value '{fval.value}' for field '{field_id}' is not in allowed options {fdef.options}."
            )

        # Auto-resolve 1-based PDF page if evidence_quote is supplied without evidence_page
        if fval.evidence_quote and fval.evidence_page is None:
            loc = locate_quote_for_article(db, article_id, fval.evidence_quote)
            if loc.found and loc.page is not None:
                fval = fval.model_copy(update={"evidence_page": loc.page})

        normalized[field_id] = fval

    # Compute quality score if schema has scored quality items
    quality_score: float | None = None
    if schema:
        scored_fields = [f for f in schema.fields if f.option_scores]
        if scored_fields:
            running_score = 0.0
            has_any_scored_answer = False
            for sf in scored_fields:
                ans = normalized.get(sf.id)
                if ans is not None and ans.value is not None and str(ans.value) in sf.option_scores:
                    running_score += sf.option_scores[str(ans.value)]
                    has_any_scored_answer = True
            if has_any_scored_answer:
                quality_score = round(running_score, 2)

    return normalized, quality_score


def _row_to_extraction_record(row: sqlite3.Row) -> ExtractionRecord:
    raw_vals = json_loads(row["values_json"], default={})
    parsed_vals = {
        k: ExtractionFieldValue.model_validate(v)
        if isinstance(v, dict)
        else ExtractionFieldValue(value=v)
        for k, v in raw_vals.items()
    }
    return ExtractionRecord(
        id=str(row["id"]),
        article_id=str(row["article_id"]),
        review_id=str(row["review_id"]),
        user_id=str(row["user_id"]),
        username=str(row["username"]),
        display_name=str(row["display_name"]),
        is_system_agent=bool(row["is_system_agent"]),
        is_consensus=bool(row["is_consensus"]),
        values=parsed_vals,
        quality_total_score=row["quality_total_score"],
        updated_at=str(row["updated_at"]),
    )


def upsert_extraction_record(
    db: Database,
    *,
    review_id: str,
    article_id: str,
    user_id: str,
    values: dict[str, Any],
    is_consensus: bool = False,
) -> ExtractionRecord:
    schema = get_review_extraction_schema(db, review_id)
    normalized_vals, quality_score = _normalize_submitted_values(
        db, article_id, values, schema
    )
    serialized_vals = json_dumps(
        {k: v.model_dump() for k, v in normalized_vals.items()}
    )
    now = utc_now_iso()
    consensus_int = 1 if is_consensus else 0

    with db.connect() as conn:
        art_row = conn.execute(
            "SELECT id FROM articles WHERE id = ? AND review_id = ?",
            (article_id, review_id),
        ).fetchone()
        if art_row is None:
            raise NotFoundError(
                f"Article '{article_id}' not found in review '{review_id}'."
            )

        if is_consensus:
            # Maintain at most one consensus extraction per article
            existing = conn.execute(
                "SELECT id FROM extractions WHERE article_id = ? AND is_consensus = 1 LIMIT 1",
                (article_id,),
            ).fetchone()
            if existing is not None:
                ext_id = str(existing["id"])
                conn.execute(
                    """
                    UPDATE extractions
                    SET user_id = ?, values_json = ?, quality_total_score = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (user_id, serialized_vals, quality_score, now, ext_id),
                )
            else:
                ext_id = new_id()
                conn.execute(
                    """
                    INSERT INTO extractions (
                        id, article_id, review_id, user_id, is_consensus,
                        values_json, quality_total_score, updated_at
                    ) VALUES (?, ?, ?, ?, 1, ?, ?, ?)
                    """,
                    (
                        ext_id,
                        article_id,
                        review_id,
                        user_id,
                        serialized_vals,
                        quality_score,
                        now,
                    ),
                )
        else:
            existing = conn.execute(
                """
                SELECT id FROM extractions
                WHERE article_id = ? AND user_id = ? AND is_consensus = 0
                """,
                (article_id, user_id),
            ).fetchone()
            ext_id = str(existing["id"]) if existing else new_id()
            conn.execute(
                """
                INSERT INTO extractions (
                    id, article_id, review_id, user_id, is_consensus,
                    values_json, quality_total_score, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(article_id, user_id, is_consensus) DO UPDATE SET
                    values_json = excluded.values_json,
                    quality_total_score = excluded.quality_total_score,
                    updated_at = excluded.updated_at
                """,
                (
                    ext_id,
                    article_id,
                    review_id,
                    user_id,
                    consensus_int,
                    serialized_vals,
                    quality_score,
                    now,
                ),
            )

        db.record_audit(
            conn,
            action="extraction.consensus_saved" if is_consensus else "extraction.submitted",
            target_type="article",
            target_id=article_id,
            user_id=user_id,
            review_id=review_id,
            details={
                "is_consensus": is_consensus,
                "field_count": len(normalized_vals),
                "quality_total_score": quality_score,
            },
        )
        out_row = conn.execute(
            """
            SELECT e.*, u.username, u.display_name, u.is_system_agent
            FROM extractions e
            JOIN users u ON u.id = e.user_id
            WHERE e.id = ?
            """,
            (ext_id,),
        ).fetchone()
        assert out_row is not None
        return _row_to_extraction_record(out_row)


def build_article_extractions_view(
    db: Database,
    *,
    review_id: str,
    article_id: str,
    caller_user_id: str,
    blind_mode: bool,
) -> ArticleExtractionsView:
    schema = get_review_extraction_schema(db, review_id)
    with db.connect() as conn:
        art_exists = conn.execute(
            "SELECT 1 FROM articles WHERE id = ? AND review_id = ?",
            (article_id, review_id),
        ).fetchone()
        if art_exists is None:
            raise NotFoundError(
                f"Article '{article_id}' not found in review '{review_id}'."
            )

        if blind_mode:
            rows = conn.execute(
                """
                SELECT e.*, u.username, u.display_name, u.is_system_agent
                FROM extractions e
                JOIN users u ON u.id = e.user_id
                WHERE e.article_id = ? AND e.user_id = ? AND e.is_consensus = 0
                """,
                (article_id, caller_user_id),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT e.*, u.username, u.display_name, u.is_system_agent
                FROM extractions e
                JOIN users u ON u.id = e.user_id
                WHERE e.article_id = ?
                ORDER BY e.is_consensus DESC, e.updated_at ASC
                """,
                (article_id,),
            ).fetchall()

    records = [_row_to_extraction_record(r) for r in rows]
    my_ext = next(
        (r for r in records if not r.is_consensus and r.user_id == caller_user_id),
        None,
    )
    if blind_mode:
        return ArticleExtractionsView(
            article_id=article_id,
            review_id=review_id,
            blind_mode=True,
            schema_def=schema,
            my_extraction=my_ext,
            peer_extractions=[],
            consensus_extraction=None,
        )

    consensus_ext = next((r for r in records if r.is_consensus), None)
    peers = [
        r for r in records if not r.is_consensus and r.user_id != caller_user_id
    ]
    return ArticleExtractionsView(
        article_id=article_id,
        review_id=review_id,
        blind_mode=False,
        schema_def=schema,
        my_extraction=my_ext,
        peer_extractions=peers,
        consensus_extraction=consensus_ext,
    )


def render_extraction_matrix_export(
    db: Database,
    *,
    review_id: str,
    caller_user_id: str,
    blind_mode: bool,
    export_format: Literal["csv", "json"] = "csv",
    consensus_only: bool = False,
) -> str:
    """
    Export structured Data Extraction + Quality Assessment matrix as `.csv` or `.json`.
    Strictly respects `blind_mode`: when `True`, exports ONLY `caller_user_id`'s own extractions.
    """
    schema = get_review_extraction_schema(db, review_id)
    field_defs = schema.fields if schema else []

    with db.connect() as conn:
        if blind_mode:
            rows = conn.execute(
                """
                SELECT
                    e.*,
                    u.username,
                    u.display_name,
                    a.title,
                    a.authors,
                    a.year,
                    a.journal,
                    a.doi
                FROM extractions e
                JOIN users u ON u.id = e.user_id
                JOIN articles a ON a.id = e.article_id
                WHERE e.review_id = ?
                  AND e.user_id = ?
                  AND e.is_consensus = 0
                  AND a.dedup_status != 'resolved_duplicate'
                ORDER BY a.year DESC NULLS LAST, a.title ASC
                """,
                (review_id, caller_user_id),
            ).fetchall()
        elif consensus_only:
            rows = conn.execute(
                """
                SELECT
                    e.*,
                    u.username,
                    u.display_name,
                    a.title,
                    a.authors,
                    a.year,
                    a.journal,
                    a.doi
                FROM extractions e
                JOIN users u ON u.id = e.user_id
                JOIN articles a ON a.id = e.article_id
                WHERE e.review_id = ?
                  AND e.is_consensus = 1
                  AND a.dedup_status != 'resolved_duplicate'
                ORDER BY a.year DESC NULLS LAST, a.title ASC
                """,
                (review_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT
                    e.*,
                    u.username,
                    u.display_name,
                    a.title,
                    a.authors,
                    a.year,
                    a.journal,
                    a.doi
                FROM extractions e
                JOIN users u ON u.id = e.user_id
                JOIN articles a ON a.id = e.article_id
                WHERE e.review_id = ?
                  AND a.dedup_status != 'resolved_duplicate'
                ORDER BY a.title ASC, e.is_consensus DESC, u.username ASC
                """,
                (review_id,),
            ).fetchall()

    # Collect any ad-hoc keys if no schema or extra fields exist
    field_ids = [f.id for f in field_defs]
    seen_fids = set(field_ids)
    parsed_rows: list[tuple[sqlite3.Row, dict[str, ExtractionFieldValue]]] = []
    for r in rows:
        raw_vals = json_loads(r["values_json"], default={})
        val_map: dict[str, ExtractionFieldValue] = {}
        for k, v in raw_vals.items():
            val_map[k] = (
                ExtractionFieldValue.model_validate(v)
                if isinstance(v, dict)
                else ExtractionFieldValue(value=v)
            )
            if k not in seen_fids:
                field_ids.append(k)
                seen_fids.add(k)
        parsed_rows.append((r, val_map))

    if export_format == "json":
        json_items: list[dict[str, Any]] = []
        for r, val_map in parsed_rows:
            json_items.append(
                {
                    "article_id": r["article_id"],
                    "title": r["title"],
                    "authors": json_loads(r["authors"], default=[]),
                    "year": r["year"],
                    "journal": r["journal"],
                    "doi": r["doi"],
                    "extractor_username": r["username"],
                    "is_consensus": bool(r["is_consensus"]),
                    "quality_total_score": r["quality_total_score"],
                    "max_quality_score": schema.max_quality_score if schema else None,
                    "fields": {
                        fid: val_map[fid].model_dump()
                        for fid in field_ids
                        if fid in val_map
                    },
                }
            )
        return json.dumps(json_items, ensure_ascii=False, indent=2)

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    headers = [
        "article_id",
        "title",
        "authors",
        "year",
        "journal",
        "doi",
        "extractor",
        "is_consensus",
        "quality_total_score",
        "max_quality_score",
    ]
    for fid in field_ids:
        headers.extend([fid, f"{fid}_quote", f"{fid}_page"])
    writer.writerow(headers)

    max_q = schema.max_quality_score if schema else ""
    for r, val_map in parsed_rows:
        row_out: list[Any] = [
            r["article_id"],
            r["title"],
            "; ".join(json_loads(r["authors"], default=[])),
            r["year"] if r["year"] is not None else "",
            r["journal"],
            r["doi"] or "",
            "CONSENSUS" if bool(r["is_consensus"]) else r["username"],
            "true" if bool(r["is_consensus"]) else "false",
            r["quality_total_score"] if r["quality_total_score"] is not None else "",
            max_q,
        ]
        for fid in field_ids:
            fv = val_map.get(fid)
            if fv is None:
                row_out.extend(["", "", ""])
            else:
                v_str = (
                    "; ".join(str(x) for x in fv.value)
                    if isinstance(fv.value, list)
                    else ("" if fv.value is None else str(fv.value))
                )
                row_out.extend(
                    [
                        v_str,
                        fv.evidence_quote,
                        fv.evidence_page if fv.evidence_page is not None else "",
                    ]
                )
        writer.writerow(row_out)

    return buf.getvalue()
