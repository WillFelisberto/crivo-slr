"""Inter-rater analytics (Cohen's Kappa + Landis & Koch), Conflicts, 15+ Workbench Facets, and PRISMA 2020."""

from __future__ import annotations

from collections import Counter
import csv
import io
from datetime import datetime
from itertools import combinations
import sqlite3
from typing import Literal

from crivo.db import Database, json_loads, new_id, utc_now_iso
from crivo.dedup import row_to_article_record
from crivo.models import (
    ArticleAnnotationRecord,
    BatchFacetCount,
    BatchSourceType,
    ConflictItem,
    DecisionValue,
    ExtractionOverviewSummary,
    FullTextRetrievalSummary,
    InterRaterStatsResponse,
    OverviewAlert,
    PrismaFlowReport,
    PrismaSAppendix,
    PrismaSChecklistItem,
    PrismaSChecklistItemUpdate,
    PrismaSourceCount,
    PrismaSRow,
    ReferenceFormat,
    ReviewerOverviewProgress,
    ReviewerPairAgreement,
    ReviewerProgressFacet,
    ReviewProgressReport,
    ReviewProtocol,
    ReviewRole,
    RobOverviewSummary,
    ScreeningDecisionRecord,
    ScreeningHistoryEntry,
    ScreeningStage,
    StageProgressCounts,
    WorkbenchFacets,
)

LandisKochBand = Literal[
    "poor",
    "slight",
    "fair",
    "moderate",
    "substantial",
    "almost_perfect",
]


def interpret_landis_koch(kappa: float) -> LandisKochBand:
    """Interpret Cohen's Kappa according to Landis & Koch (1977)."""
    if kappa < 0.0:
        return "poor"
    if kappa <= 0.20:
        return "slight"
    if kappa <= 0.40:
        return "fair"
    if kappa <= 0.60:
        return "moderate"
    if kappa <= 0.80:
        return "substantial"
    return "almost_perfect"


def compute_cohens_kappa(
    labels_a: list[str],
    labels_b: list[str],
    *,
    categories: tuple[str, ...] = ("include", "exclude", "maybe"),
) -> tuple[float, float, dict[str, dict[str, int]]]:
    """
    Compute multi-category Cohen's Kappa, raw percent agreement, and confusion matrix.
    Handles degenerate 100% single-class agreement (`p_e == 1.0`) cleanly as `kappa = 1.0`.
    """
    n = len(labels_a)
    matrix: dict[str, dict[str, int]] = {
        cat_r: {cat_c: 0 for cat_c in categories} for cat_r in categories
    }
    if n == 0 or len(labels_b) != n:
        return 0.0, 0.0, matrix

    agree = 0
    count_a: Counter[str] = Counter()
    count_b: Counter[str] = Counter()

    for va, vb in zip(labels_a, labels_b, strict=True):
        if va in matrix and vb in matrix[va]:
            matrix[va][vb] += 1
        if va == vb:
            agree += 1
        count_a[va] += 1
        count_b[vb] += 1

    p_o = agree / n
    all_cats = set(categories) | set(count_a.keys()) | set(count_b.keys())
    p_e = sum((count_a[c] / n) * (count_b[c] / n) for c in all_cats)

    if abs(1.0 - p_e) < 1e-12:
        kappa = 1.0 if abs(1.0 - p_o) < 1e-12 else 0.0
    else:
        kappa = (p_o - p_e) / (1.0 - p_e)

    return round(kappa, 4), round(p_o * 100.0, 2), matrix


def row_to_decision_record(row: sqlite3.Row) -> ScreeningDecisionRecord:
    return ScreeningDecisionRecord(
        id=row["id"],
        article_id=row["article_id"],
        review_id=row["review_id"],
        user_id=row["user_id"],
        username=row["username"],
        display_name=row["display_name"],
        is_system_agent=bool(row["is_system_agent"]),
        stage=ScreeningStage(row["stage"]),
        decision=DecisionValue(row["decision"]),
        exclusion_reason=row["exclusion_reason"],
        criteria_checks=json_loads(row["criteria_checks"], default={}),
        labels=json_loads(row["labels"], default=[]),
        notes=row["notes"] or "",
        evidence_quote=row["evidence_quote"] or "",
        evidence_page=row["evidence_page"],
        version=int(row["version"]) if "version" in row.keys() and row["version"] is not None else 1,
        updated_at=row["updated_at"],
    )


