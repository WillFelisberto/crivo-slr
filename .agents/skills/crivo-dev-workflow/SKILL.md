---
name: crivo-dev-workflow
description: >-
  Complete engineering runbook, domain specification, and subtask workflow for
  developing Crivo (crivo-slr) — an open-source Rayyan-inspired Systematic
  Literature Review (SLR) and Scoping Review platform with FastAPI, FastMCP,
  SQLite WAL, and hybrid React + MCP App UI. Use whenever implementing, testing,
  debugging, or extending any backend, frontend, MCP tool, parser, ML rating,
  PDF/extraction, or plugin feature in the crivo-slr repository.
---

# Crivo (`crivo-slr`) — Development & Architecture Skill

Use this skill to execute roadmap subtasks consistently, preserve non-negotiable domain invariants (such as **True Blind Mode**, **SQLite WAL concurrency**, and **Rayyan Pro feature parity**), and load detailed module specifications on demand.

## 1. Incremental Subtask Execution Protocol

Always advance **one Subtask at a time** synchronized with GitHub Issues (`WillFelisberto/crivo-slr`, currently #1–#41):

1. **Check Current State**:
   - Inspect [ROADMAP.md](../../../ROADMAP.md) and open GitHub issues:
     `gh issue list --repo WillFelisberto/crivo-slr --state open`
   - Read the target issue body before coding:
     `gh issue view <N> --repo WillFelisberto/crivo-slr`
2. **Load Only Relevant Reference Specs (Progressive Disclosure)**:
   - Database schema, SQLite WAL pragmas, JWT auth, local `Owner` + `agent:antigravity` bootstrap, RBAC & Blind Mode:
     [database-and-auth.md](./references/database-and-auth.md)
   - Parsers (`.ris`/`.bib`/`.enw`/`.nbib`/`.csv`), Deduplication (`rapidfuzz`), `Compute Ratings` (`TF-IDF + LogisticRegression`), PDF/OA retrieval (`PyMuPDF`), Extraction/Quality (Kitchenham/RoB 2), Cohen's Kappa ($\kappa$) & PRISMA 2020:
     [slr-engines-and-methodology.md](./references/slr-engines-and-methodology.md)
   - Hybrid transport (`REST JWT` <-> `MCP App`), Rayyan Workbench (15+ facets, Split H/V, Highlights, Keyboard shortcuts), `ui://crivo/app.html` CSP/1 MiB limits, and Windows `uv` plugin packaging:
     [hybrid-mcp-app-and-ui.md](./references/hybrid-mcp-app-and-ui.md)
3. **Implement & Verify**:
   - **Backend (`backend/`)**: manage dependencies exclusively via `uv` and run tests:
     `uv run --directory backend pytest -v`
   - **Frontend (`frontend/`)** *(Subtasks 7–10)*: verify strict TypeScript and Vite builds:
     `npm --prefix frontend run build`
4. **Close the Subtask**:
   - Mark `- [x]` on the completed Subtask in [ROADMAP.md](../../../ROADMAP.md).
   - Commit referencing the GitHub issue so pushing closes it automatically:
     `git commit -m "feat(<scope>): <summary> (Closes #<N>)"`
     `git push origin main`
   - Summarize deliverables in **PT-BR** and ask the user before starting Subtask `N+1`.

## 2. Core Repository Layout

```text
crivo-slr/
├── AGENTS.md                       # Always-on workspace rules
├── ROADMAP.md                      # incremental subtasks (#1..#41)
├── docs/ARCHITECTURE.md            # High-level architecture overview
├── .agents/skills/crivo-dev-workflow/
│   ├── SKILL.md                    # This runbook
│   └── references/                 # Detailed technical specs loaded on demand
├── backend/
│   ├── pyproject.toml              # uv project config & dependencies
│   ├── crivo/
│   │   ├── config.py               # Env vars, data dir, JWT secret, bootstrap config
│   │   ├── models.py               # Pydantic v2 domain & DTO schemas
│   │   ├── db.py                   # SQLite WAL connection manager + 10-table schema + audit_log
│   │   ├── auth.py                 # bcrypt, PyJWT, local Owner + agent:antigravity bootstrap, RBAC
│   │   ├── parsers.py              # RIS, BibTeX, EndNote (.enw), MEDLINE (.nbib), CSV import/export
│   │   ├── dedup.py                # Exact (DOI/PMID/arXiv) + RapidFuzz similarity + Auto-Resolver
│   │   ├── ratings.py              # Local ML Compute Ratings (TF-IDF + LogisticRegression -> 0.5-5.0★)
│   │   ├── pdf_manager.py          # PDF storage, PyMuPDF per-page extraction, OA retrieval
│   │   ├── analytics.py            # 15+ live facets, Cohen's Kappa, PRISMA 2020 flow counts
│   │   ├── service.py              # Unified domain service enforcing True Blind Mode
│   │   ├── api.py                  # FastAPI HTTP REST server (Web / Docker)
│   │   └── mcp_server.py           # FastMCP stdio server (Agent tools + App-only tools + UI resource)
│   └── tests/                      # Comprehensive pytest suite per subtask
├── frontend/                       # React + TypeScript + Vite + Tailwind + @modelcontextprotocol/ext-apps
└── plugin/                         # Antigravity plugin template (-> ~/.gemini/config/plugins/crivo-slr)
```
