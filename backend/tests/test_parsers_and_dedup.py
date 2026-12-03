"""Unit tests for Subtask 3: Multi-format parsers (.ris, .bib, .enw, .nbib, .csv/.tsv), Search Batches, RapidFuzz deduplication, Auto-Resolver, and side-by-side resolution."""

from __future__ import annotations

from pathlib import Path

import pytest

from crivo.auth import AuthService, PermissionDeniedError
from crivo.config import CrivoSettings
from crivo.db import Database
from crivo.dedup import (
    extract_first_author_surname,
    normalize_arxiv_id,
    normalize_doi,
    normalize_pmid,
    normalize_title,
)
from crivo.models import (
    DedupStatus,
    ReferenceFormat,
    ReviewCreateRequest,
    ReviewRole,
    UserRegisterRequest,
)
from crivo.parsers import parse_references
from crivo.service import CrivoService


@pytest.fixture
def slr_env(tmp_path: Path) -> tuple[CrivoService, AuthService, Path]:
    settings = CrivoSettings.from_env(data_dir=tmp_path / "crivo_subtask3")
    db = Database(settings.db_path)
    db.init_schema()
    auth = AuthService(db, settings)
    auth.bootstrap_defaults()
    service = CrivoService(db, settings, auth)
    return service, auth, tmp_path


def test_identifier_title_and_author_normalizers() -> None:
    assert normalize_doi("https://doi.org/10.1109/TSE.2025.998877.") == "10.1109/tse.2025.998877"
    assert normalize_doi("DOI: 10.1056/NEJMoa2401234") == "10.1056/nejmoa2401234"
    assert normalize_doi("not-a-doi") is None

    assert normalize_pmid("PMID: 38901234") == "38901234"
    assert normalize_pmid("https://pubmed.ncbi.nlm.nih.gov/38901234/") == "38901234"
    assert normalize_pmid("ABC") is None

    assert normalize_arxiv_id("https://arxiv.org/pdf/2405.12345v3.pdf") == "2405.12345"
    assert normalize_arxiv_id("10.48550/arXiv.2405.12345v1") == "2405.12345"
    assert normalize_arxiv_id("arXiv:2310.00999") == "2310.00999"

    assert (
        normalize_title("Revisão Sistemática com <i>Large Language Models</i>: {Um} Estudo!")
        == "revisao sistematica com large language models um estudo"
    )

    assert extract_first_author_surname(["Silva, Willian de Souza"]) == "silva"
    assert extract_first_author_surname(["Willian de Souza Silva"]) == "silva"
    assert extract_first_author_surname(["Silva WS", "Chen M"]) == "silva"