def row_to_annotation_record(row: sqlite3.Row) -> ArticleAnnotationRecord:
    """Convert a joined `article_user_annotations` + `users` row into `ArticleAnnotationRecord`."""
    return ArticleAnnotationRecord(
        id=str(row["id"]),
        review_id=str(row["review_id"]),
        article_id=str(row["article_id"]),
        user_id=str(row["user_id"]),
        username=str(row["username"]),
        display_name=str(row["display_name"]),
        stage=ScreeningStage(row["stage"]),
        notes=row["notes"] or "",
        labels=json_loads(row["labels"], default=[]),
        criteria_checks=json_loads(row["criteria_checks"], default={}),
        evidence_quote=row["evidence_quote"] or "",
        evidence_page=row["evidence_page"],
        version=int(row["version"]) if row["version"] is not None else 1,
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def row_to_history_entry(row: sqlite3.Row) -> ScreeningHistoryEntry:
    """Convert a joined `screening_decision_history` + `users` row into `ScreeningHistoryEntry`."""
    return ScreeningHistoryEntry(
        id=str(row["id"]),
        review_id=str(row["review_id"]),
        article_id=str(row["article_id"]),
        user_id=str(row["user_id"]),
        username=str(row["username"]),
        display_name=str(row["display_name"]),
        stage=ScreeningStage(row["stage"]),
        action_type=row["action_type"],
        prev_decision=DecisionValue(row["prev_decision"]) if row["prev_decision"] else None,
        new_decision=DecisionValue(row["new_decision"]) if row["new_decision"] else None,
        prev_reason=row["prev_reason"],
        new_reason=row["new_reason"],
        prev_labels=json_loads(row["prev_labels"], default=[]),
        new_labels=json_loads(row["new_labels"], default=[]),
        prev_notes=row["prev_notes"] or "",
        new_notes=row["new_notes"] or "",
        prev_evidence_quote=row["prev_evidence_quote"] or "",
        new_evidence_quote=row["new_evidence_quote"] or "",
        prev_evidence_page=row["prev_evidence_page"],
        new_evidence_page=row["new_evidence_page"],
        actor_id=str(row["actor_id"]),
        source=row["source"] or "web",
        correlation_id=row["correlation_id"] or "",
        target_version=int(row["target_version"]) if row["target_version"] is not None else 1,
        undoes_history_id=row["undoes_history_id"],
        created_at=str(row["created_at"]),
    )


def find_stage_conflicts(
    db: Database,
    review_id: str,
    stage: ScreeningStage,
    *,
    only_unresolved: bool = True,
) -> list[ConflictItem]:
    """Identify articles with disagreeing reviewer votes in `stage` (`tiab` or `fulltext`)."""
    consensus_col = (
        "consensus_tiab" if stage == ScreeningStage.TIAB else "consensus_fulltext"
    )
    with db.connect() as conn:
        dec_rows = conn.execute(
            """
            SELECT
                sd.*,
                u.username,
                u.display_name,
                u.is_system_agent
            FROM screening_decisions sd
            JOIN users u ON u.id = sd.user_id
            JOIN articles a ON a.id = sd.article_id
            WHERE sd.review_id = ?
              AND sd.stage = ?
              AND a.dedup_status != 'resolved_duplicate'
            ORDER BY sd.updated_at ASC
            """,
            (review_id, stage.value),
        ).fetchall()

        by_article: dict[str, list[ScreeningDecisionRecord]] = {}
        for dr in dec_rows:
            by_article.setdefault(str(dr["article_id"]), []).append(
                row_to_decision_record(dr)
            )

        conflict_article_ids = []
        for art_id, votes in by_article.items():
            decisions = {v.decision for v in votes}
            # Maybe é indeciso: não gera conflito sozinho.
            # hard_conflict apenas quando há include E exclude (mesmo com maybe).
            # maybe_conflict apenas quando há maybe + (include XOR exclude), sem ambos.
            has_include = DecisionValue.INCLUDE in decisions
            has_exclude = DecisionValue.EXCLUDE in decisions
            has_maybe = DecisionValue.MAYBE in decisions

            if has_include and has_exclude:
                conflict_article_ids.append(art_id)
            elif has_maybe and (has_include or has_exclude) and not (has_include and has_exclude):
                conflict_article_ids.append(art_id)

        if not conflict_article_ids:
            return []

        placeholders = ",".join("?" for _ in conflict_article_ids)
        art_rows = conn.execute(
            f"""
            SELECT * FROM articles
            WHERE id IN ({placeholders})
              AND COALESCE(record_status, 'active') = 'active'
            ORDER BY ai_rating DESC NULLS LAST, created_at ASC
            """,
            conflict_article_ids,
        ).fetchall()

    items: list[ConflictItem] = []
    for ar in art_rows:
        if only_unresolved and ar[consensus_col] != "undecided":
            continue
        votes = by_article[str(ar["id"])]
        decisions = {v.decision for v in votes}
        has_include = DecisionValue.INCLUDE in decisions
        has_exclude = DecisionValue.EXCLUDE in decisions
        conflict_type: Literal["hard_conflict", "maybe_conflict"] = (
            "hard_conflict"
            if (has_include and has_exclude)
            else "maybe_conflict"
        )
        items.append(
            ConflictItem(
                article=row_to_article_record(ar),
                stage=stage,
                conflict_type=conflict_type,
                decisions=votes,
            )
        )
    return items


def build_inter_rater_stats(
    db: Database,
    review_id: str,
    stage: ScreeningStage,
    *,
    pilot_only: bool = False,
) -> InterRaterStatsResponse:
    """Compute pairwise % agreement and Cohen's Kappa across all reviewers (human + AI)."""
    open_conflicts = len(
        find_stage_conflicts(db, review_id, stage, only_unresolved=True)
    )
    pilot_clause = "AND a.is_pilot = 1" if pilot_only else ""
    with db.connect() as conn:
        dec_rows = conn.execute(
            f"""
            SELECT
                sd.article_id,
                sd.user_id,
                sd.decision,
                u.display_name,
                u.username
            FROM screening_decisions sd
            JOIN users u ON u.id = sd.user_id
            JOIN articles a ON a.id = sd.article_id
            WHERE sd.review_id = ?
              AND sd.stage = ?
              AND a.dedup_status != 'resolved_duplicate'
              {pilot_clause}
            """,
            (review_id, stage.value),
        ).fetchall()

    # Map user -> {article_id: decision}
    user_names: dict[str, str] = {}
    votes_by_user: dict[str, dict[str, str]] = {}
    for row in dec_rows:
        uid = str(row["user_id"])
        user_names[uid] = f"{row['display_name']} (@{row['username']})"
        votes_by_user.setdefault(uid, {})[str(row["article_id"])] = str(
            row["decision"]
        )

    pairs: list[ReviewerPairAgreement] = []
    sorted_users = sorted(votes_by_user.keys())

    for uid_a, uid_b in combinations(sorted_users, 2):
        map_a = votes_by_user[uid_a]
        map_b = votes_by_user[uid_b]
        shared_ids = sorted(set(map_a.keys()) & set(map_b.keys()))
        if not shared_ids:
            continue

        seq_a = [map_a[aid] for aid in shared_ids]
        seq_b = [map_b[aid] for aid in shared_ids]
        kappa, pct_agree, matrix = compute_cohens_kappa(seq_a, seq_b)

        # Binary kappa excluding 'maybe' votes on either side
        bin_pairs = [
            (va, vb)
            for va, vb in zip(seq_a, seq_b, strict=True)
            if va in ("include", "exclude") and vb in ("include", "exclude")
        ]
        binary_kappa: float | None = None
        if bin_pairs:
            bin_a = [p[0] for p in bin_pairs]
            bin_b = [p[1] for p in bin_pairs]
            binary_kappa, _, _ = compute_cohens_kappa(
                bin_a, bin_b, categories=("include", "exclude")
            )

        agreements = sum(1 for va, vb in zip(seq_a, seq_b, strict=True) if va == vb)
        conflicts = len(shared_ids) - agreements

        pairs.append(
            ReviewerPairAgreement(
                reviewer_a_id=uid_a,
                reviewer_a_name=user_names[uid_a],
                reviewer_b_id=uid_b,
                reviewer_b_name=user_names[uid_b],
                stage=stage,
                overlapping_articles=len(shared_ids),
                agreements_count=agreements,
                conflicts_count=conflicts,
                percent_agreement=pct_agree,
                cohens_kappa=kappa,
                binary_kappa=binary_kappa,
                landis_koch_interpretation=interpret_landis_koch(kappa),
                confusion_matrix=matrix,
            )
        )

    return InterRaterStatsResponse(
        review_id=review_id,
        stage=stage,
        total_conflicts_open=open_conflicts,
        pairs=pairs,
    )


def compute_workbench_facets(
    db: Database,
    review_id: str,
    *,
    caller_user_id: str,
    blind_mode: bool,
    protocol: ReviewProtocol,
    screening_stage: ScreeningStage = ScreeningStage.TIAB,
) -> WorkbenchFacets:
    """
    Compute all 15+ dynamic Rayyan Workbench sidebar facets in a single pass,
    strictly enforcing True Blind Mode when `blind_mode == True`.
    """
    with db.connect() as conn:
        all_art_rows = conn.execute(
            "SELECT * FROM articles WHERE review_id = ? AND COALESCE(record_status, 'active') = 'active'",
            (review_id,),
        ).fetchall()

        deleted_articles_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM articles WHERE review_id = ? AND record_status = 'deleted'",
                (review_id,),
            ).fetchone()[0]
        )

        batch_rows = conn.execute(
            "SELECT id, source_name FROM search_batches WHERE review_id = ? AND COALESCE(status, 'active') = 'active' ORDER BY created_at ASC",
            (review_id,),
        ).fetchall()

        src_link_rows = conn.execute(
            """
            SELECT asr.article_id, asr.batch_id
            FROM article_source_records asr
            JOIN search_batches sb ON sb.id = asr.batch_id
            WHERE asr.review_id = ?
              AND COALESCE(asr.source_status, 'active') = 'active'
              AND COALESCE(sb.status, 'active') = 'active'
            """,
            (review_id,),
        ).fetchall()

        member_rows = conn.execute(
            """
            SELECT u.id, u.username, u.display_name, u.is_system_agent
            FROM review_members rm
            JOIN users u ON u.id = rm.user_id
            WHERE rm.review_id = ?
            ORDER BY rm.added_at ASC
            """,
            (review_id,),
        ).fetchall()

        if blind_mode:
            dec_rows = conn.execute(
                """
                SELECT article_id, user_id, decision, exclusion_reason, labels
                FROM screening_decisions
                WHERE review_id = ? AND stage = ? AND user_id = ?
                """,
                (review_id, screening_stage.value, caller_user_id),
            ).fetchall()
            ann_rows = conn.execute(
                """
                SELECT article_id, user_id, labels
                FROM article_user_annotations
                WHERE review_id = ? AND stage = ? AND user_id = ?
                """,
                (review_id, screening_stage.value, caller_user_id),
            ).fetchall()
        else:
            dec_rows = conn.execute(
                """
                SELECT article_id, user_id, decision, exclusion_reason, labels
                FROM screening_decisions
                WHERE review_id = ? AND stage = ?
                """,
                (review_id, screening_stage.value),
            ).fetchall()
            ann_rows = conn.execute(
                """
                SELECT article_id, user_id, labels
                FROM article_user_annotations
                WHERE review_id = ? AND stage = ?
                """,
                (review_id, screening_stage.value),
            ).fetchall()

    # 1. Duplicates facet across ALL rows (including resolved_duplicate)
    dup_counter: Counter[str] = Counter(
        {"unique": 0, "pending_duplicate": 0, "resolved_duplicate": 0, "not_duplicate": 0}
    )
    active_rows: list[sqlite3.Row] = []
    for row in all_art_rows:
        d_status = str(row["dedup_status"])
        dup_counter[d_status] += 1
        if d_status != "resolved_duplicate":
            active_rows.append(row)

    active_ids = {str(r["id"]) for r in active_rows}
    total_active = len(active_rows)

    # Index decisions & independent annotations on active articles
    my_votes: dict[str, sqlite3.Row] = {}
    votes_by_user: dict[str, dict[str, str]] = {}
    votes_by_article: dict[str, list[sqlite3.Row]] = {}
    ann_labels_by_article: dict[str, set[str]] = {}
    src_batches_by_article: dict[str, set[str]] = {}
    for sl in src_link_rows:
        src_batches_by_article.setdefault(str(sl["article_id"]), set()).add(str(sl["batch_id"]))

    for ar in ann_rows:
        aid = str(ar["article_id"])
        if aid not in active_ids:
            continue
        bucket = ann_labels_by_article.setdefault(aid, set())
        for lb in json_loads(ar["labels"], default=[]):
            bucket.add(str(lb))

    for dr in dec_rows:
        aid = str(dr["article_id"])
        if aid not in active_ids:
            continue
        uid = str(dr["user_id"])
        votes_by_user.setdefault(uid, {})[aid] = str(dr["decision"])
        votes_by_article.setdefault(aid, []).append(dr)
        if uid == caller_user_id:
            my_votes[aid] = dr

    # 2. My decisions & global decisions (redacted in Blind Mode)
    my_dec_counts = {
        "undecided": total_active - len(my_votes),
        "include": sum(1 for r in my_votes.values() if r["decision"] == "include"),
        "maybe": sum(1 for r in my_votes.values() if r["decision"] == "maybe"),
        "exclude": sum(1 for r in my_votes.values() if r["decision"] == "exclude"),
    }

    consensus_col = (
        "consensus_tiab"
        if screening_stage == ScreeningStage.TIAB
        else "consensus_fulltext"
    )

    if blind_mode:
        decisions_facet: dict[str, int | None] = {
            "undecided": my_dec_counts["undecided"],
            "include": my_dec_counts["include"],
            "maybe": my_dec_counts["maybe"],
            "exclude": my_dec_counts["exclude"],
            "conflict": None,
        }
    else:
        conflict_count = sum(
            1
            for r in active_rows
            if r[consensus_col] == "undecided"
            and len({vr["decision"] for vr in votes_by_article.get(str(r["id"]), [])}) > 1
        )
        decisions_facet = {
            "undecided": sum(1 for r in active_rows if r[consensus_col] == "undecided"),
            "include": sum(1 for r in active_rows if r[consensus_col] == "include"),
            "maybe": sum(1 for r in active_rows if r[consensus_col] == "maybe"),
            "exclude": sum(1 for r in active_rows if r[consensus_col] == "exclude"),
            "conflict": conflict_count,
        }

    # 3. Reviewer progress (only caller when Blind ON; full team when Blind OFF)
    reviewer_progress: list[ReviewerProgressFacet] = []
    for mr in member_rows:
        uid = str(mr["id"])
        if blind_mode and uid != caller_user_id:
            continue
        u_map = votes_by_user.get(uid, {})
        reviewer_progress.append(
            ReviewerProgressFacet(
                user_id=uid,
                username=mr["username"],
                display_name=mr["display_name"],
                is_system_agent=bool(mr["is_system_agent"]),
                decided=len(u_map),
                undecided=total_active - len(u_map),
                include=sum(1 for v in u_map.values() if v == "include"),
                exclude=sum(1 for v in u_map.values() if v == "exclude"),
                maybe=sum(1 for v in u_map.values() if v == "maybe"),
            )
        )

    # 4–15. Remaining corpus & metadata facets
    stage_counter: Counter[str] = Counter(
        {"screening": 0, "fulltext": 0, "included": 0, "excluded": 0}
    )
    rating_buckets = {"5": 0, "4": 0, "3": 0, "2": 0, "1": 0, "unrated": 0}
    pdf_counter: Counter[str] = Counter({"uploaded": 0, "none": 0, "not_retrieved": 0})
    batch_counter: Counter[str] = Counter()
    year_counter: Counter[str] = Counter()
    journal_counter: Counter[str] = Counter()
    author_counter: Counter[str] = Counter()
    language_counter: Counter[str] = Counter()
    pubtype_counter: Counter[str] = Counter()
    reason_counter: Counter[str] = Counter()
    label_counter: Counter[str] = Counter()
    pilot_counter = {"pilot": 0, "non_pilot": 0}

    inc_kw_counts: dict[str, int] = {kw: 0 for kw in protocol.keywords_include}
    exc_kw_counts: dict[str, int] = {kw: 0 for kw in protocol.keywords_exclude}
    dim_term_counts: dict[str, int] = {}
    dim_terms_flat: list[tuple[str, str]] = []
    for dim_key, dim in protocol.framework_data.items():
        for term in dim.terms:
            composite_key = f"{dim_key}:{term}"
            dim_term_counts[composite_key] = 0
            dim_terms_flat.append((composite_key, term.casefold()))

    inc_kw_folded = [(kw, kw.casefold()) for kw in protocol.keywords_include]
    exc_kw_folded = [(kw, kw.casefold()) for kw in protocol.keywords_exclude]

    for row in active_rows:
        aid = str(row["id"])
        # In Blind Mode, keep stage masked to 'screening' if TIAB is not yet public, unless already in fulltext
        art_stage = str(row["stage"])
        if blind_mode and art_stage in ("included", "excluded") and row["consensus_fulltext"] == "undecided":
            stage_counter["screening"] += 1
        else:
            stage_counter[art_stage] += 1

        rating = row["ai_rating"]
        if rating is None:
            rating_buckets["unrated"] += 1
        else:
            r_val = float(rating)
            if r_val >= 4.5:
                rating_buckets["5"] += 1
            if r_val >= 4.0:
                rating_buckets["4"] += 1
            if r_val >= 3.0:
                rating_buckets["3"] += 1
            if r_val >= 2.0:
                rating_buckets["2"] += 1
            if r_val >= 0.5:
                rating_buckets["1"] += 1

        pdf_counter[str(row["pdf_status"])] += 1
        if bool(row["is_pilot"]):
            pilot_counter["pilot"] += 1
        else:
            pilot_counter["non_pilot"] += 1
        linked_batches = src_batches_by_article.get(aid)
        if linked_batches:
            for bid in linked_batches:
                batch_counter[bid] += 1
        elif row["batch_id"]:
            batch_counter[str(row["batch_id"])] += 1
        if row["year"] is not None:
            year_counter[str(row["year"])] += 1
        if row["journal"]:
            journal_counter[str(row["journal"])] += 1
        for author in json_loads(row["authors"], default=[]):
            author_counter[str(author)] += 1
        if row["language"]:
            language_counter[str(row["language"])] += 1
        if row["publication_type"]:
            pubtype_counter[str(row["publication_type"])] += 1

        # Highlight matches across title + abstract
        haystack = f"{row['title']} {row['abstract']}".casefold()
        for kw, kw_fold in inc_kw_folded:
            if kw_fold in haystack:
                inc_kw_counts[kw] += 1
        for kw, kw_fold in exc_kw_folded:
            if kw_fold in haystack:
                exc_kw_counts[kw] += 1
        for comp_key, term_fold in dim_terms_flat:
            if term_fold in haystack:
                dim_term_counts[comp_key] += 1

        # Labels & Exclusion reasons (strictly scoped to caller's votes/annotations when Blind ON)
        art_labels = set(json_loads(row["labels"], default=[]))
        art_labels.update(ann_labels_by_article.get(aid, set()))
        for vr in votes_by_article.get(aid, []):
            for lb in json_loads(vr["labels"], default=[]):
                art_labels.add(str(lb))
            if vr["exclusion_reason"]:
                reason_counter[str(vr["exclusion_reason"])] += 1
        if not blind_mode and row["consensus_exclusion_reason"]:
            reason_counter.setdefault(str(row["consensus_exclusion_reason"]), 0)
        for lb in art_labels:
            label_counter[lb] += 1

    batches_facet = [
        BatchFacetCount(
            batch_id=str(br["id"]),
            source_name=str(br["source_name"]),
            count=batch_counter.get(str(br["id"]), 0),
        )
        for br in batch_rows
    ]

    sorted_years = dict(
        sorted(year_counter.items(), key=lambda kv: kv[0], reverse=True)
    )

    return WorkbenchFacets(
        review_id=review_id,
        blind_mode=blind_mode,
        total_active_articles=total_active,
        decisions=decisions_facet,
        my_decisions=my_dec_counts,
        reviewer_progress=reviewer_progress,
        stages=dict(stage_counter),
        minimum_rating=rating_buckets,
        highlights={
            "include": inc_kw_counts,
            "exclude": exc_kw_counts,
            "dimensions": dim_term_counts,
        },
        duplicates=dict(dup_counter),
        exclusion_reasons=dict(reason_counter.most_common(50)),
        labels=dict(label_counter.most_common(50)),
        pdf_status=dict(pdf_counter),
        batches=batches_facet,
        years=sorted_years,
        journals=dict(journal_counter.most_common(30)),
        authors=dict(author_counter.most_common(30)),
        languages=dict(language_counter.most_common(20)),
        publication_types=dict(pubtype_counter.most_common(20)),
        pilot=pilot_counter,
        deleted_articles_count=deleted_articles_count,
    )


