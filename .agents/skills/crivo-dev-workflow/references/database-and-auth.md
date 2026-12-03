# Database Schema (SQLite WAL), Authentication & RBAC Specification

## 1. SQLite Connection Invariants (`backend/crivo/db.py`)

Every SQLite connection opened by Crivo MUST execute on connect:

```sql
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;
```

Why: FastAPI (HTTP server for browser/Docker) and FastMCP (`stdio` server for Antigravity) access `crivo.db` concurrently as separate OS processes. `WAL` + `busy_timeout = 5000` prevents `database is locked` errors during simultaneous screening by humans and `agent:antigravity`.

## 2. Relational Schema (10 Core Tables)

Use UUIDv4 text primary keys (or deterministic IDs for system principals) and ISO-8601 UTC timestamps (`YYYY-MM-DDTHH:MM:SS.ffffff+00:00`).

1. **`users`**:
   - `id TEXT PRIMARY KEY`
   - `username TEXT NOT NULL UNIQUE COLLATE NOCASE`
   - `email TEXT NOT NULL UNIQUE COLLATE NOCASE`
   - `display_name TEXT NOT NULL`
   - `password_hash TEXT NOT NULL` (empty/locked hash allowed only for `is_system_agent = 1`)
   - `is_system_agent INTEGER NOT NULL DEFAULT 0` (`1` for `agent:antigravity`)
   - `is_local_owner INTEGER NOT NULL DEFAULT 0` (`1` for auto-bootstrapped local `Owner` used by MCP App)
   - `created_at TEXT NOT NULL`

2. **`reviews`**:
   - `id TEXT PRIMARY KEY`
   - `title TEXT NOT NULL`
   - `description TEXT NOT NULL DEFAULT ''`
   - `framework TEXT NOT NULL DEFAULT 'PICO'` (`PICO`, `PICOC`, `PECO`, `SPIDER`, `FREE`)
   - `framework_data TEXT NOT NULL DEFAULT '{}'` (JSON mapping dimensions to terms/descriptions for colored highlights)
   - `research_questions TEXT NOT NULL DEFAULT '[]'` (JSON `[{"id": "RQ-1", "question": "..."}]`)
   - `inclusion_criteria TEXT NOT NULL DEFAULT '[]'` (JSON `[{"code": "CI-1", "text": "..."}]`)
   - `exclusion_criteria TEXT NOT NULL DEFAULT '[]'` (JSON `[{"code": "CE-1", "text": "..."}]`)
   - `exclusion_reasons TEXT NOT NULL DEFAULT '[]'` (JSON list of standard + custom exclusion reason labels)
   - `labels_catalog TEXT NOT NULL DEFAULT '[]'` (JSON list of reusable tags)
   - `keywords_include TEXT NOT NULL DEFAULT '[]'` (JSON list of green highlight keywords)
   - `keywords_exclude TEXT NOT NULL DEFAULT '[]'` (JSON list of red highlight keywords)
   - `blind_mode INTEGER NOT NULL DEFAULT 1` (`1` = True Blind Mode ON, `0` = Blind OFF)
   - `created_by TEXT NOT NULL REFERENCES users(id)`
   - `created_at TEXT NOT NULL`
   - `updated_at TEXT NOT NULL`

3. **`review_members`**:
   - `review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE`
   - `user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE`
   - `role TEXT NOT NULL CHECK (role IN ('owner', 'collaborator', 'reviewer', 'viewer'))`
   - `added_at TEXT NOT NULL`
   - `PRIMARY KEY (review_id, user_id)`

4. **`search_batches`**:
   - `id TEXT PRIMARY KEY`
   - `review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE`
   - `source_name TEXT NOT NULL` (e.g., `PubMed`, `Scopus`, `IEEE Xplore`, `ACM`, `Web of Science`, `OpenAlex`)
   - `search_query TEXT NOT NULL DEFAULT ''`
   - `filename TEXT NOT NULL DEFAULT ''`
   - `file_format TEXT NOT NULL DEFAULT ''` (`ris`, `bib`, `enw`, `nbib`, `csv`, `mcp`)
   - `records_imported INTEGER NOT NULL DEFAULT 0`
   - `created_by TEXT NOT NULL REFERENCES users(id)`
   - `created_at TEXT NOT NULL`

