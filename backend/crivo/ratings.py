"""Local ML `Compute Ratings` engine (TF-IDF 1-2 ngrams + Regularized Logistic Regression -> 0.5-5.0★)."""

from __future__ import annotations

from collections import Counter
import sqlite3
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from crivo.auth import ValidationError
from crivo.db import Database, json_loads
from crivo.models import ComputeRatingsReport

MIN_TOTAL_TRAINING_DECISIONS = 10
MIN_PER_CLASS_DECISIONS = 2


def _compose_feature_document(row: sqlite3.Row) -> str:
    title = str(row["title"] or "").strip()
    abstract = str(row["abstract"] or "").strip()
    keywords = " ".join(json_loads(row["keywords"], default=[]))
    # Upweight title 2x relative to body text, matching Rayyan's title-salience heuristic
    return f"{title} {title} {keywords} {abstract}".strip()


def probability_to_half_stars(prob: float) -> float:
    """Quantize inclusion probability p in [0.0, 1.0] to half-star increments in [0.5, 5.0]."""
    raw = 0.5 + 4.5 * float(prob)
    quantized = round(raw * 2.0) / 2.0
    return max(0.5, min(5.0, quantized))


def compute_review_ratings(
    db: Database,
    review_id: str,
    *,
    caller_user_id: str,
    blind_mode: bool,
) -> ComputeRatingsReport:
    """
    Train a local TF-IDF + LogisticRegression classifier and score all active articles (0.5–5.0★).

    True Blind Mode Invariant:
      - When `blind_mode == True`, trains ONLY on `caller_user_id`'s own `include`/`exclude` TIAB votes
        so peer reviewers' hidden votes never influence or leak through `ai_rating`.
      - When `blind_mode == False`, trains on consensus TIAB labels supplemented by non-conflicting
        reviewer votes.
    """
    with db.connect() as conn:
        article_rows = conn.execute(
            """
            SELECT id, title, abstract, keywords, consensus_tiab
            FROM articles
            WHERE review_id = ?
              AND dedup_status != 'resolved_duplicate'
              AND COALESCE(record_status, 'active') = 'active'
            ORDER BY created_at ASC, id ASC
            """,
            (review_id,),
        ).fetchall()

        if not article_rows:
            raise ValidationError("Cannot compute AI ratings on an empty review.")

        labels_by_article: dict[str, int] = {}

        if blind_mode:
            vote_rows = conn.execute(
                """
                SELECT article_id, decision
                FROM screening_decisions
                WHERE review_id = ?
                  AND user_id = ?
                  AND stage = 'tiab'
                  AND decision IN ('include', 'exclude')
                """,
                (review_id, caller_user_id),
            ).fetchall()
            for vr in vote_rows:
                labels_by_article[str(vr["article_id"])] = (
                    1 if vr["decision"] == "include" else 0
                )
        else:
            # First take explicit consensus labels
            for ar in article_rows:
                c_val = ar["consensus_tiab"]
                if c_val in ("include", "exclude"):
                    labels_by_article[str(ar["id"])] = 1 if c_val == "include" else 0

            # Supplement with unanimous non-conflicting TIAB decisions
            vote_rows = conn.execute(
                """
                SELECT article_id, decision
                FROM screening_decisions
                WHERE review_id = ?
                  AND stage = 'tiab'
                  AND decision IN ('include', 'exclude')
                """,
                (review_id,),
            ).fetchall()
            grouped_votes: dict[str, set[str]] = {}
            for vr in vote_rows:
                grouped_votes.setdefault(str(vr["article_id"]), set()).add(
                    str(vr["decision"])
                )
            for art_id, dec_set in grouped_votes.items():
                if art_id not in labels_by_article and len(dec_set) == 1:
                    only_dec = next(iter(dec_set))
                    labels_by_article[art_id] = 1 if only_dec == "include" else 0

        train_docs: list[str] = []
        train_y: list[int] = []
        all_docs: list[str] = []
        all_ids: list[str] = []

        for ar in article_rows:
            art_id = str(ar["id"])
            doc = _compose_feature_document(ar)
            all_ids.append(art_id)
            all_docs.append(doc if doc else "empty")
            if art_id in labels_by_article:
                train_docs.append(doc if doc else "empty")
                train_y.append(labels_by_article[art_id])

        include_count = sum(1 for y in train_y if y == 1)
        exclude_count = sum(1 for y in train_y if y == 0)
        total_labeled = len(train_y)

        if (
            total_labeled < MIN_TOTAL_TRAINING_DECISIONS
            or include_count < MIN_PER_CLASS_DECISIONS
            or exclude_count < MIN_PER_CLASS_DECISIONS
        ):
            raise ValidationError(
                f"Compute Ratings requires at least {MIN_TOTAL_TRAINING_DECISIONS} decided articles "
                f"with >= {MIN_PER_CLASS_DECISIONS} Included and >= {MIN_PER_CLASS_DECISIONS} Excluded "
                f"(currently {total_labeled} total: {include_count} Included, {exclude_count} Excluded)."
            )

        vectorizer = TfidfVectorizer(
            ngram_range=(1, 2),
            max_features=5000,
            sublinear_tf=True,
            min_df=1,
            strip_accents="unicode",
        )
        vectorizer.fit(all_docs)
        x_train = vectorizer.transform(train_docs)
        x_all = vectorizer.transform(all_docs)

        clf = LogisticRegression(
            class_weight="balanced",
            C=1.5,
            solver="lbfgs",
            max_iter=500,
        )
        clf.fit(x_train, np.asarray(train_y, dtype=np.int32))

        probs = clf.predict_proba(x_all)[:, 1]
        dist_counter: Counter[str] = Counter()
        updates: list[tuple[float, str]] = []

        for art_id, prob in zip(all_ids, probs, strict=True):
            stars = probability_to_half_stars(float(prob))
            updates.append((stars, art_id))
            dist_counter[f"{stars:.1f}"] += 1

        conn.executemany(
            "UPDATE articles SET ai_rating = ? WHERE id = ?",
            updates,
        )

        feature_names = vectorizer.get_feature_names_out()
        coefs = clf.coef_[0]
        sorted_indices = np.argsort(coefs)
        top_negative = [
            str(feature_names[idx])
            for idx in sorted_indices[:8]
            if coefs[idx] < 0
        ]
        top_positive = [
            str(feature_names[idx])
            for idx in sorted_indices[-8:][::-1]
            if coefs[idx] > 0
        ]

        sorted_dist: dict[str, int] = {
            f"{step / 2:.1f}": dist_counter.get(f"{step / 2:.1f}", 0)
            for step in range(10, 0, -1)
            if dist_counter.get(f"{step / 2:.1f}", 0) > 0
        }

        db.record_audit(
            conn,
            action="ratings.computed",
            target_type="review",
            target_id=review_id,
            user_id=caller_user_id,
            review_id=review_id,
            details={
                "blind_mode": blind_mode,
                "trained_on_count": total_labeled,
                "include_train_count": include_count,
                "exclude_train_count": exclude_count,
                "articles_rated_count": len(updates),
            },
        )

    return ComputeRatingsReport(
        review_id=review_id,
        trained_on_count=total_labeled,
        include_train_count=include_count,
        exclude_train_count=exclude_count,
        articles_rated_count=len(updates),
        rating_distribution=sorted_dist,
        top_positive_terms=top_positive,
        top_negative_terms=top_negative,
    )