def build_prisma_2020_report(db: Database, review_id: str) -> PrismaFlowReport:
    """Compute official PRISMA 2020 flow counts from auditable states.

    Estados explícitos e independentes (não reutiliza pdf_status como estado metodológico):
    - sought: artigo encaminhado para Full Text (membership ativa em fulltext)
    - retrieved: PDF anexado ou confirmação manual de acesso ao texto completo
    - assessed: decisão de elegibilidade Full Text efetivamente registrada
    - not_retrieved: artigo procurado mas não recuperado

    Separa record / report / study: agrupa múltiplos reports por study
    (article_study_links) sem perder IDs dos registros.
    """
    with db.connect() as conn:
        rev_row = conn.execute(
            "SELECT title FROM reviews WHERE id = ?", (review_id,)
        ).fetchone()
        review_title = str(rev_row["title"]) if rev_row else review_id

        source_rows = conn.execute(
            """
            SELECT
                source_name,
                source_type,
                COUNT(*) AS batches_count,
                COALESCE(SUM(records_imported), 0) AS records_identified
            FROM search_batches
            WHERE review_id = ? AND COALESCE(status, 'active') = 'active'
            GROUP BY source_name, source_type
            ORDER BY records_identified DESC, source_name ASC
            """,
            (review_id,),
        ).fetchall()

        all_art_rows = conn.execute(
            "SELECT * FROM articles WHERE review_id = ?",
            (review_id,),
        ).fetchall()
        art_rows = [r for r in all_art_rows if _row_record_status(r) == "active"]
        records_removed_administratively = sum(
            1 for r in all_art_rows if _row_record_status(r) != "active"
        )

        # Full Text membership ativa (sought)
        sought_rows = conn.execute(
            """
            SELECT a.* FROM articles a
            JOIN article_stage_memberships asm ON asm.article_id = a.id
            WHERE a.review_id = ?
              AND asm.stage = 'fulltext' AND asm.status = 'active'
              AND a.dedup_status != 'resolved_duplicate'
              AND COALESCE(a.record_status, 'active') = 'active'
            """,
            (review_id,),
        ).fetchall()
        sought_article_ids = {str(r["id"]) for r in sought_rows}

        # PDFs anexados (retrieved)
        pdf_article_ids = {
            str(r["article_id"])
            for r in conn.execute(
                """
                SELECT article_id FROM article_pdfs WHERE article_id IN (
                    SELECT id FROM articles WHERE review_id = ? AND COALESCE(record_status, 'active') = 'active'
                )
                """,
                (review_id,),
            ).fetchall()
        }

        # Decisões Full Text (assessed)
        fulltext_decisions = conn.execute(
            """
            SELECT article_id, user_id, decision, exclusion_reason
            FROM screening_decisions
            WHERE review_id = ? AND stage = 'fulltext'
              AND article_id IN (SELECT id FROM articles WHERE review_id = ? AND COALESCE(record_status, 'active') = 'active')
            """,
            (review_id, review_id),
        ).fetchall()
        assessed_article_ids = {str(r["article_id"]) for r in fulltext_decisions}

        # Study links (multiple reports per study)
        study_rows = conn.execute(
            "SELECT study_id, article_id FROM article_study_links WHERE review_id = ?",
            (review_id,),
        ).fetchall()

    records_by_source = [
        PrismaSourceCount(
            source_name=str(sr["source_name"]),
            source_type=BatchSourceType(sr["source_type"]),
            batches_count=int(sr["batches_count"]),
            records_identified=int(sr["records_identified"]),
        )
        for sr in source_rows
    ]
    database_identified = sum(
        s.records_identified
        for s in records_by_source
        if s.source_type == BatchSourceType.DATABASE
    )
    other_methods_identified = sum(
        s.records_identified
        for s in records_by_source
        if s.source_type != BatchSourceType.DATABASE
    )

    total_identified = len(art_rows)
    duplicates_removed = sum(
        1 for r in art_rows if r["dedup_status"] == "resolved_duplicate"
    )
    active = [r for r in art_rows if r["dedup_status"] != "resolved_duplicate"]
    records_screened = len(active)

    records_excluded_tiab = sum(
        1
        for r in active
        if r["consensus_tiab"] == "exclude"
        or (r["stage"] == "excluded" and r["consensus_fulltext"] == "undecided"
            and str(r["id"]) not in sought_article_ids)
    )
    reports_sought = len(sought_article_ids)
    records_pending_tiab = max(
        0, records_screened - records_excluded_tiab - reports_sought
    )

    # Explicit not_retrieved flag from service layer
    not_retrieved_explicit = {
        str(r["id"])
        for r in sought_rows
        if _row_fulltext_status(r) == "not_retrieved"
    }
    # retrieved: PDF attached OR has fulltext decision OR fulltext_status retrieved+
    retrieved_states = {"retrieved", "assessed", "excluded", "included"}
    fulltext_retrieved_ids = {
        str(r["id"])
        for r in art_rows
        if _row_fulltext_status(r) in retrieved_states
    }
    retrieved_ids = (
        sought_article_ids
        & (pdf_article_ids | assessed_article_ids | fulltext_retrieved_ids)
    ) - not_retrieved_explicit
    not_retrieved_ids = sought_article_ids - retrieved_ids - not_retrieved_explicit
    reports_not_retrieved = len(not_retrieved_ids | not_retrieved_explicit)
    reports_retrieved = len(retrieved_ids)

    # assessed = retrieved + has fulltext decision
    assessed_ids = (retrieved_ids | not_retrieved_ids) & assessed_article_ids
    # not_retrieved cannot be assessed
    assessed_ids = assessed_ids - not_retrieved_ids - not_retrieved_explicit
    reports_assessed = len(assessed_ids)

    ft_excluded_ids = {
        str(r["article_id"])
        for r in fulltext_decisions
        if r["decision"] == "exclude"
    }
    ft_excluded_ids = ft_excluded_ids & retrieved_ids
    reasons_counter: Counter[str] = Counter()
    for r in fulltext_decisions:
        if r["decision"] == "exclude":
            reason = str(r["exclusion_reason"] or "Unspecified reason")
            reasons_counter[reason] += 1

    # reports included vs studies included
    included_report_ids = {
        str(r["article_id"])
        for r in fulltext_decisions
        if r["decision"] == "include"
    }
    included_report_ids = included_report_ids & retrieved_ids

    # studies: distinct study_ids among included reports; default each report = own study
    article_to_study: dict[str, str] = {}
    for sr in study_rows:
        article_to_study[str(sr["article_id"])] = str(sr["study_id"])
    for aid in included_report_ids:
        article_to_study.setdefault(aid, aid)
    studies_included = len({article_to_study[aid] for aid in included_report_ids})
    reports_included = len(included_report_ids)

    # Categories of removal before screening
    removal_categories = _count_removal_categories(art_rows, duplicates_removed)

    # Reconciliation checks
    reconciliation_errors = _validate_prisma_consistency(
        total_identified=total_identified,
        duplicates_removed=duplicates_removed,
        records_screened=records_screened,
        records_excluded_tiab=records_excluded_tiab,
        records_pending_tiab=records_pending_tiab,
        reports_sought=reports_sought,
        reports_not_retrieved=reports_not_retrieved,
        reports_assessed=reports_assessed,
        reports_excluded_fulltext=len(ft_excluded_ids),
        reports_included=reports_included,
    )

    sources_md = (
        "\n".join(
            f"  - {s.source_name}: **{s.records_identified}** ({s.batches_count} batch(es))"
            for s in records_by_source
        )
        or "  - None imported yet"
    )
    reasons_md = (
        "\n".join(
            f"  - {reason}: **{count}**"
            for reason, count in reasons_counter.most_common()
        )
        or "  - None"
    )

    markdown = (
        f"# PRISMA 2020 Flow Summary — {review_title}\n\n"
        f"## 1. Identification\n"
        f"- Records identified from databases/registers: **{database_identified}**\n"
        f"- Records identified via other methods (citation searching / snowballing): **{other_methods_identified}**\n"
        f"- Total records identified: **{total_identified}**\n"
        f"{sources_md}\n"
        f"- Duplicate records removed before screening: **{duplicates_removed}**\n\n"
        f"## 2. Screening\n"
        f"- Records screened (Title/Abstract): **{records_screened}**\n"
        f"- Records excluded (Title/Abstract): **{records_excluded_tiab}**\n"
        f"- Records pending TIAB screening/consensus: **{records_pending_tiab}**\n"
        f"- Reports sought for retrieval (Full-Text): **{reports_sought}**\n"
        f"- Reports not retrieved: **{reports_not_retrieved}**\n\n"
        f"## 3. Eligibility & Included\n"
        f"- Reports assessed for eligibility: **{reports_assessed}**\n"
        f"- Full-text reports excluded: **{len(ft_excluded_ids)}**\n"
        f"{reasons_md}\n"
        f"- **Reports included: {reports_included}**\n"
        f"- **Studies included in review: {studies_included}**\n"
    )
    if records_removed_administratively > 0:
        markdown += (
            f"\n*(Administrative exclusions / Trash outside active PRISMA flow: "
            f"**{records_removed_administratively}**)*\n"
        )

    return PrismaFlowReport(
        review_id=review_id,
        review_title=review_title,
        records_by_source=records_by_source,
        total_identified=total_identified,
        database_identified=database_identified,
        other_methods_identified=other_methods_identified,
        duplicates_removed=duplicates_removed,
        records_screened=records_screened,
        records_excluded_tiab=records_excluded_tiab,
        records_pending_tiab=records_pending_tiab,
        reports_sought_for_retrieval=reports_sought,
        reports_not_retrieved=reports_not_retrieved,
        reports_assessed_for_eligibility=reports_assessed,
        reports_excluded_fulltext_total=len(ft_excluded_ids),
        reports_excluded_fulltext_by_reason=dict(reasons_counter.most_common()),
        studies_included=studies_included,
        reports_included=reports_included,
        reports_retrieved=reports_retrieved,
        records_removed_administratively=records_removed_administratively,
        reconciliation_errors=reconciliation_errors,
        markdown=markdown,
    )


