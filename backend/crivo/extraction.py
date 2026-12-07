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
from crivo.dedup import row_to_article_record
from crivo.parsers import sanitize_csv_cell
from crivo.models import (
    ArticleExtractionsView,
    ArticleRecord,
    ExtractionEnrollRequest,
    ExtractionEnrollmentItem,
    ExtractionEnrollResult,
    ExtractionFieldDef,
    ExtractionFieldType,
    ExtractionFieldValue,
    ExtractionProgressReport,
    ExtractionQueueItem,
    ExtractionRecord,
    ExtractionSchemaRecord,
    ExtractionSectionType,
    ExtractionStatus,
    ExtractionTemplateId,
    PaginatedExtractionQueue,
    ReviewerExtractionProgress,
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
    for idx, raw in enumerate(raw_fields):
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
        if item.order == 0 and idx > 0:
            item = item.model_copy(update={"order": idx})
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


def get_extraction_schema_snapshot(
    db: Database, review_id: str, version: int
) -> ExtractionSchemaRecord | None:
    with db.connect() as conn:
        row = conn.execute(
            """
            SELECT id, review_id, version, fields_json, created_at AS updated_at
            FROM extraction_schema_snapshots
            WHERE review_id = ? AND version = ?
            """,
            (review_id, version),
        ).fetchone()
    return _row_to_schema_record(row) if row is not None else None


def list_extraction_schema_snapshots(
    db: Database, review_id: str
) -> list[ExtractionSchemaRecord]:
    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT id, review_id, version, fields_json, created_at AS updated_at
            FROM extraction_schema_snapshots
            WHERE review_id = ?
            ORDER BY version DESC
            """,
            (review_id,),
        ).fetchall()
    return [_row_to_schema_record(r) for r in rows]


def save_review_extraction_schema(
    db: Database,
    review_id: str,
    *,
    fields: list[ExtractionFieldDef | dict[str, Any]],
    actor_user_id: str | None = None,
    allow_breaking_removal: bool = True,
) -> ExtractionSchemaRecord:
    validated = validate_and_dedup_fields(fields)
    now = utc_now_iso()
    serialized = json_dumps([f.model_dump() for f in validated])
    new_ids = {f.id for f in validated}

    with db.connect() as conn:
        existing = conn.execute(
            "SELECT id, version, fields_json FROM extraction_schemas WHERE review_id = ?",
            (review_id,),
        ).fetchone()

        if existing is not None and not allow_breaking_removal:
            old_fields = [
                ExtractionFieldDef.model_validate(item)
                for item in json_loads(existing["fields_json"], default=[])
            ]
            removed_ids = {f.id for f in old_fields} - new_ids
            if removed_ids:
                ext_rows = conn.execute(
                    "SELECT values_json FROM extractions WHERE review_id = ?",
                    (review_id,),
                ).fetchall()
                answered_removed: set[str] = set()
                for er in ext_rows:
                    vals = json_loads(er["values_json"], default={})
                    for rid in removed_ids:
                        if rid in vals and vals[rid] not in (None, "", {}):
                            answered_removed.add(rid)
                if answered_removed:
                    raise ValidationError(
                        f"Cannot delete fields that already have saved responses: {sorted(answered_removed)}. Deactivate (`active=false`) instead."
                    )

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

        conn.execute(
            """
            INSERT OR IGNORE INTO extraction_schema_snapshots (
                id, review_id, version, fields_json, created_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (new_id(), review_id, version, serialized, actor_user_id, now),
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


def _coerce_typed_field_value(
    field_id: str,
    raw_value: Any,
    fdef: ExtractionFieldDef | None,
) -> Any:
    if raw_value is None or raw_value == "":
        return None if fdef and fdef.field_type in (ExtractionFieldType.NUMBER, ExtractionFieldType.BOOLEAN) else raw_value
    if fdef is None:
        return raw_value

    if fdef.field_type == ExtractionFieldType.NUMBER:
        if isinstance(raw_value, bool):
            raise ValidationError(f"Field '{field_id}' expects a numeric value.")
        if isinstance(raw_value, (int, float)):
            return raw_value
        try:
            s = str(raw_value).strip().replace(",", ".")
            if not s:
                return None
            num = float(s)
            return int(num) if num.is_integer() and "." not in s else num
        except ValueError as exc:
            raise ValidationError(f"Field '{field_id}' expects a numeric value, got '{raw_value}'.") from exc

    if fdef.field_type == ExtractionFieldType.BOOLEAN:
        if isinstance(raw_value, bool):
            return raw_value
        s = str(raw_value).strip().lower()
        if s in ("true", "1", "yes", "sim"):
            return True
        if s in ("false", "0", "no", "nao", "não"):
            return False
        raise ValidationError(f"Field '{field_id}' expects a boolean value (true/false), got '{raw_value}'.")

    if fdef.field_type == ExtractionFieldType.MULTI_SELECT:
        if isinstance(raw_value, list):
            items = [str(x).strip() for x in raw_value if str(x).strip()]
        else:
            items = [x.strip() for x in str(raw_value).split(";") if x.strip()]
        if fdef.options:
            invalid = [x for x in items if x not in fdef.options]
            if invalid:
                raise ValidationError(
                    f"Invalid option(s) {invalid} for field '{field_id}'. Allowed: {fdef.options}."
                )
        return items

    if fdef.field_type == ExtractionFieldType.SELECT and fdef.options:
        if str(raw_value) not in fdef.options:
            raise ValidationError(
                f"Value '{raw_value}' for field '{field_id}' is not in allowed options {fdef.options}."
            )

    return raw_value


def _is_field_value_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    if isinstance(value, list):
        return len(value) == 0
    return False


def _normalize_submitted_values(
    db: Database,
    article_id: str,
    raw_values: dict[str, Any],
    schema: ExtractionSchemaRecord | None,
    *,
    mark_completed: bool = False,
) -> tuple[dict[str, ExtractionFieldValue], float | None]:
    """
    Normalize input values into typed `ExtractionFieldValue` entries, validate types,
    auto-locate missing `evidence_page` from attached PDFs, enforce `required`/`evidence_required`
    when `mark_completed=True`, and compute `quality_total_score`.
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

        fdef = field_map.get(field_id)
        coerced_value = _coerce_typed_field_value(field_id, fval.value, fdef)
        if coerced_value is not fval.value:
            fval = fval.model_copy(update={"value": coerced_value})

        # Auto-resolve 1-based PDF page if evidence_quote is supplied without evidence_page
        if fval.evidence_quote and fval.evidence_page is None:
            loc = locate_quote_for_article(db, article_id, fval.evidence_quote)
            if loc.found and loc.page is not None:
                fval = fval.model_copy(update={"evidence_page": loc.page})

        normalized[field_id] = fval

    if mark_completed and schema:
        missing_required: list[str] = []
        missing_evidence: list[str] = []
        for fdef in schema.fields:
            if not fdef.active:
                continue
            entry = normalized.get(fdef.id)
            if fdef.required and (entry is None or _is_field_value_empty(entry.value)):
                missing_required.append(fdef.label or fdef.id)
            if fdef.evidence_required and (entry is None or not entry.evidence_quote.strip()):
                missing_evidence.append(fdef.label or fdef.id)
        if missing_required or missing_evidence:
            parts: list[str] = []
            if missing_required:
                parts.append(f"Required fields missing: {', '.join(missing_required)}")
            if missing_evidence:
                parts.append(f"Evidence quotes required for: {', '.join(missing_evidence)}")
            raise ValidationError(" | ".join(parts))

    # Compute quality score if schema has scored quality items
    quality_score: float | None = None
    if schema:
        scored_fields = [f for f in schema.fields if f.active and f.option_scores]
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
    keys = set(row.keys())
    raw_status = str(row["status"]) if "status" in keys and row["status"] else "in_progress"
    schema_ver = int(row["schema_version"]) if "schema_version" in keys and row["schema_version"] else 1
    completed_at = row["completed_at"] if "completed_at" in keys else None
    return ExtractionRecord(
        id=str(row["id"]),
        article_id=str(row["article_id"]),
        review_id=str(row["review_id"]),
        user_id=str(row["user_id"]),
        username=str(row["username"]),
        display_name=str(row["display_name"]),
        is_system_agent=bool(row["is_system_agent"]),
        is_consensus=bool(row["is_consensus"]),
        schema_version=schema_ver,
        status=ExtractionStatus(raw_status),
        completed_at=completed_at,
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
    mark_completed: bool = False,
) -> ExtractionRecord:
    schema = get_review_extraction_schema(db, review_id)
    normalized_vals, quality_score = _normalize_submitted_values(
        db, article_id, values, schema, mark_completed=mark_completed
    )
    serialized_vals = json_dumps(
        {k: v.model_dump() for k, v in normalized_vals.items()}
    )
    now = utc_now_iso()
    consensus_int = 1 if is_consensus else 0
    schema_version = schema.version if schema else 1
    status_val = ExtractionStatus.COMPLETED.value if mark_completed else ExtractionStatus.IN_PROGRESS.value
    completed_at = now if mark_completed else None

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
                    SET user_id = ?, schema_version = ?, status = ?, completed_at = ?,
                        values_json = ?, quality_total_score = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        user_id,
                        schema_version,
                        status_val,
                        completed_at,
                        serialized_vals,
                        quality_score,
                        now,
                        ext_id,
                    ),
                )
            else:
                ext_id = new_id()
                conn.execute(
                    """
                    INSERT INTO extractions (
                        id, article_id, review_id, user_id, is_consensus,
                        schema_version, status, completed_at,
                        values_json, quality_total_score, updated_at
                    ) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ext_id,
                        article_id,
                        review_id,
                        user_id,
                        schema_version,
                        status_val,
                        completed_at,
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
                    schema_version, status, completed_at,
                    values_json, quality_total_score, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(article_id, user_id, is_consensus) DO UPDATE SET
                    schema_version = excluded.schema_version,
                    status = excluded.status,
                    completed_at = excluded.completed_at,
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
                    schema_version,
                    status_val,
                    completed_at,
                    serialized_vals,
                    quality_score,
                    now,
                ),
            )

        db.record_audit(
            conn,
            action="extraction.consensus_saved"
            if is_consensus
            else ("extraction.completed" if mark_completed else "extraction.submitted"),
            target_type="article",
            target_id=article_id,
            user_id=user_id,
            review_id=review_id,
            details={
                "is_consensus": is_consensus,
                "schema_version": schema_version,
                "status": status_val,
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
    saved_schema = None
    if my_ext and schema and my_ext.schema_version != schema.version:
        saved_schema = get_extraction_schema_snapshot(
            db, review_id, my_ext.schema_version
        )
    if blind_mode:
        return ArticleExtractionsView(
            article_id=article_id,
            review_id=review_id,
            blind_mode=True,
            schema_def=schema,
            saved_schema_def=saved_schema,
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
        saved_schema_def=saved_schema,
        my_extraction=my_ext,
        peer_extractions=peers,
        consensus_extraction=consensus_ext,
    )


def _row_to_enrollment_item(row: sqlite3.Row, username: str = "") -> ExtractionEnrollmentItem:
    return ExtractionEnrollmentItem(
        id=str(row["id"]),
        review_id=str(row["review_id"]),
        article_id=str(row["article_id"]),
        source_stage=str(row["source_stage"]),
        source_filter=str(row["source_filter"]),
        source_label=str(row["source_label"] or ""),
        added_by=str(row["added_by"]),
        added_by_username=username,
        added_at=str(row["added_at"]),
        status=str(row["status"]),  # type: ignore[arg-type]
    )


def enroll_articles_for_extraction(
    db: Database,
    *,
    review_id: str,
    caller_user_id: str,
    req: ExtractionEnrollRequest,
    blind_mode: bool = False,
) -> ExtractionEnrollResult:
    """
    Explicitly enroll eligible articles into Data Extraction (`included`, `maybe`, `label`, or `explicit`).
    Idempotent; NEVER falls back to all review articles when none are eligible.
    """
    with db.connect() as conn:
        base_rows = conn.execute(
            """
            SELECT * FROM articles
            WHERE review_id = ?
              AND dedup_status != 'resolved_duplicate'
              AND COALESCE(record_status, 'active') = 'active'
            ORDER BY created_at ASC, id ASC
            """,
            (review_id,),
        ).fetchall()

        eligible_rows: list[sqlite3.Row] = []
        if req.selection == "included":
            for r in base_rows:
                if req.source_stage == "tiab":
                    if r["consensus_tiab"] == "include" or r["stage"] in ("fulltext", "included"):
                        eligible_rows.append(r)
                else:
                    if r["consensus_fulltext"] == "include" or r["stage"] == "included":
                        eligible_rows.append(r)
        elif req.selection == "maybe":
            col = "consensus_tiab" if req.source_stage == "tiab" else "consensus_fulltext"
            maybe_ids = {str(r["id"]) for r in base_rows if r[col] == "maybe"}
            if not blind_mode:
                dec_rows = conn.execute(
                    """
                    SELECT DISTINCT article_id FROM screening_decisions
                    WHERE review_id = ? AND stage = ? AND decision = 'maybe'
                    """,
                    (review_id, req.source_stage),
                ).fetchall()
                maybe_ids.update(str(d["article_id"]) for d in dec_rows)
            else:
                dec_rows = conn.execute(
                    """
                    SELECT DISTINCT article_id FROM screening_decisions
                    WHERE review_id = ? AND stage = ? AND user_id = ? AND decision = 'maybe'
                    """,
                    (review_id, req.source_stage, caller_user_id),
                ).fetchall()
                maybe_ids.update(str(d["article_id"]) for d in dec_rows)
            eligible_rows = [r for r in base_rows if str(r["id"]) in maybe_ids]
        elif req.selection == "label":
            target_label = (req.label or "").strip().casefold()
            if not target_label:
                raise ValidationError("A non-empty label must be provided for label selection.")
            ann_sql = (
                "SELECT article_id, labels FROM article_user_annotations WHERE review_id = ? AND user_id = ?"
                if blind_mode
                else "SELECT article_id, labels FROM article_user_annotations WHERE review_id = ?"
            )
            ann_params = (review_id, caller_user_id) if blind_mode else (review_id,)
            ann_label_ids: set[str] = set()
            for ar in conn.execute(ann_sql, ann_params).fetchall():
                lbls = [str(x).casefold() for x in json_loads(ar["labels"], default=[])]
                if target_label in lbls:
                    ann_label_ids.add(str(ar["article_id"]))
            for r in base_rows:
                art_lbls = [str(x).casefold() for x in json_loads(r["labels"], default=[])]
                if target_label in art_lbls or str(r["id"]) in ann_label_ids:
                    eligible_rows.append(r)
        elif req.selection == "explicit":
            wanted = set(req.article_ids or [])
            eligible_rows = [r for r in base_rows if str(r["id"]) in wanted]

        existing_active = {
            str(r["article_id"])
            for r in conn.execute(
                "SELECT article_id FROM extraction_article_enrollments WHERE review_id = ? AND status = 'active'",
                (review_id,),
            ).fetchall()
        }
        already_count = sum(1 for r in eligible_rows if str(r["id"]) in existing_active)
        to_add = [r for r in eligible_rows if str(r["id"]) not in existing_active]

        if req.preview_only:
            return ExtractionEnrollResult(
                review_id=review_id,
                eligible_count=len(eligible_rows),
                already_enrolled_count=already_count,
                enrolled_count=0,
                preview_only=True,
                eligible_articles=[row_to_article_record(r) for r in to_add],
            )

        now = utc_now_iso()
        added_records: list[ExtractionEnrollmentItem] = []
        user_row = conn.execute(
            "SELECT username FROM users WHERE id = ?", (caller_user_id,)
        ).fetchone()
        uname = str(user_row["username"]) if user_row else ""

        for r in to_add:
            aid = str(r["id"])
            eid = new_id()
            conn.execute(
                """
                INSERT INTO extraction_article_enrollments (
                    id, review_id, article_id, source_stage, source_filter,
                    source_label, added_by, added_at, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active')
                ON CONFLICT(review_id, article_id) DO UPDATE SET
                    source_stage = excluded.source_stage,
                    source_filter = excluded.source_filter,
                    source_label = excluded.source_label,
                    added_by = excluded.added_by,
                    added_at = excluded.added_at,
                    status = 'active',
                    removed_at = NULL,
                    removed_by = NULL
                """,
                (
                    eid,
                    review_id,
                    aid,
                    req.source_stage,
                    req.selection if req.selection != "explicit" else "manual",
                    (req.label or "").strip(),
                    caller_user_id,
                    now,
                ),
            )
            saved_e = conn.execute(
                "SELECT * FROM extraction_article_enrollments WHERE review_id = ? AND article_id = ?",
                (review_id, aid),
            ).fetchone()
            if saved_e:
                added_records.append(_row_to_enrollment_item(saved_e, uname))

        if added_records:
            db.record_audit(
                conn,
                action="extraction.articles_enrolled",
                target_type="review",
                target_id=review_id,
                user_id=caller_user_id,
                review_id=review_id,
                details={
                    "selection": req.selection,
                    "source_stage": req.source_stage,
                    "label": req.label or "",
                    "enrolled_count": len(added_records),
                },
            )

        return ExtractionEnrollResult(
            review_id=review_id,
            eligible_count=len(eligible_rows),
            already_enrolled_count=already_count,
            enrolled_count=len(added_records),
            preview_only=False,
            enrollments=added_records,
        )


def remove_extraction_enrollment(
    db: Database,
    *,
    review_id: str,
    article_id: str,
    caller_user_id: str,
) -> ExtractionEnrollmentItem:
    now = utc_now_iso()
    with db.connect() as conn:
        row = conn.execute(
            "SELECT * FROM extraction_article_enrollments WHERE review_id = ? AND article_id = ?",
            (review_id, article_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Article '{article_id}' is not enrolled in Data Extraction.")
        conn.execute(
            """
            UPDATE extraction_article_enrollments
            SET status = 'removed', removed_at = ?, removed_by = ?
            WHERE id = ?
            """,
            (now, caller_user_id, row["id"]),
        )
        db.record_audit(
            conn,
            action="extraction.article_removed",
            target_type="article",
            target_id=article_id,
            user_id=caller_user_id,
            review_id=review_id,
        )
        updated = conn.execute(
            "SELECT * FROM extraction_article_enrollments WHERE id = ?",
            (row["id"],),
        ).fetchone()
        assert updated is not None
        return _row_to_enrollment_item(updated)


def list_extraction_queue(
    db: Database,
    *,
    review_id: str,
    caller_user_id: str,
    blind_mode: bool,
    status_filter: Literal["all", "not_started", "in_progress", "completed"] = "all",
    search: str = "",
    limit: int = 50,
    offset: int = 0,
) -> PaginatedExtractionQueue:
    """List explicitly enrolled Data Extraction articles with pagination (>200 supported) & reviewer status."""
    limit = max(1, min(limit, 500))
    offset = max(0, offset)
    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT eae.*, u.username AS added_by_username,
                   a.id AS a_id, a.review_id AS a_review_id, a.batch_id, a.title,
                   a.normalized_title, a.abstract, a.authors, a.year, a.journal,
                   a.volume, a.issue, a.pages, a.doi, a.pmid, a.arxiv_id,
                   a.url, a.language, a.publication_type, a.keywords,
                   a.dedup_status, a.duplicate_of_id, a.duplicate_similarity,
                   a.ai_rating, a.stage, a.consensus_tiab, a.consensus_fulltext,
                   a.consensus_exclusion_reason, a.labels, a.pdf_status,
                   a.is_pilot, a.record_status, a.deleted_at, a.deleted_by,
                   a.copied_from_review_id, a.copied_from_article_id, a.created_at AS a_created_at
            FROM extraction_article_enrollments eae
            JOIN articles a ON a.id = eae.article_id
            LEFT JOIN users u ON u.id = eae.added_by
            WHERE eae.review_id = ?
              AND eae.status = 'active'
              AND COALESCE(a.record_status, 'active') = 'active'
              AND a.dedup_status != 'resolved_duplicate'
            ORDER BY eae.added_at ASC, a.title ASC
            """,
            (review_id,),
        ).fetchall()

        ext_rows = conn.execute(
            """
            SELECT article_id, user_id, is_consensus, status, schema_version
            FROM extractions
            WHERE review_id = ?
            """,
            (review_id,),
        ).fetchall()

    my_map: dict[str, tuple[ExtractionStatus, int]] = {}
    completed_counts: dict[str, int] = {}
    consensus_set: set[str] = set()
    for er in ext_rows:
        aid = str(er["article_id"])
        st = ExtractionStatus(str(er["status"] or "in_progress"))
        ver = int(er["schema_version"] or 1)
        if int(er["is_consensus"]):
            if not blind_mode:
                consensus_set.add(aid)
        else:
            if str(er["user_id"]) == caller_user_id:
                my_map[aid] = (st, ver)
            if st == ExtractionStatus.COMPLETED and (not blind_mode or str(er["user_id"]) == caller_user_id):
                completed_counts[aid] = completed_counts.get(aid, 0) + 1

    q_fold = search.strip().casefold()
    filtered: list[ExtractionQueueItem] = []
    for r in rows:
        aid = str(r["article_id"])
        if q_fold:
            hay = f"{r['title']} {r['journal']} {r['doi'] or ''}".casefold()
            if q_fold not in hay:
                continue
        my_st, my_ver = my_map.get(aid, (ExtractionStatus.NOT_STARTED, None))
        if status_filter != "all" and my_st.value != status_filter:
            continue

        art = ArticleRecord(
            id=str(r["a_id"]),
            review_id=str(r["a_review_id"]),
            batch_id=r["batch_id"],
            title=str(r["title"]),
            normalized_title=str(r["normalized_title"]),
            abstract=str(r["abstract"]),
            authors=json_loads(r["authors"], default=[]),
            year=r["year"],
            journal=str(r["journal"]),
            volume=str(r["volume"]),
            issue=str(r["issue"]),
            pages=str(r["pages"]),
            doi=r["doi"],
            pmid=r["pmid"],
            arxiv_id=r["arxiv_id"],
            url=str(r["url"]),
            language=str(r["language"]),
            publication_type=str(r["publication_type"]),
            keywords=json_loads(r["keywords"], default=[]),
            dedup_status=r["dedup_status"],
            duplicate_of_id=r["duplicate_of_id"],
            duplicate_similarity=r["duplicate_similarity"],
            ai_rating=r["ai_rating"],
            stage=r["stage"],
            consensus_tiab=r["consensus_tiab"],
            consensus_fulltext=r["consensus_fulltext"],
            consensus_exclusion_reason=r["consensus_exclusion_reason"],
            labels=json_loads(r["labels"], default=[]),
            pdf_status=r["pdf_status"],
            is_pilot=bool(r["is_pilot"]),
            record_status=str(r["record_status"] or "active"),  # type: ignore[arg-type]
            deleted_at=r["deleted_at"],
            deleted_by=r["deleted_by"],
            copied_from_review_id=r["copied_from_review_id"],
            copied_from_article_id=r["copied_from_article_id"],
            created_at=str(r["a_created_at"]),
        )
        enr = _row_to_enrollment_item(r, str(r["added_by_username"] or ""))
        filtered.append(
            ExtractionQueueItem(
                article=art,
                enrollment=enr,
                my_status=my_st,
                my_schema_version=my_ver,
                completed_reviewers_count=completed_counts.get(aid, 0),
                has_consensus=aid in consensus_set,
            )
        )

    total = len(filtered)
    page_items = filtered[offset : offset + limit]
    return PaginatedExtractionQueue(
        items=page_items,
        total_count=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(page_items)) < total,
    )


def get_extraction_progress(
    db: Database,
    *,
    review_id: str,
    caller_user_id: str,
    blind_mode: bool,
) -> ExtractionProgressReport:
    """Compute exact extraction progress counts per reviewer and consensus, strictly respecting Blind Mode."""
    with db.connect() as conn:
        enrolled_rows = conn.execute(
            """
            SELECT eae.article_id
            FROM extraction_article_enrollments eae
            JOIN articles a ON a.id = eae.article_id
            WHERE eae.review_id = ?
              AND eae.status = 'active'
              AND COALESCE(a.record_status, 'active') = 'active'
              AND a.dedup_status != 'resolved_duplicate'
            """,
            (review_id,),
        ).fetchall()
        enrolled_ids = {str(r["article_id"]) for r in enrolled_rows}

        ext_rows = conn.execute(
            """
            SELECT e.article_id, e.user_id, e.is_consensus, e.status, u.username, u.display_name
            FROM extractions e
            JOIN users u ON u.id = e.user_id
            WHERE e.review_id = ?
            """,
            (review_id,),
        ).fetchall()

    my_in_prog = 0
    my_comp = 0
    consensus_comp = 0
    rev_stats: dict[str, dict[str, Any]] = {}

    for er in ext_rows:
        aid = str(er["article_id"])
        if aid not in enrolled_ids:
            continue
        st = str(er["status"] or "in_progress")
        uid = str(er["user_id"])
        if int(er["is_consensus"]):
            if not blind_mode:
                consensus_comp += 1
            continue

        if uid == caller_user_id:
            if st == "completed":
                my_comp += 1
            elif st == "in_progress":
                my_in_prog += 1

        if blind_mode and uid != caller_user_id:
            continue

        bucket = rev_stats.setdefault(
            uid,
            {
                "user_id": uid,
                "username": str(er["username"]),
                "display_name": str(er["display_name"]),
                "in_progress_count": 0,
                "completed_count": 0,
            },
        )
        if st == "completed":
            bucket["completed_count"] += 1
        elif st == "in_progress":
            bucket["in_progress_count"] += 1

    total = len(enrolled_ids)
    my_not_started = max(0, total - my_in_prog - my_comp)
    return ExtractionProgressReport(
        review_id=review_id,
        blind_mode=blind_mode,
        total_enrolled=total,
        my_not_started=my_not_started,
        my_in_progress=my_in_prog,
        my_completed=my_comp,
        consensus_completed=consensus_comp,
        by_reviewer=[
            ReviewerExtractionProgress.model_validate(v)
            for v in rev_stats.values()
        ],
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
                  AND COALESCE(a.record_status, 'active') = 'active'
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
                  AND COALESCE(a.record_status, 'active') = 'active'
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
                  AND COALESCE(a.record_status, 'active') = 'active'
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
                    "schema_version": int(r["schema_version"] or 1) if "schema_version" in r.keys() else 1,
                    "status": str(r["status"] or "in_progress") if "status" in r.keys() else "in_progress",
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
        writer.writerow([sanitize_csv_cell(v) for v in row_out])

    return buf.getvalue()