def test_all_five_reference_parsers_and_exporters_roundtrip(
    slr_env: tuple[CrivoService, AuthService, Path],
) -> None:
    service, auth, tmp_path = slr_env
    owner = auth.get_local_owner()
    agent = auth.get_system_agent()
    review = service.create_review(
        owner.id, ReviewCreateRequest(title="Multi-Format Import Test")
    )

    # 1. RIS (Scopus / Zotero style)
    ris_sample = """TY  - JOUR
TI  - Automated Title and Abstract Screening with Large Language Models
AU  - Silva, Willian
AU  - Santos, Mariana
AB  - We evaluate LLM screening accuracy across ten Cochrane and Kitchenham reviews.
PY  - 2025
JO  - Journal of Systems and Software
VL  - 210
IS  - 4
SP  - 112
EP  - 128
DO  - https://doi.org/10.1016/j.jss.2025.112128
KW  - systematic review
KW  - large language models
LA  - English
ER  - 
"""
    res_ris = service.import_reference_content(
        review.id,
        owner.id,
        content=ris_sample,
        filename="scopus.ris",
        source_name="Scopus",
        search_query='TITLE-ABS-KEY("systematic review" AND "LLM")',
        run_dedup=False,
    )
    assert res_ris.imported_count == 1
    assert res_ris.batch.file_format == ReferenceFormat.RIS

    # 2. BibTeX (ACM / arXiv style)
    bib_sample = """@inproceedings{chen2025rob,
  title = {Zero-Shot {Risk} of {Bias} Assessment in Clinical Trials},
  author = {Chen, Mei and Almeida, Lucas},
  booktitle = {Proceedings of ACM FAccT},
  year = {2025},
  pages = {45--58},
  eprint = {2502.09876v2},
  archivePrefix = {arXiv},
  keywords = {risk of bias; clinical trials; NLP},
  abstract = {Evaluating RoB 2 domains with calibrated evidence quotes.}
}
"""
    res_bib = service.import_reference_content(
        review.id,
        owner.id,
        content=bib_sample,
        filename="acm.bib",
        source_name="ACM Digital Library",
        run_dedup=False,
    )
    assert res_bib.imported_count == 1
    assert res_bib.batch.file_format == ReferenceFormat.BIB

    # 3. EndNote .enw (Google Scholar style with multi-line abstract)
    enw_sample = """%0 Journal Article
%T Active Learning Stopping Criteria in Technology-Assisted Reviews
%A Muller, Hans
%A Costa, Beatriz
%D 2024
%J Information Retrieval Journal
%V 27
%N 2
%P 201-225
%R 10.1007/s10791-024-09400-1
%K active learning
%K stopping rules
%X Reliable recall estimation remains critical
when screening medical systematic reviews.
"""
    res_enw = service.import_reference_content(
        review.id,
        owner.id,
        content=enw_sample,
        filename="scholar.enw",
        source_name="Google Scholar",
        run_dedup=False,
    )
    assert res_enw.imported_count == 1
    assert res_enw.batch.file_format == ReferenceFormat.ENW

    # 4. PubMed MEDLINE .nbib
    nbib_sample = """PMID- 39112233
OWN - NLM
TI  - Semaglutide and Cardiovascular Outcomes in Obesity
      Without Diabetes.
FAU - Lincoff, A Michael
AU  - Lincoff AM
FAU - Ryan, Donna H
AU  - Ryan DH
LA  - eng
PT  - Journal Article
PT  - Randomized Controlled Trial
JT  - The New England journal of medicine
TA  - N Engl J Med
DP  - 2024 Nov
VI  - 389
IP  - 24
PG  - 2221-2232
LID - 10.1056/NEJMoa2307563 [doi]
AB  - In patients with preexisting cardiovascular disease and overweight or
      obesity, weekly subcutaneous semaglutide reduced MACE by 20%.
MH  - Humans
MH  - *Obesity/drug therapy
OT  - GLP-1
"""
    res_nbib = service.import_reference_content(
        review.id,
        owner.id,
        content=nbib_sample,
        filename="pubmed_export.nbib",
        source_name="PubMed",
        run_dedup=False,
    )
    assert res_nbib.imported_count == 1
    assert res_nbib.batch.file_format == ReferenceFormat.NBIB

    # 5. Scopus-style CSV file on disk encoded in CP1252 (Windows legacy encoding resilience)
    csv_file = tmp_path / "ieee_scopus_legacy.csv"
    csv_content = (
        "Document Title;Authors;Publication Year;Source title;DOI;Abstract;Author Keywords\n"
        "Revisão de Escopo sobre Agentes MCP;Oliveira, João; Ferreira, Ana;2026;SBES;10.5753/sbes.2026.01;"
        "Análise empírica de protocolos MCP em engenharia de software.;MCP; Agentes\n"
    )
    csv_file.write_bytes(csv_content.encode("cp1252"))
    res_csv = service.import_reference_file(
        review.id,
        owner.id,
        file_path=csv_file,
        source_name="SBC / IEEE CSV",
        run_dedup=False,
    )
    assert res_csv.imported_count == 1
    assert res_csv.batch.file_format == ReferenceFormat.CSV

    # 6. Direct MCP injection by `agent:antigravity`
    res_mcp = service.import_articles_direct(
        review.id,
        agent.id,
        source_name="OpenAlex MCP",
        search_query="snowballing:W2991234",
        articles=[
            {
                "title": "Forward Snowballing Automation via Citation Graphs",
                "authors": ["Nakamura, Kenji"],
                "year": 2026,
                "journal": "Scientometrics",
                "doi": "10.1007/s11192-026-05001-z",
                "abstract": "Evaluating OpenAlex citation completeness.",
            }
        ],
        run_dedup=False,
    )
    assert res_mcp.imported_count == 1
    assert res_mcp.batch.file_format == ReferenceFormat.MCP

    # Human Viewer/Reviewer cannot import batches
    viewer = auth.register_user(
        UserRegisterRequest(
            username="viewer_only",
            email="viewer@slr.org",
            display_name="Viewer",
            password="Password!123",
        )
    )
    auth.add_review_member(review.id, owner.id, viewer.username, ReviewRole.VIEWER)
    with pytest.raises(PermissionDeniedError):
        service.import_reference_content(
            review.id, viewer.id, content=ris_sample, source_name="Blocked"
        )

    batches = service.list_search_batches(review.id, owner.id)
    assert len(batches) == 6
    all_articles = service.list_articles(review.id, owner.id)
    assert len(all_articles) == 6

    # Verify parsed fields on BibTeX arXiv & PubMed NBIB records
    by_year_journal = {a.source_key if hasattr(a, "source_key") else a.title: a for a in all_articles}
    rob_art = by_year_journal["Zero-Shot Risk of Bias Assessment in Clinical Trials"]
    assert rob_art.arxiv_id == "2502.09876"
    assert rob_art.pages == "45-58"

    pubmed_art = by_year_journal[
        "Semaglutide and Cardiovascular Outcomes in Obesity Without Diabetes"
    ]
    assert pubmed_art.pmid == "39112233"
    assert pubmed_art.doi == "10.1056/nejmoa2307563"
    assert pubmed_art.publication_type == "Randomized Controlled Trial"
    assert "GLP-1" in pubmed_art.keywords

    # Round-trip exporters (.ris, .bib, .csv)
    exported_ris = service.export_review_articles(review.id, owner.id, export_format="ris")
    _, reparsed_ris, _ = parse_references(exported_ris, filename="out.ris")
    assert len(reparsed_ris) == 6

    exported_bib = service.export_review_articles(review.id, owner.id, export_format="bib")
    _, reparsed_bib, _ = parse_references(exported_bib, filename="out.bib")
    assert len(reparsed_bib) == 6

    exported_csv = service.export_review_articles(review.id, owner.id, export_format="csv")
    _, reparsed_csv, _ = parse_references(exported_csv, filename="out.csv")
    assert len(reparsed_csv) == 6