def _row_record_status(row: sqlite3.Row) -> str:
    """Safely read record_status from a sqlite3.Row."""
    try:
        val = row["record_status"]
        return str(val) if val else "active"
    except (KeyError, IndexError):
        return "active"


def _row_fulltext_status(row: sqlite3.Row) -> str:
    """Safely read fulltext_status from a sqlite3.Row."""
    try:
        return str(row["fulltext_status"])
    except (KeyError, IndexError):
        return "not_sought"


def _article_fulltext_retrieved(art_rows: list, article_id: str) -> bool:
    """Check if article has fulltext_status retrieved/assessed/excluded/included."""
    for r in art_rows:
        if str(r["id"]) == article_id:
            try:
                fts = str(r["fulltext_status"])
            except (KeyError, IndexError):
                fts = "not_sought"
            return fts in ("retrieved", "assessed", "excluded", "included")
    return False


def _count_removal_categories(art_rows: list, duplicates_removed: int) -> dict:
    """Count pre-screening removal categories without inventing values."""
    categories = {
        "duplicate": duplicates_removed,
        "automation": 0,
        "other": 0,
    }
    for r in art_rows:
        if r["dedup_status"] == "resolved_duplicate":
            continue
        # automation / other removal not directly tracked -> 0 unless tagged
        # placeholder structure ready for explicit tagging
    return categories