5. **`articles`**:
   - `id TEXT PRIMARY KEY`
   - `review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE`
   - `batch_id TEXT REFERENCES search_batches(id) ON DELETE SET NULL`
   - `title TEXT NOT NULL`
   - `normalized_title TEXT NOT NULL DEFAULT ''`
   - `abstract TEXT NOT NULL DEFAULT ''`
   - `authors TEXT NOT NULL DEFAULT '[]'` (JSON list of strings)
   - `year INTEGER`
   - `journal TEXT NOT NULL DEFAULT ''`
   - `volume TEXT NOT NULL DEFAULT ''`
   - `issue TEXT NOT NULL DEFAULT ''`
   - `pages TEXT NOT NULL DEFAULT ''`
   - `doi TEXT`
   - `pmid TEXT`
   - `arxiv_id TEXT`
   - `url TEXT NOT NULL DEFAULT ''`
   - `language TEXT NOT NULL DEFAULT ''`
   - `publication_type TEXT NOT NULL DEFAULT ''`
   - `keywords TEXT NOT NULL DEFAULT '[]'` (JSON list)
   - `raw_payload TEXT NOT NULL DEFAULT '{}'` (JSON dict)
   - `dedup_status TEXT NOT NULL DEFAULT 'unique' CHECK (dedup_status IN ('unique', 'pending_duplicate', 'resolved_duplicate', 'not_duplicate'))`
   - `duplicate_of_id TEXT REFERENCES articles(id) ON DELETE SET NULL`
   - `duplicate_similarity REAL`
   - `ai_rating REAL` (`0.5`..`5.0`)
   - `stage TEXT NOT NULL DEFAULT 'screening' CHECK (stage IN ('screening', 'fulltext', 'included', 'excluded'))`
   - `consensus_tiab TEXT NOT NULL DEFAULT 'undecided' CHECK (consensus_tiab IN ('undecided', 'include', 'exclude', 'maybe'))`
   - `consensus_fulltext TEXT NOT NULL DEFAULT 'undecided' CHECK (consensus_fulltext IN ('undecided', 'include', 'exclude'))`
   - `consensus_exclusion_reason TEXT`
   - `labels TEXT NOT NULL DEFAULT '[]'` (JSON list)
   - `pdf_status TEXT NOT NULL DEFAULT 'none' CHECK (pdf_status IN ('none', 'uploaded', 'not_retrieved'))`
   - `created_at TEXT NOT NULL`

6. **`screening_decisions`**:
   - `id TEXT PRIMARY KEY`
   - `article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE`
   - `review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE`
   - `user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE`
   - `stage TEXT NOT NULL CHECK (stage IN ('tiab', 'fulltext'))`
   - `decision TEXT NOT NULL CHECK (decision IN ('include', 'exclude', 'maybe'))`
   - `exclusion_reason TEXT`
   - `criteria_checks TEXT NOT NULL DEFAULT '{}'` (JSON `{"CI-1": "pass", "CE-2": "fail"}`)
   - `labels TEXT NOT NULL DEFAULT '[]'` (JSON list)
   - `notes TEXT NOT NULL DEFAULT ''`
   - `evidence_quote TEXT NOT NULL DEFAULT ''`
   - `evidence_page INTEGER`
   - `updated_at TEXT NOT NULL`
   - `UNIQUE (article_id, user_id, stage)`

7. **`article_pdfs`**:
   - `id TEXT PRIMARY KEY`
   - `article_id TEXT NOT NULL UNIQUE REFERENCES articles(id) ON DELETE CASCADE`
   - `file_path TEXT NOT NULL`
   - `original_filename TEXT NOT NULL`
   - `source TEXT NOT NULL CHECK (source IN ('upload', 'unpaywall', 'openalex', 'europepmc', 'arxiv'))`
   - `page_count INTEGER NOT NULL DEFAULT 0`
   - `extracted_pages_json TEXT NOT NULL DEFAULT '[]'` (JSON list `[{"page": 1, "text": "..."}]`)
   - `created_at TEXT NOT NULL`

