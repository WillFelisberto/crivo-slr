"""Unit tests for Subtask 4: True Blind Mode screening, local ML Compute Ratings (0.5–5.0★), Cohen's Kappa, 15+ Workbench facets, Conflict resolution, and PRISMA 2020."""

from __future__ import annotations

from pathlib import Path

import pytest

from crivo.analytics import compute_cohens_kappa, interpret_landis_koch
from crivo.auth import AuthService, PermissionDeniedError, ValidationError
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.models import (
    ArticleStage,
    ConsensusValue,
    DecisionValue,
    PdfStatus,
    ProtocolFramework,
    ReviewCreateRequest,
    ScreeningStage,
    WorkbenchFilterParams,
)
from crivo.service import CrivoService


@pytest.fixture
def slr_workbench_env(tmp_path: Path) -> tuple[CrivoService, AuthService]:
    settings = CrivoSettings.from_env(data_dir=tmp_path / "crivo_subtask4")
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    auth.bootstrap_defaults()
    service = CrivoService(db, settings, auth)
    return service, auth


def test_cohens_kappa_analytical_and_edge_cases() -> None:
    # Textbook 2x2: 10 items, A=(6 inc, 4 exc), B=(5 inc, 5 exc), agree on 5 inc + 4 exc = 9/10
    # p_o = 0.90, p_e = 0.6*0.5 + 0.4*0.5 = 0.50 -> kappa = (0.9 - 0.5) / (1 - 0.5) = 0.80
    a = ["include"] * 6 + ["exclude"] * 4
    b = ["include"] * 5 + ["exclude"] * 5
    kappa, pct, matrix = compute_cohens_kappa(a, b, categories=("include", "exclude"))
    assert pct == 90.0
    assert kappa == pytest.approx(0.80, abs=1e-4)
    assert matrix["include"]["exclude"] == 1
    assert interpret_landis_koch(kappa) == "substantial"

    # Degenerate 100% single-class agreement (p_e == 1.0 -> kappa == 1.0 without ZeroDivisionError)
    k_deg, pct_deg, _ = compute_cohens_kappa(["include"] * 8, ["include"] * 8)
    assert k_deg == 1.0
    assert pct_deg == 100.0
    assert interpret_landis_koch(k_deg) == "almost_perfect"

    # Systematic disagreement -> negative kappa ("poor")
    k_neg, _, _ = compute_cohens_kappa(
        ["include"] * 5 + ["exclude"] * 5,
        ["exclude"] * 5 + ["include"] * 5,
    )
    assert k_neg < 0.0
    assert interpret_landis_koch(k_neg) == "poor"


