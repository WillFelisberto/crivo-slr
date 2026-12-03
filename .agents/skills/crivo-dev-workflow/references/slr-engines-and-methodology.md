# SLR Engines & Methodology Specification

## 1. Multi-Format Reference Parsers (`backend/crivo/parsers.py`)

Every import creates a `search_batches` record (`source_name`, `search_query`, `filename`, `file_format`, `records_imported`).

Supported formats:
- **`.ris`**: `rispy` mapping (`TI`/`T1` -> `title`, `AB`/`N2` -> `abstract`, `AU`/`A1` -> `authors`, `PY`/`Y1` -> `year`, `JO`/`JF`/`T2` -> `journal`, `DO` -> `doi`, `KW` -> `keywords`, `LA` -> `language`, `TY` -> `publication_type`).
- **`.bib` (BibTeX)**: `bibtexparser` stripping LaTeX braces `{}` and normalizing `author` (`" and "` split), `doi`, `year`, `journal`/`booktitle`, `keywords`.
- **`.enw` (EndNote Tagged)**: `%T` title, `%A` author, `%D` year, `%J`/`%B` journal, `%X` abstract, `%R` DOI, `%K` keywords, `%0` publication type.
- **`.nbib` / MEDLINE (PubMed)**: `PMID-`, `TI  -`, `AB  -`, `FAU -`/`AU  -`, `DP  -`, `JT  -`/`TA  -`, `LID -`/`AID -` (`[doi]`), `MH  -`/`OT  -`, `LA  -`, `PT  -` (handling multi-line continuation indents).
- **`.csv` / `.tsv`**: flexible case-insensitive header aliasing (`title`, `abstract`, `authors`, `year`, `journal`, `doi`, `pmid`, `arxiv_id`, `keywords`, `url`).

## 2. Deduplication Engine (`backend/crivo/dedup.py`)

1. **Identifier Normalization**:
   - `doi`: lowercase, strip `https://doi.org/`, `http://dx.doi.org/`, `doi:`, trailing punctuation/spaces.
   - `pmid`: digits only.
   - `arxiv_id`: lowercase, strip `arxiv:` prefix and version suffix (`v1`, `v2`) for matching.
   - `normalized_title`: lowercase, NFKD ASCII fold, strip punctuation/HTML tags, collapse whitespace.
2. **Pairwise Similarity Score (`0.0`–`1.0`)**:
   - Exact normalized `DOI` or `PMID` match -> `1.00` (`100%`).
   - Otherwise, candidate blocking + `rapidfuzz` weighted composite:
     `score = 0.70 * token_sort_ratio(title_a, title_b) + 0.15 * year_score + 0.15 * first_author_score`
     - Candidate pairs with `score >= 0.85` are flagged (`pending_duplicate`).
3. **Auto-Resolver (`auto_resolve_threshold = 0.98`)**:
   - Automatically resolves pairs with exact `DOI`/`PMID` or `similarity >= 0.98`.
   - **Survivor Selection**: keep the record with highest completeness score (`has_pdf * 4 + len(abstract) > 0 * 3 + has_doi * 2 + len(keywords) > 0 * 1`, tie-breaker earliest `created_at`), merging missing metadata (`doi`, `pmid`, `abstract`, `keywords`) into the survivor and marking duplicates `dedup_status = 'resolved_duplicate'`, `duplicate_of_id = survivor.id`.

## 3. Local ML `Compute Ratings` (`backend/crivo/ratings.py`)

- **Activation**: requires at least **10 labeled screening decisions** (`include` + `exclude`, with at least 2 of each class; `maybe` excluded from training labels).
- **Pipeline**:
  - Feature text: `f"{title} {title} {keywords_joined} {abstract}"` (title upweighted 2x).
  - `TfidfVectorizer(ngram_range=(1, 2), max_features=5000, sublinear_tf=True, stop_words='english')` (falling back gracefully on multilingual corpora).
  - `LogisticRegression(class_weight='balanced', C=1.0, max_iter=500)`.
- **Star Mapping**:
  - Predict inclusion probability $p \in [0, 1]$ for every non-duplicate article in the review.
  - Quantize to **half-star steps** in $[0.5, 5.0]$:
    `stars = max(0.5, min(5.0, round((0.5 + 4.5 * p) * 2) / 2))`

## 4. PDF Full-Text & Open Access Retrieval (`backend/crivo/pdf_manager.py`)