8. **`extraction_schemas`**:
   - `id TEXT PRIMARY KEY`
   - `review_id TEXT NOT NULL UNIQUE REFERENCES reviews(id) ON DELETE CASCADE`
   - `version INTEGER NOT NULL DEFAULT 1`
   - `fields_json TEXT NOT NULL DEFAULT '[]'`
   - `updated_at TEXT NOT NULL`

9. **`extractions`**:
   - `id TEXT PRIMARY KEY`
   - `article_id TEXT NOT NULL REFERENCES articles(id) ON DELETE CASCADE`
   - `review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE`
   - `user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE`
   - `is_consensus INTEGER NOT NULL DEFAULT 0`
   - `values_json TEXT NOT NULL DEFAULT '{}'`
   - `quality_total_score REAL`
   - `updated_at TEXT NOT NULL`
   - `UNIQUE (article_id, user_id, is_consensus)`

10. **`audit_log`**:
    - `id TEXT PRIMARY KEY`
    - `review_id TEXT REFERENCES reviews(id) ON DELETE CASCADE`
    - `user_id TEXT REFERENCES users(id) ON DELETE SET NULL`
    - `action TEXT NOT NULL`
    - `target_type TEXT NOT NULL`
    - `target_id TEXT NOT NULL`
    - `details_json TEXT NOT NULL DEFAULT '{}'`
    - `created_at TEXT NOT NULL`

## 3. Bootstrap Principals & RBAC Matrix (`backend/crivo/auth.py`)

On database initialization (`bootstrap_defaults`), ensure two idempotent principals exist:
1. **Local Owner (`is_local_owner = True`)**:
   - Default username: `owner` (configurable via `CRIVO_OWNER_USERNAME`), email: `owner@crivo.local`, password configurable via `CRIVO_OWNER_PASSWORD` (default `crivo-local-owner` for local dev).
   - Used automatically by MCP App `app-only` tools (`ui://crivo/app.html`) because isolated MCP App iframes have no persistent `localStorage` or cookies.
2. **System AI Reviewer (`is_system_agent = True`)**:
   - Username: `agent:antigravity`, email: `antigravity@crivo.agent`, `display_name = "Antigravity (AI Reviewer)"`.
   - Cannot log in via HTTP password form; acts exclusively through `FastMCP` model tools as an auditable reviewer (`role = 'reviewer'` when added to or acting on a review).

### Permission Matrix per Review Role

| Capability | `owner` | `collaborator` | `reviewer` (incl. `agent:antigravity`) | `viewer` |
| :--- | :---: | :---: | :---: | :---: |
| View review, protocol, progress & PRISMA | Yes | Yes | Yes | Yes |
| Vote in screening (`tiab` / `fulltext`) & extract data | Yes | Yes | Yes | No |
| Import batches, manage PDFs, resolve duplicates, run `Compute Ratings` | Yes | Yes | No* | No |
| Edit protocol, criteria, extraction form schema | Yes | Yes | No | No |
| Toggle `blind_mode` ON/OFF & resolve consensus conflicts | Yes | No | No | No |
| Manage team members (`add`/`role`/`remove`) & delete review | Yes | No | No | No |

*(Note: MCP tools explicitly authorized for `agent:antigravity` such as `import_articles` or `fetch_open_access_pdfs` validate membership or owner-initiated delegation while keeping screening votes strictly under `agent:antigravity`.)*

**Last-Owner Invariant**: Never allow removing or demoting the last `owner` of a review.

## 4. True Blind Mode Invariant

Whenever `review.blind_mode == True`:
- Screening queue queries, article detail responses, facet counters, and extraction views MUST filter `screening_decisions` and non-consensus `extractions` to `WHERE user_id = :caller_user_id`.
- `conflict` counts, peer reviewer vote breakdowns, and individual Cohen's Kappa matrices MUST be hidden/redacted until an `owner` toggles `blind_mode = False`.