def test_blind_mode_screening_ml_ratings_conflicts_kappa_and_prisma_2020(
    slr_workbench_env: tuple[CrivoService, AuthService],
) -> None:
    service, auth = slr_workbench_env
    owner = auth.get_local_owner()
    agent = auth.get_system_agent()

    review = service.create_review(
        owner.id,
        ReviewCreateRequest(
            title="LLMs for Systematic Review Automation",
            framework=ProtocolFramework.PICOC,
            framework_data={
                "population": {"description": "SLR researchers", "terms": ["systematic review", "PRISMA"]},
                "intervention": {"description": "LLM / Transformer", "terms": ["large language model", "transformer"]},
            },
            inclusion_criteria=[{"code": "CI-1", "text": "Evaluates LLM screening or extraction"}],
            exclusion_criteria=[{"code": "CE-1", "text": "Unrelated domain (e.g., ecology, marine biology)"}],
            keywords_include=["systematic review", "screening"],
            keywords_exclude=["coral", "plankton"],
            blind_mode=True,
        ),
    )

    # Build a 15-record corpus: 7 clearly relevant LLM-SLR papers, 7 marine biology papers, + 1 exact duplicate
    llm_papers = [
        {
            "title": f"Large Language Model Transformer Screening in Systematic Review #{i}",
            "abstract": (
                "We benchmark large language model agents for automated title and abstract "
                "screening in PRISMA systematic reviews with high recall and precision."
            ),
            "authors": [f"Researcher{i}, Alice"],
            "year": 2025,
            "journal": "Journal of Biomedical Informatics",
            "doi": f"10.1016/j.jbi.2025.100{i}",
            "language": "English",
            "publication_type": "Journal Article",
            "keywords": ["systematic review", "large language model", "screening"],
        }
        for i in range(1, 8)
    ]
    marine_papers = [
        {
            "title": f"Coral Reef Plankton Calcification Under Ocean Warming #{i}",
            "abstract": (
                "Field observations of tropical coral reef plankton salinity gradients "
                "and benthic algae biomass across Pacific atolls."
            ),
            "authors": [f"Biologist{i}, Carlos"],
            "year": 2024,
            "journal": "Marine Ecology Progress",
            "doi": f"10.3354/meps.2024.200{i}",
            "language": "English",
            "publication_type": "Journal Article",
            "keywords": ["coral", "plankton", "oceanography"],
        }
        for i in range(1, 8)
    ]
    duplicate_copy = dict(llm_papers[0])

    service.import_articles_direct(
        review.id,
        owner.id,
        source_name="Scopus",
        articles=[*llm_papers, *marine_papers, duplicate_copy],
        run_dedup=True,
        auto_resolve_duplicates=True,
    )

    active = service.list_articles(review.id, owner.id)
    assert len(active) == 14
    llm_ids = [a.id for a in active if "large language model" in a.normalized_title]
    marine_ids = [a.id for a in active if "coral reef" in a.normalized_title]
    assert len(llm_ids) == 7
    assert len(marine_ids) == 7

    # -------------------------------------------------------------------------
    # 1. Owner votes on 10 articles (5 LLM include + 5 Marine exclude) under Blind Mode ON
    # -------------------------------------------------------------------------
    owner_votes = [
        *[
            {
                "article_id": aid,
                "decision": "include",
                "criteria_checks": {"CI-1": "pass", "CE-1": "pass"},
                "labels": ["LLM-Core"],
                "notes": "Directly evaluates LLM screening.",
                "evidence_quote": "automated title and abstract screening in PRISMA systematic reviews",
            }
            for aid in llm_ids[:5]
        ],
        *[
            {
                "article_id": aid,
                "decision": "exclude",
                "exclusion_reason": "Out of scope",
                "criteria_checks": {"CI-1": "fail", "CE-1": "fail"},
                "labels": ["Off-Topic"],
                "notes": "Marine ecology study.",
                "evidence_quote": "tropical coral reef plankton salinity",
            }
            for aid in marine_ids[:5]
        ],
    ]
    saved_owner_votes = service.submit_screening_decisions(
        review.id, owner.id, stage=ScreeningStage.TIAB, decisions=owner_votes
    )
    assert len(saved_owner_votes) == 10

    # -------------------------------------------------------------------------
    # 2. Verify ZERO leakage to `agent:antigravity` while Blind Mode == True
    # -------------------------------------------------------------------------
    agent_queue = service.get_screening_queue(review.id, agent.id, limit=50)
    assert agent_queue.blind_mode is True
    assert agent_queue.total_undecided == 14
    assert len(agent_queue.items) == 14
    for item in agent_queue.items:
        assert item.consensus_tiab == ConsensusValue.UNDECIDED
        assert item.stage == ArticleStage.SCREENING

    agent_view = service.get_article_screening_view(llm_ids[0], agent.id)
    assert agent_view.my_tiab_decision is None
    assert agent_view.peer_decisions == []
    assert agent_view.has_conflict is None
    # Owner's private decision label "LLM-Core" must NOT leak to Antigravity in Blind Mode!
    assert "LLM-Core" not in agent_view.visible_labels

    agent_facets = service.get_workbench_facets(review.id, agent.id)
    assert agent_facets.decisions["conflict"] is None
    assert agent_facets.my_decisions["undecided"] == 14
    assert len(agent_facets.reviewer_progress) == 1
    assert agent_facets.reviewer_progress[0].user_id == agent.id
    assert agent_facets.exclusion_reasons == {}
    assert agent_facets.labels == {}
    # Metadata & Highlight facets work accurately
    assert agent_facets.highlights["include"]["systematic review"] == 7
    assert agent_facets.highlights["exclude"]["coral"] == 7
    assert agent_facets.duplicates["resolved_duplicate"] == 1

    # Conflicts, Kappa, and peer vote filters are strictly blocked while Blind Mode == True
    with pytest.raises(PermissionDeniedError) as exc_conf:
        service.get_conflicts(review.id, owner.id)
    assert exc_conf.value.code == "blind_mode_active"

    with pytest.raises(PermissionDeniedError):
        service.get_inter_rater_stats(review.id, owner.id)

    with pytest.raises(PermissionDeniedError):
        service.query_workbench_articles(
            review.id,
            agent.id,
            WorkbenchFilterParams(reviewer_id=owner.id),
        )

    # -------------------------------------------------------------------------
    # 3. Local ML `Compute Ratings` (0.5–5.0★) respects Blind Mode & ranks unseen papers
    # -------------------------------------------------------------------------
    # Agent has 0 votes -> cannot train on Owner's hidden votes while Blind Mode == True!
    with pytest.raises(ValidationError):
        service.compute_ai_ratings(review.id, agent.id)

    # Owner has 10 votes (5 include + 5 exclude) -> trains cleanly and scores all 14 articles!
    ratings_report = service.compute_ai_ratings(review.id, owner.id)
    assert ratings_report.trained_on_count == 10
    assert ratings_report.include_train_count == 5
    assert ratings_report.exclude_train_count == 5
    assert ratings_report.articles_rated_count == 14
    assert len(ratings_report.top_positive_terms) > 0
    assert len(ratings_report.top_negative_terms) > 0

    unseen_llm_1 = service.get_article(llm_ids[5], owner.id)
    unseen_marine_1 = service.get_article(marine_ids[5], owner.id)
    assert unseen_llm_1.ai_rating is not None
    assert unseen_marine_1.ai_rating is not None
    assert (unseen_llm_1.ai_rating * 2).is_integer()
    assert unseen_llm_1.ai_rating >= 3.5
    assert unseen_marine_1.ai_rating <= 2.0

    # Workbench filter by min_rating >= 3.5 returns the 7 LLM papers
    high_rated = service.query_workbench_articles(
        review.id,
        owner.id,
        WorkbenchFilterParams(min_rating=3.5, sort_by="rating_desc"),
    )
    assert len(high_rated) == 7

    # -------------------------------------------------------------------------
    # 4. Antigravity votes independently on all 14 articles (creating 2 intentional conflicts)
    # -------------------------------------------------------------------------
    agent_votes = [
        # Agree include on llm_ids[0..3] (4 articles) + llm_ids[5..6] (2 articles)
        *[
            {
                "article_id": aid,
                "decision": "include",
                "criteria_checks": {"CI-1": "pass"},
                "evidence_quote": "automated title and abstract screening",
            }
            for aid in [*llm_ids[:4], *llm_ids[5:]]
        ],
        # Intentional HARD CONFLICT on llm_ids[4]: Owner=include vs Agent=exclude
        {
            "article_id": llm_ids[4],
            "decision": "exclude",
            "exclusion_reason": "Secondary study / review",
            "criteria_checks": {"CI-1": "fail"},
            "evidence_quote": "PRISMA systematic reviews",
        },
        # Agree exclude on marine_ids[0..3] (4 articles) + marine_ids[5..6] (2 articles)
        *[
            {
                "article_id": aid,
                "decision": "exclude",
                "exclusion_reason": "Out of scope",
                "criteria_checks": {"CE-1": "fail"},
                "evidence_quote": "coral reef plankton",
            }
            for aid in [*marine_ids[:4], *marine_ids[5:]]
        ],
        # Intentional MAYBE CONFLICT on marine_ids[4]: Owner=exclude vs Agent=maybe
        {
            "article_id": marine_ids[4],
            "decision": "maybe",
            "notes": "Unclear whether methodology section uses ML.",
        },
    ]
    service.submit_screening_decisions(
        review.id, agent.id, stage=ScreeningStage.TIAB, decisions=agent_votes
    )

    # Owner finishes voting on the remaining 4 articles (agreeing with Agent on all 4)
    service.submit_screening_decisions(
        review.id,
        owner.id,
        stage=ScreeningStage.TIAB,
        decisions=[
            {"article_id": llm_ids[5], "decision": "include"},
            {"article_id": llm_ids[6], "decision": "include"},
            {"article_id": marine_ids[5], "decision": "exclude", "exclusion_reason": "Out of scope"},
            {"article_id": marine_ids[6], "decision": "exclude", "exclusion_reason": "Out of scope"},
        ],
    )

    # -------------------------------------------------------------------------
    # 5. Unblind (`Blind Mode: OFF`) -> Unanimous auto-promotion + Conflicts + Cohen's Kappa
    # -------------------------------------------------------------------------
    service.set_blind_mode(review.id, owner.id, False)

    conflicts = service.get_conflicts(review.id, owner.id, stage=ScreeningStage.TIAB)
    assert len(conflicts) == 2
    conflict_types = {c.article.id: c.conflict_type for c in conflicts}
    assert conflict_types[llm_ids[4]] == "hard_conflict"
    assert conflict_types[marine_ids[4]] == "maybe_conflict"

    stats = service.get_inter_rater_stats(review.id, owner.id, stage=ScreeningStage.TIAB)
    assert stats.total_conflicts_open == 2
    assert len(stats.pairs) == 1
    pair_stat = stats.pairs[0]
    assert pair_stat.overlapping_articles == 14
    assert pair_stat.agreements_count == 12
    assert pair_stat.conflicts_count == 2
    assert pair_stat.percent_agreement == pytest.approx(85.71, abs=0.05)
    assert pair_stat.cohens_kappa > 0.65
    assert pair_stat.landis_koch_interpretation in ("substantial", "almost_perfect")

    # Resolve the 2 TIAB conflicts: include llm_ids[4], exclude marine_ids[4]
    service.resolve_conflict(
        review.id,
        owner.id,
        article_id=llm_ids[4],
        stage=ScreeningStage.TIAB,
        decision="include",
    )
    service.resolve_conflict(
        review.id,
        owner.id,
        article_id=marine_ids[4],
        stage=ScreeningStage.TIAB,
        decision="exclude",
        exclusion_reason="Out of scope",
    )
    assert service.get_conflicts(review.id, owner.id, stage=ScreeningStage.TIAB) == []

    # -------------------------------------------------------------------------
    # 6. Full-Text Eligibility & Complete PRISMA 2020 Flow Verification
    # -------------------------------------------------------------------------
    # Now all 7 LLM papers are sought for Full-Text retrieval (`stage == 'fulltext'`) and all 7 Marine are TIAB excluded
    # Mark llm_ids[6] as PDF not retrieved
    service.mark_pdf_retrieval_status(
        review.id,
        owner.id,
        article_id=llm_ids[6],
        pdf_status=PdfStatus.NOT_RETRIEVED,
    )

    # Full-text exclude without exclusion_reason is rejected (PRISMA 2020 requirement)
    with pytest.raises(ValidationError):
        service.submit_screening_decisions(
            review.id,
            owner.id,
            stage=ScreeningStage.FULLTEXT,
            decisions=[{"article_id": llm_ids[5], "decision": "exclude"}],
        )

    # Screen remaining 6 retrieved full-text reports (Owner solo in fulltext stage -> auto-settles since Blind OFF):
    # 4 included + 2 excluded with specific reasons
    service.submit_screening_decisions(
        review.id,
        owner.id,
        stage=ScreeningStage.FULLTEXT,
        decisions=[
            *[{"article_id": aid, "decision": "include", "evidence_page": 4} for aid in llm_ids[:4]],
            {
                "article_id": llm_ids[4],
                "decision": "exclude",
                "exclusion_reason": "No empirical evaluation",
                "evidence_page": 7,
            },
            {
                "article_id": llm_ids[5],
                "decision": "exclude",
                "exclusion_reason": "Wrong outcome",
                "evidence_page": 5,
            },
        ],
    )

    prisma = service.get_prisma_report(review.id, owner.id)
    assert prisma.total_identified == 15
    assert prisma.duplicates_removed == 1
    assert prisma.records_screened == 14
    assert prisma.records_excluded_tiab == 7
    assert prisma.records_pending_tiab == 0
    assert prisma.reports_sought_for_retrieval == 7
    assert prisma.reports_not_retrieved == 1
    assert prisma.reports_assessed_for_eligibility == 6
    assert prisma.reports_excluded_fulltext_total == 2
    assert prisma.reports_excluded_fulltext_by_reason == {
        "No empirical evaluation": 1,
        "Wrong outcome": 1,
    }
    assert prisma.studies_included == 4
    assert "Studies included in review: 4" in prisma.markdown