def test_smart_deduplication_enrichment_auto_resolver_and_manual_comparator(
    slr_env: tuple[CrivoService, AuthService, Path],
) -> None:
    service, auth, _ = slr_env
    owner = auth.get_local_owner()
    review = service.create_review(
        owner.id, ReviewCreateRequest(title="Deduplication Precision Benchmark")
    )

    # Batch 1 (PubMed): has PMID + Keywords, NO DOI, short/missing abstract on Paper A
    service.import_articles_direct(
        review.id,
        owner.id,
        source_name="PubMed",
        run_dedup=False,
        articles=[
            {
                # Paper A (copy 1 - sparse abstract, has PMID)
                "title": "Deep Learning for Automated Diabetic Retinopathy Screening in Primary Care",
                "authors": ["Abramoff, Michael D", "Lavin, Philip T"],
                "year": 2024,
                "journal": "NPJ Digital Medicine",
                "pmid": "38001122",
                "keywords": ["Diabetic Retinopathy", "Primary Care"],
                "abstract": "",
            },
            {
                # Paper B (copy 1 - Online-First 2025, no DOI)
                "title": "Transformer Architectures for Clinical Named Entity Recognition: A Systematic Benchmark",
                "authors": ["Souza, Willian", "Ferreira, Clara"],
                "year": 2025,
                "journal": "Journal of Biomedical Informatics",
                "abstract": "Comprehensive evaluation across five clinical NER corpora.",
            },
            {
                # Paper C (Unique study)
                "title": " Federated Learning Privacy Guarantees in Multi-Hospital Chest X-Ray Classification",
                "authors": ["Kim, Jihoon"],
                "year": 2025,
                "doi": "10.1038/s41746-025-00999-1",
                "abstract": "Differential privacy evaluation in radiology.",
            },
        ],
    )

    # Batch 2 (Scopus): has Paper A with rich abstract + DOI + same PMID, Paper B print issue 2026 (~95.5% fuzzy), plus exact DOI duplicate of Paper C
    dedup_on_import = service.import_articles_direct(
        review.id,
        owner.id,
        source_name="Scopus",
        run_dedup=True,
        auto_resolve_duplicates=False,
        articles=[
            {
                # Paper A (copy 2 - rich abstract + DOI + same PMID -> 100% match, richer survivor!)
                "title": "Deep learning for automated diabetic retinopathy screening in primary care.",
                "authors": ["Abramoff MD", "Lavin PT"],
                "year": 2024,
                "journal": "npj Digital Medicine",
                "doi": "10.1038/s41746-024-01001-x",
                "pmid": "38001122",
                "keywords": ["Deep Learning"],
                "abstract": (
                    "Autonomous AI diagnostic systems enable point-of-care diabetic retinopathy "
                    "screening with high sensitivity and specificity in prospective clinical workflows."
                ),
            },
            {
                # Paper B (copy 2 - Print year 2026 vs 2025, no DOI -> 0.70*1.0 + 0.15*0.70 + 0.15*1.0 = 0.955 = 95.5%)
                "title": "Transformer architectures for clinical named entity recognition - a systematic benchmark",
                "authors": ["Willian Souza", "Clara Ferreira"],
                "year": 2026,
                "journal": "Journal of Biomedical Informatics",
                "doi": "10.1016/j.jbi.2026.104555",
                "abstract": "Comprehensive evaluation across five clinical NER corpora with error taxonomy.",
            },
            {
                # Paper C (copy 2 - exact DOI match with slightly tweaked punctuation)
                "title": "Federated Learning Privacy Guarantees in Multi-Hospital Chest X-Ray Classification",
                "authors": ["Kim, J."],
                "year": 2025,
                "doi": "https://doi.org/10.1038/S41746-025-00999-1",
                "abstract": "",
            },
        ],
    ).deduplication

    assert dedup_on_import is not None
    assert dedup_on_import.total_scanned == 6
    assert dedup_on_import.auto_resolved_count == 0
    assert dedup_on_import.pending_duplicates_count == 3

    candidates_before = service.list_duplicate_candidates(review.id, owner.id)
    assert len(candidates_before) == 3
    assert candidates_before[0].similarity_pct == 100.0

    # Click "Auto-Resolver Duplicatas" (>= 98% or exact DOI/PMID)
    auto_report = service.auto_resolve_duplicates(review.id, owner.id, threshold=0.98)
    assert auto_report.auto_resolved_count == 2  # Paper A (exact PMID) & Paper C (exact DOI)
    assert auto_report.pending_duplicates_count == 1  # Paper B (~95.5% stays for human review!)
    assert auto_report.resolved_total_in_review == 2

    # Verify Survivor Enrichment on Paper A: Scopus record survived AND inherited PubMed keywords + PMID!
    active_articles = service.list_articles(review.id, owner.id)
    paper_a_survivors = [
        a for a in active_articles if "diabetic retinopathy" in a.normalized_title
    ]
    assert len(paper_a_survivors) == 1
    surv_a = paper_a_survivors[0]
    assert surv_a.doi == "10.1038/s41746-024-01001-x"
    assert surv_a.pmid == "38001122"
    assert len(surv_a.abstract) > 60
    assert {"Deep Learning", "Diabetic Retinopathy", "Primary Care"}.issubset(
        set(surv_a.keywords)
    )

    # Inspect remaining side-by-side manual candidate (Paper B: ~95.5%)
    remaining_pairs = service.list_duplicate_candidates(review.id, owner.id)
    assert len(remaining_pairs) == 1
    pair_b = remaining_pairs[0]
    assert 85.0 <= pair_b.similarity_pct < 98.0
    assert pair_b.match_reason == "fuzzy_metadata"

    # First test marking a candidate as `not_duplicate` -> preserved across re-runs!
    marked_not_dup = service.resolve_duplicate_pair(
        review.id,
        owner.id,
        duplicate_article_id=pair_b.duplicate.id,
        action="not_duplicate",
    )
    assert marked_not_dup.dedup_status == DedupStatus.NOT_DUPLICATE
    assert service.list_duplicate_candidates(review.id, owner.id) == []

    rerun = service.auto_resolve_duplicates(review.id, owner.id)
    assert rerun.pending_duplicates_count == 0
    assert rerun.unique_remaining_count == 4

    # Now explicitly confirm duplicate between the two Paper B copies, choosing the 2026 DOI copy as survivor
    confirmed_surv = service.resolve_duplicate_pair(
        review.id,
        owner.id,
        duplicate_article_id=pair_b.duplicate.id,
        action="confirm_duplicate",
        keep_article_id=pair_b.survivor.id,
    )
    assert confirmed_surv.doi == "10.1016/j.jbi.2026.104555"

    # Total non-duplicate corpus in review is now exactly 3 unique studies (A, B, C)!
    detail = service.get_review(review.id, owner.id)
    assert detail.total_articles == 3