- **Per-Page Text Extraction**: `PyMuPDF` (`fitz.open`) extracts text per 1-based page (`[{"page": 1, "text": "..."}]`) stored in `article_pdfs.extracted_pages_json` so `get_article_fulltext` lets `agent:antigravity` cite exact page numbers (`evidence_page`).
- **Free Open Access Waterfall**:
  1. `arXiv` direct PDF (`https://arxiv.org/pdf/{arxiv_id}.pdf`) if `arxiv_id` present.
  2. `Unpaywall` (`https://api.unpaywall.org/v2/{doi}?email=...`) `best_oa_location.url_for_pdf`.
  3. `OpenAlex` (`https://api.openalex.org/works/https://doi.org/{doi}`) `open_access.oa_url`.
  4. `Europe PMC` (`https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=DOI:...&format=json`).

## 5. Structured Extraction & Quality Templates (`backend/crivo/service.py`)

Built-in 1-click schema templates:
1. **Standard SLR Extraction Matrix**: Study Objective, Study Design, Domain/Context, Sample/Dataset, Intervention/Method, Main Findings, Limitations.
2. **Kitchenham Quality Assessment Checklist (SE/CS)**: scored items (`Yes = 1.0`, `Partially = 0.5`, `No = 0.0`) with automatic `quality_total_score` sum and configurable cutoff.
3. **Cochrane RoB 2 Simplified (Health)**: Randomization, Deviations from Intervention, Missing Outcome Data, Outcome Measurement, Selective Reporting + Overall Risk (`Low`, `Some concerns`, `High`).

## 6. Inter-Rater Statistics & PRISMA 2020 (`backend/crivo/analytics.py`)

- **Cohen's Kappa ($\kappa$)**:
  - Computed across articles jointly decided (`include` vs `exclude`, or 3-class including `maybe`) by any pair of reviewers `(user_a, user_b)`, including `(human, agent:antigravity)`.
  - Formula: $\kappa = \frac{p_o - p_e}{1 - p_e}$ (handling $p_e = 1.0 \Rightarrow \kappa = 1.0$).
  - **Landis & Koch (1977)** interpretation bands: `< 0.00` (`poor`), `0.00–0.20` (`slight`), `0.21–0.40` (`fair`), `0.41–0.60` (`moderate`), `0.61–0.80` (`substantial`), `0.81–1.00` (`almost_perfect`).
- **PRISMA 2020 Flow Counts**:
  - *Identification*: records per `search_batch` (`databases`), total identified, duplicates removed (`resolved_duplicate`).
  - *Screening*: records screened (`unique` + `not_duplicate`), records excluded at Title/Abstract (`consensus_tiab = 'exclude'`), reports sought for retrieval (`stage IN ('fulltext', 'included', 'excluded')` post-TIAB include), reports not retrieved (`pdf_status = 'not_retrieved'`).
  - *Eligibility & Included*: reports assessed for eligibility, full-text reports excluded **grouped by `consensus_exclusion_reason`**, total studies included in review (`stage = 'included'`).


## 7. Extended Methodological Parity (Issues #5, #11 & #12)

- **Bulk PDF Auto-Matcher (`pdf_manager.py`)**: matches multi-file PDF uploads automatically via normalized `DOI`/`PMID`/`arXiv` extracted from PDF text/filename, falling back to `rapidfuzz` title similarity (`>= 0.85`).
- **Evidence Page Auto-Locator (`pdf_manager.py`)**: locates exact 1-based `evidence_page` inside `extracted_pages_json` whenever an `evidence_quote` is submitted, powering *Click-to-Evidence* PDF jumping in the UI.
- **4 Built-in Extraction & Quality Templates (`extraction.py`)**: Standard SLR Matrix (`slr_matrix`), Kitchenham SE Checklist (`kitchenham_qa`), Cochrane RoB 2 (`cochrane_rob2`), and **Newcastle-Ottawa Scale (`newcastle_ottawa`, 0–9★)**, plus `.csv`/`.json` Extraction Matrix export.
- **XML Parser, Snowballing, Quorum/Pilot, PRISMA-S & Backup (Subtask 5B / Issue #11)**:
  - `.xml` parser for PubMed XML and EndNote XML.
  - OpenAlex *backward* (referenced works) and *forward* (citing works) *Snowballing* tracked under PRISMA 2020's *Identification via other methods (Citation searching)* branch.
  - Configurable `required_reviewers` quorum (e.g., 2 votes settle consensus on 3+ member teams, with 3rd reviewer acting as *Tie-Breaker*) and reproducible `Calibration Sample` pilot batches.
  - Automatic **PRISMA-S** search strategy appendix table and full portable `.crivo.json` / `.zip` Review Backup & Restore.