def _validate_prisma_consistency(
    *,
    total_identified: int,
    duplicates_removed: int,
    records_screened: int,
    records_excluded_tiab: int,
    records_pending_tiab: int,
    reports_sought: int,
    reports_not_retrieved: int,
    reports_assessed: int,
    reports_excluded_fulltext: int,
    reports_included: int,
) -> list:
    """Validate arithmetic consistency; return list of reconciliation errors."""
    errors: list = []
    # total_identified - duplicates_removed == records_screened
    if total_identified - duplicates_removed != records_screened:
        errors.append(
            f"identification_mismatch: {total_identified} - {duplicates_removed} != {records_screened}"
        )
    # records_screened == excluded_tiab + pending + sought
    if records_screened != records_excluded_tiab + records_pending_tiab + reports_sought:
        errors.append(
            f"screening_mismatch: {records_screened} != "
            f"{records_excluded_tiab} + {records_pending_tiab} + {reports_sought}"
        )
    # reports_sought == not_retrieved + retrieved
    retrieved = reports_sought - reports_not_retrieved
    # reports_assessed + not_retrieved + pending_retrieved == sought
    if reports_assessed + reports_not_retrieved > reports_sought:
        errors.append(
            f"eligibility_mismatch: assessed({reports_assessed}) + "
            f"not_retrieved({reports_not_retrieved}) > sought({reports_sought})"
        )
    # assessed == excluded_fulltext + included + (assessed other)
    if reports_excluded_fulltext + reports_included > reports_assessed:
        errors.append(
            f"fulltext_mismatch: excluded({reports_excluded_fulltext}) + "
            f"included({reports_included}) > assessed({reports_assessed})"
        )
    return errors


PRISMA_S_CHECKLIST_ITEMS: tuple[tuple[int, str, str, str], ...] = (
    (1, "Information sources and methods", "Database name", "Nome de cada base de dados buscada"),
    (2, "Information sources and methods", "Multi-database searching", "Busca simultânea em múltiplas bases (plataforma/provedor)"),
    (3, "Information sources and methods", "Study registries", "Registros de estudos (ClinicalTrials.gov, ICTRP, etc.)"),
    (4, "Information sources and methods", "Online resources and browsing", "Recursos online e navegação manual"),
    (5, "Information sources and methods", "Citation searching", "Busca por citações (backward/forward snowballing)"),
    (6, "Information sources and methods", "Contacts", "Contato com autores/especialistas"),
    (7, "Information sources and methods", "Other methods", "Outros métodos de identificação"),
    (8, "Search strategies", "Full search strategies", "Estratégias de busca integrais para cada base/fonte"),
    (9, "Search strategies", "Limits and restrictions", "Limites e restrições aplicados (datas, idioma, tipo)"),
    (10, "Search strategies", "Search filters", "Filtros validados ou customizados utilizados"),
    (11, "Search strategies", "Prior work", "Reutilização/adaptação de estratégias de revisões anteriores"),
    (12, "Search strategies", "Updates", "Atualizações de busca e datas cobertas"),
    (13, "Search strategies", "Dates of searches", "Datas exatas em que cada busca foi executada"),
    (14, "Peer review", "Peer review of search strategies", "Revisão por pares da estratégia (ex.: PRESS)"),
    (15, "Managing records", "Total records", "Total de registros recuperados por fonte e no total"),
    (16, "Managing records", "Deduplication", "Software e método de desduplicação dos registros"),
)


def get_prisma_s_checklist(db: Database, review_id: str) -> list[PrismaSChecklistItem]:
    """Return all 16 PRISMA-S checklist items for `review_id` (defaulting unrecorded items to `missing`)."""
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM prisma_s_checklist WHERE review_id = ?",
            (review_id,),
        ).fetchall()
    stored = {int(r["item_number"]): r for r in rows}
    items: list[PrismaSChecklistItem] = []
    for num, section, title, title_pt in PRISMA_S_CHECKLIST_ITEMS:
        r = stored.get(num)
        items.append(
            PrismaSChecklistItem(
                item_number=num,
                section=section,
                title=title,
                title_pt=title_pt,
                status=r["status"] if r else "missing",
                comment=str(r["comment"] or "") if r else "",
                updated_at=r["updated_at"] if r else None,
            )
        )
    return items


def update_prisma_s_checklist(
    db: Database,
    review_id: str,
    user_id: str,
    updates: list[PrismaSChecklistItemUpdate],
) -> list[PrismaSChecklistItem]:
    """Persist PRISMA-S checklist statuses, requiring justification comment when `not_applicable`."""
    now = utc_now_iso()
    for upd in updates:
        if upd.status == "not_applicable" and not upd.comment.strip():
            raise ValueError(
                f"PRISMA-S item #{upd.item_number} marked 'not_applicable' requires a justification comment."
            )
    with db.connect() as conn:
        for upd in updates:
            conn.execute(
                """
                INSERT INTO prisma_s_checklist (id, review_id, item_number, status, comment, updated_by, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(review_id, item_number) DO UPDATE SET
                    status = excluded.status,
                    comment = excluded.comment,
                    updated_by = excluded.updated_by,
                    updated_at = excluded.updated_at
                """,
                (
                    new_id(),
                    review_id,
                    upd.item_number,
                    upd.status,
                    upd.comment.strip(),
                    user_id,
                    now,
                ),
            )
    return get_prisma_s_checklist(db, review_id)


def build_prisma_s_appendix(db: Database, review_id: str) -> PrismaSAppendix:
    """Generate PRISMA-S Search Strategy Appendix (JSON, Markdown, CSV, verbatim strategies & 16-item checklist)."""
    from crivo.parsers import sanitize_csv_cell

    with db.connect() as conn:
        rev_row = conn.execute(
            "SELECT title FROM reviews WHERE id = ?", (review_id,)
        ).fetchone()
        review_title = str(rev_row["title"]) if rev_row else review_id
        batch_rows = conn.execute(
            "SELECT * FROM search_batches WHERE review_id = ? AND COALESCE(status, 'active') = 'active' ORDER BY created_at ASC, rowid ASC",
            (review_id,),
        ).fetchall()

    checklist = get_prisma_s_checklist(db, review_id)

    rows: list[PrismaSRow] = []
    for br in batch_rows:
        keys = br.keys()
        searched_at = br["searched_at"] if "searched_at" in keys else None
        imported_at = (br["imported_at"] if "imported_at" in keys and br["imported_at"] else None) or str(br["created_at"])
        rows.append(
            PrismaSRow(
                batch_id=str(br["id"]),
                source_name=str(br["source_name"]),
                source_type=BatchSourceType(br["source_type"]),
                search_query=str(br["search_query"] or ""),
                file_format=ReferenceFormat(br["file_format"]),
                filename=str(br["filename"] or ""),
                records_imported=int(br["records_imported"]),
                records_skipped=int(br["records_skipped"] or 0) if "records_skipped" in keys else 0,
                database_total_reported=br["database_total_reported"] if "database_total_reported" in keys else None,
                search_date=str(searched_at)[:10] if searched_at else None,
                searched_at=searched_at,
                imported_at=imported_at,
                search_timezone=str(br["search_timezone"] or "") if "search_timezone" in keys else "",
                platform_interface=str(br["platform_interface"] or "") if "platform_interface" in keys else "",
                collection_index=str(br["collection_index"] or "") if "collection_index" in keys else "",
                date_coverage_start=str(br["date_coverage_start"] or "") if "date_coverage_start" in keys else "",
                date_coverage_end=str(br["date_coverage_end"] or "") if "date_coverage_end" in keys else "",
                language_filters=str(br["language_filters"] or "") if "language_filters" in keys else "",
                limits_filters=str(br["limits_filters"] or "") if "limits_filters" in keys else "",
                peer_reviewed_by=str(br["peer_reviewed_by"] or "") if "peer_reviewed_by" in keys else "",
                peer_review_notes=str(br["peer_review_notes"] or "") if "peer_review_notes" in keys else "",
                is_update_search=bool(br["is_update_search"]) if "is_update_search" in keys else False,
                prior_work_reuse=str(br["prior_work_reuse"] or "") if "prior_work_reuse" in keys else "",
                notes=str(br["notes"] or "") if "notes" in keys else "",
                snowball_direction=br["snowball_direction"] if "snowball_direction" in keys else None,
                snowball_seed_count=br["snowball_seed_count"] if "snowball_seed_count" in keys else None,
                snowball_provider=br["snowball_provider"] if "snowball_provider" in keys else None,
            )
        )

    total_records = sum(r.records_imported for r in rows)

    md_lines = [
        f"# PRISMA-S Search Strategy Appendix — {review_title}",
        "",
        "## 1. Search Runs & Reproducibility Metadata",
        "",
        "| # | Source / Database | Platform | Method | Searched At | Imported At | DB Total | Imported | Skipped | Limits / Filters |",
        "| :- | :--- | :--- | :--- | :--- | :--- | ---: | ---: | ---: | :--- |",
    ]
    for idx, r in enumerate(rows, start=1):
        searched_disp = r.searched_at or "*(not recorded)*"
        if r.search_timezone and r.searched_at:
            searched_disp = f"{r.searched_at} ({r.search_timezone})"
        imported_disp = r.imported_at[:10]
        db_tot = str(r.database_total_reported) if r.database_total_reported is not None else "-"
        lim = (r.limits_filters or r.language_filters or "-").replace("|", "\\|").replace("\n", " ")
        md_lines.append(
            f"| {idx} | {r.source_name} | {r.platform_interface or '-'} | {r.source_type.value} | {searched_disp} | {imported_disp} | {db_tot} | {r.records_imported} | {r.records_skipped} | {lim} |"
        )
    if not rows:
        md_lines.append("| - | *(no searches recorded)* | - | - | - | - | - | 0 | 0 | - |")

    md_lines.extend(
        [
            "",
            f"**Total Searches:** {len(rows)} | **Total Records Imported:** {total_records}",
            "",
            "## 2. Verbatim Search Strategies",
            "",
        ]
    )
    for idx, r in enumerate(rows, start=1):
        md_lines.append(f"### Search #{idx}: {r.source_name} ({r.platform_interface or r.source_type.value})")
        if r.searched_at:
            md_lines.append(f"- **Executed at:** {r.searched_at} {r.search_timezone}".strip())
        md_lines.append(f"- **Imported at:** {r.imported_at}")
        if r.snowball_direction:
            md_lines.append(
                f"- **Snowballing:** direction=`{r.snowball_direction}`, seeds={r.snowball_seed_count}, provider=`{r.snowball_provider}`"
            )
        md_lines.append("")
        md_lines.append("```text")
        md_lines.append(r.search_query if r.search_query else "(not recorded)")
        md_lines.append("```")
        md_lines.append("")

    md_lines.extend(
        [
            "## 3. PRISMA-S 16-Item Reporting Checklist",
            "",
            "| # | Section | Item | Status | Comment |",
            "| :- | :--- | :--- | :--- | :--- |",
        ]
    )
    for item in checklist:
        c_safe = item.comment.replace("|", "\\|").replace("\n", " ") if item.comment else "-"
        md_lines.append(
            f"| {item.item_number} | {item.section} | {item.title} | `{item.status}` | {c_safe} |"
        )

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "batch_id",
            "source_name",
            "platform_interface",
            "collection_index",
            "source_type",
            "searched_at",
            "search_timezone",
            "imported_at",
            "date_coverage_start",
            "date_coverage_end",
            "language_filters",
            "limits_filters",
            "database_total_reported",
            "records_imported",
            "records_skipped",
            "file_format",
            "filename",
            "search_query",
            "peer_reviewed_by",
            "is_update_search",
            "prior_work_reuse",
            "snowball_direction",
            "snowball_seed_count",
            "snowball_provider",
            "notes",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                sanitize_csv_cell(v)
                for v in (
                    r.batch_id,
                    r.source_name,
                    r.platform_interface,
                    r.collection_index,
                    r.source_type.value,
                    r.searched_at or "",
                    r.search_timezone,
                    r.imported_at,
                    r.date_coverage_start,
                    r.date_coverage_end,
                    r.language_filters,
                    r.limits_filters,
                    r.database_total_reported if r.database_total_reported is not None else "",
                    r.records_imported,
                    r.records_skipped,
                    r.file_format.value,
                    r.filename,
                    r.search_query,
                    r.peer_reviewed_by,
                    "yes" if r.is_update_search else "no",
                    r.prior_work_reuse,
                    r.snowball_direction or "",
                    r.snowball_seed_count if r.snowball_seed_count is not None else "",
                    r.snowball_provider or "",
                    r.notes,
                )
            ]
        )

    return PrismaSAppendix(
        review_id=review_id,
        review_title=review_title,
        total_searches=len(rows),
        total_records_retrieved=total_records,
        rows=rows,
        checklist=checklist,
        markdown="\n".join(md_lines),
        csv_text=buf.getvalue(),
    )


_SESSION_INACTIVITY_GAP_MINUTES = 30.0
_SESSION_BASELINE_MINUTES = 2.0
_SESSION_TIME_RULE = (
    "Estimate based on chronological action intervals (screening & audit events); "
    "gaps > 30 min end a session and each session starts with a 2 min baseline."
)


def _estimate_active_minutes(timestamps: list[str]) -> float:
    if not timestamps:
        return 0.0
    parsed: list[datetime] = []
    for raw in timestamps:
        try:
            parsed.append(datetime.fromisoformat(raw.replace("Z", "+00:00")))
        except ValueError:
            continue
    if not parsed:
        return 0.0
    parsed.sort()
    total = _SESSION_BASELINE_MINUTES
    for prev, curr in zip(parsed, parsed[1:]):
        delta_min = (curr - prev).total_seconds() / 60.0
        if 0.0 <= delta_min <= _SESSION_INACTIVITY_GAP_MINUTES:
            total += delta_min
        elif delta_min > _SESSION_INACTIVITY_GAP_MINUTES:
            total += _SESSION_BASELINE_MINUTES
    return round(total, 1)


def build_review_progress_report(
    db: Database,
    review_id: str,
    caller_user_id: str,
    caller_role: ReviewRole,
) -> ReviewProgressReport:
    """Build consolidated review/stage/reviewer progress metrics without N+1 queries."""
    with db.connect() as conn:
        rev_row = conn.execute(
            "SELECT blind_mode FROM reviews WHERE id = ?",
            (review_id,),
        ).fetchone()
        blind_mode = bool(rev_row["blind_mode"]) if rev_row else True

        # 1. Aggregate active non-duplicate article counts
        art_stats = conn.execute(
            """
            SELECT
                COUNT(*) AS total_active,
                SUM(CASE WHEN dedup_status = 'pending_duplicate' THEN 1 ELSE 0 END) AS pending_dups,
                SUM(CASE WHEN consensus_tiab = 'undecided' THEN 1 ELSE 0 END) AS tiab_pending,
                SUM(CASE WHEN consensus_tiab = 'include' THEN 1 ELSE 0 END) AS tiab_include,
                SUM(CASE WHEN consensus_tiab = 'exclude' THEN 1 ELSE 0 END) AS tiab_exclude,
                SUM(CASE WHEN consensus_tiab = 'maybe' THEN 1 ELSE 0 END) AS tiab_maybe,
                SUM(CASE WHEN stage = 'included' THEN 1 ELSE 0 END) AS included_cnt,
                SUM(CASE WHEN stage = 'excluded' THEN 1 ELSE 0 END) AS excluded_cnt
            FROM articles
            WHERE review_id = ? AND record_status = 'active' AND dedup_status != 'resolved_duplicate'
            """,
            (review_id,),
        ).fetchone()

        total_active = int(art_stats["total_active"] or 0)
        pending_dups = int(art_stats["pending_dups"] or 0)

        # 2. Full-text stage counts (using article_stage_memberships OR stage/consensus_tiab='include')
        ft_stats = conn.execute(
            """
            SELECT
                COUNT(*) AS ft_total,
                SUM(CASE WHEN a.consensus_fulltext = 'undecided' THEN 1 ELSE 0 END) AS ft_pending,
                SUM(CASE WHEN a.consensus_fulltext = 'include' THEN 1 ELSE 0 END) AS ft_include,
                SUM(CASE WHEN a.consensus_fulltext = 'exclude' THEN 1 ELSE 0 END) AS ft_exclude,
                SUM(CASE WHEN a.pdf_status = 'available' OR EXISTS (
                    SELECT 1 FROM article_attachments att
                    WHERE att.article_id = a.id AND att.status = 'active'
                ) THEN 1 ELSE 0 END) AS retrieved_cnt,
                SUM(CASE WHEN a.pdf_status = 'unavailable' THEN 1 ELSE 0 END) AS not_retrieved_cnt,
                SUM(CASE WHEN a.consensus_fulltext IN ('include', 'exclude') THEN 1 ELSE 0 END) AS assessed_cnt
            FROM articles a
            WHERE a.review_id = ? AND a.record_status = 'active' AND a.dedup_status != 'resolved_duplicate'
              AND (
                  a.stage IN ('fulltext', 'included')
                  OR a.consensus_tiab = 'include'
                  OR EXISTS (
                      SELECT 1 FROM article_stage_memberships asm
                      WHERE asm.article_id = a.id AND asm.stage = 'fulltext' AND asm.status = 'active'
                  )
              )
            """,
            (review_id,),
        ).fetchone()

        ft_total = int(ft_stats["ft_total"] or 0)
        ft_retrieved = int(ft_stats["retrieved_cnt"] or 0)
        ft_not_retrieved = int(ft_stats["not_retrieved_cnt"] or 0)
        ft_missing_pdfs = max(0, ft_total - ft_retrieved)

        # 3. Conflicts count (reusing existing aggregate detector, masked to 0 only? Actually conflict count is aggregate)
        tiab_conflicts = len(find_stage_conflicts(db, review_id, ScreeningStage.TIAB)) if not blind_mode else 0
        ft_conflicts = len(find_stage_conflicts(db, review_id, ScreeningStage.FULLTEXT)) if not blind_mode else 0

        # 4. Extraction counts (single SQL query)
        ext_enrolled_row = conn.execute(
            """
            SELECT COUNT(*) AS enrolled
            FROM extraction_article_enrollments e
            JOIN articles a ON a.id = e.article_id
            WHERE e.review_id = ? AND e.status = 'active' AND a.record_status = 'active'
            """,
            (review_id,),
        ).fetchone()
        ext_enrolled = int(ext_enrolled_row["enrolled"] or 0)

        ext_agg = conn.execute(
            """
            SELECT
                SUM(CASE WHEN is_consensus = 0 AND status = 'in_progress' THEN 1 ELSE 0 END) AS in_prog,
                SUM(CASE WHEN is_consensus = 0 AND status = 'completed' THEN 1 ELSE 0 END) AS comp,
                SUM(CASE WHEN is_consensus = 1 AND status = 'completed' THEN 1 ELSE 0 END) AS cons_comp
            FROM extractions
            WHERE review_id = ?
            """,
            (review_id,),
        ).fetchone()
        ext_in_prog = int(ext_agg["in_prog"] or 0)
        ext_comp = int(ext_agg["comp"] or 0)
        ext_cons_comp = int(ext_agg["cons_comp"] or 0)
        ext_not_started = max(0, ext_enrolled - min(ext_enrolled, ext_in_prog + ext_comp))

        # 5. Risk of Bias counts (single SQL query)
        rob_agg = conn.execute(
            """
            SELECT
                COUNT(*) AS total_rob,
                SUM(CASE WHEN is_consensus = 0 AND status = 'in_progress' THEN 1 ELSE 0 END) AS in_prog,
                SUM(CASE WHEN is_consensus = 0 AND status = 'complete' THEN 1 ELSE 0 END) AS comp,
                SUM(CASE WHEN is_consensus = 1 AND status = 'complete' THEN 1 ELSE 0 END) AS cons_comp
            FROM rob_assessments
            WHERE review_id = ?
            """,
            (review_id,),
        ).fetchone()

        # 6. PRISMA-S missing checklist items & batches without searched_at
        checklist = get_prisma_s_checklist(db, review_id)
        prisma_s_missing = sum(1 for c in checklist if c.status == "missing")
        batches_no_date = int(
            conn.execute(
                """
                SELECT COUNT(*) FROM search_batches
                WHERE review_id = ? AND COALESCE(status, 'active') = 'active' AND searched_at IS NULL
                """,
                (review_id,),
            ).fetchone()[0]
        )

        # 7. Per-reviewer progress (single grouped query per table, ZERO N+1!)
        member_rows = conn.execute(
            """
            SELECT rm.user_id, rm.role, u.username, u.display_name
            FROM review_members rm
            JOIN users u ON u.id = rm.user_id
            WHERE rm.review_id = ?
            ORDER BY u.username ASC
            """,
            (review_id,),
        ).fetchall()

        dec_counts: dict[tuple[str, str], int] = {}
        for r in conn.execute(
            """
            SELECT user_id, stage, COUNT(*) AS cnt
            FROM screening_decisions
            WHERE review_id = ?
            GROUP BY user_id, stage
            """,
            (review_id,),
        ).fetchall():
            dec_counts[(str(r["user_id"]), str(r["stage"]))] = int(r["cnt"])

        ext_by_user = {
            str(r["user_id"]): int(r["cnt"])
            for r in conn.execute(
                """
                SELECT user_id, COUNT(*) AS cnt
                FROM extractions
                WHERE review_id = ? AND is_consensus = 0 AND status = 'completed'
                GROUP BY user_id
                """,
                (review_id,),
            ).fetchall()
        }

        rob_by_user = {
            str(r["assessor_id"]): int(r["cnt"])
            for r in conn.execute(
                """
                SELECT assessor_id, COUNT(*) AS cnt
                FROM rob_assessments
                WHERE review_id = ? AND is_consensus = 0 AND status = 'complete'
                GROUP BY assessor_id
                """,
                (review_id,),
            ).fetchall()
        }

        # Collect action timestamps for session-time estimation in 2 bulk queries
        ts_by_user: dict[str, list[str]] = {}
        for r in conn.execute(
            "SELECT user_id, created_at FROM screening_decision_history WHERE review_id = ?",
            (review_id,),
        ).fetchall():
            ts_by_user.setdefault(str(r["user_id"]), []).append(str(r["created_at"]))
        for r in conn.execute(
            "SELECT user_id, created_at FROM audit_log WHERE review_id = ? AND user_id IS NOT NULL",
            (review_id,),
        ).fetchall():
            ts_by_user.setdefault(str(r["user_id"]), []).append(str(r["created_at"]))

    restrict_to_self = blind_mode or caller_role in {ReviewRole.REVIEWER, ReviewRole.VIEWER}
    reviewers: list[ReviewerOverviewProgress] = []
    for m in member_rows:
        uid = str(m["user_id"])
        is_self = uid == caller_user_id
        if restrict_to_self and not is_self:
            continue
        tiab_voted = dec_counts.get((uid, "tiab"), 0)
        ft_voted = dec_counts.get((uid, "fulltext"), 0)
        reviewers.append(
            ReviewerOverviewProgress(
                user_id=uid,
                username=str(m["username"]),
                display_name=str(m["display_name"]),
                role=ReviewRole(m["role"]),
                tiab_voted=tiab_voted,
                tiab_remaining=max(0, total_active - tiab_voted),
                fulltext_voted=ft_voted,
                fulltext_remaining=max(0, ft_total - ft_voted),
                extraction_completed=ext_by_user.get(uid, 0),
                rob_completed=rob_by_user.get(uid, 0),
                estimated_active_minutes=_estimate_active_minutes(ts_by_user.get(uid, [])),
                is_self=is_self,
            )
        )

    alerts: list[OverviewAlert] = []
    if pending_dups > 0:
        alerts.append(
            OverviewAlert(
                code="pending_duplicates",
                severity="warning",
                target_tab="import",
                count=pending_dups,
                message=f"{pending_dups} pending duplicate(s) awaiting resolution.",
                message_pt=f"{pending_dups} duplicata(s) pendente(s) aguardando resolução.",
            )
        )
    if (tiab_conflicts + ft_conflicts) > 0:
        total_conf = tiab_conflicts + ft_conflicts
        alerts.append(
            OverviewAlert(
                code="pending_conflicts",
                severity="warning",
                target_tab="conflicts",
                count=total_conf,
                message=f"{total_conf} screening conflict(s) pending resolution.",
                message_pt=f"{total_conf} conflito(s) de triagem pendente(s) de resolução.",
            )
        )
    if ft_missing_pdfs > 0:
        alerts.append(
            OverviewAlert(
                code="missing_pdfs",
                severity="warning",
                target_tab="workbench",
                count=ft_missing_pdfs,
                message=f"{ft_missing_pdfs} full-text article(s) missing PDF attachment.",
                message_pt=f"{ft_missing_pdfs} artigo(s) em texto completo sem PDF anexado.",
            )
        )
    if prisma_s_missing > 0 or batches_no_date > 0:
        alerts.append(
            OverviewAlert(
                code="prisma_s_incomplete",
                severity="info",
                target_tab="prisma",
                count=prisma_s_missing + batches_no_date,
                message=(
                    f"PRISMA-S: {prisma_s_missing} checklist item(s) missing, "
                    f"{batches_no_date} batch(es) missing search execution date."
                ),
                message_pt=(
                    f"PRISMA-S: {prisma_s_missing} item(ns) do checklist pendente(s), "
                    f"{batches_no_date} lote(s) sem data de execução da busca."
                ),
            )
        )

    return ReviewProgressReport(
        review_id=review_id,
        blind_mode=blind_mode,
        total_active_articles=total_active,
        pending_duplicates=pending_dups,
        included_count=int(art_stats["included_cnt"] or 0),
        excluded_count=int(art_stats["excluded_cnt"] or 0),
        tiab=StageProgressCounts(
            total_articles=total_active,
            pending=int(art_stats["tiab_pending"] or 0),
            include=int(art_stats["tiab_include"] or 0),
            exclude=int(art_stats["tiab_exclude"] or 0),
            maybe=int(art_stats["tiab_maybe"] or 0),
            conflicts=tiab_conflicts,
        ),
        fulltext=StageProgressCounts(
            total_articles=ft_total,
            pending=int(ft_stats["ft_pending"] or 0),
            include=int(ft_stats["ft_include"] or 0),
            exclude=int(ft_stats["ft_exclude"] or 0),
            maybe=0,
            conflicts=ft_conflicts,
        ),
        fulltext_retrieval=FullTextRetrievalSummary(
            sought=ft_total,
            retrieved=ft_retrieved,
            not_retrieved=ft_not_retrieved,
            assessed=int(ft_stats["assessed_cnt"] or 0),
            missing_pdfs=ft_missing_pdfs,
        ),
        extraction=ExtractionOverviewSummary(
            enrolled=ext_enrolled,
            not_started=ext_not_started,
            in_progress=ext_in_prog,
            completed=ext_comp,
            consensus_completed=ext_cons_comp,
        ),
        risk_of_bias=RobOverviewSummary(
            total_assessments=int(rob_agg["total_rob"] or 0),
            in_progress=int(rob_agg["in_prog"] or 0),
            completed=int(rob_agg["comp"] or 0),
            consensus_completed=int(rob_agg["cons_comp"] or 0),
        ),
        prisma_s_missing_count=prisma_s_missing,
        reviewers=reviewers,
        alerts=alerts,
        session_time_rule=_SESSION_TIME_RULE,
    )
