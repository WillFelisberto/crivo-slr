# Arquitetura Detalhada — `Crivo` (`crivo-slr`)

Especificação técnica consolidada para construção incremental do **Crivo** ao longo das Subtasks `#1` a `#10`.

---

## 1. Visão Geral Híbrida

```mermaid
flowchart TB
    subgraph Surfaces["Frontend Único React + TypeScript + Tailwind (i18n PT-BR / EN)"]
        WebApp["Web App Multi-Usuário (Navegador / Docker - Auth JWT)"]
        McpPane["Painel Antigravity (MCP App ui://crivo/app.html - Auto Owner Session)"]
    end

    subgraph Server["Backend Python (uv)"]
        API["FastAPI REST (/api/* + JWT + Upload PDF/Referencias)"]
        MCP["FastMCP Server (Tools do Agente + App-Only Tools + UI Resource)"]
        Engine["Crivo Core Engine"]
    end

    subgraph Modules["Submódulos do Crivo Core"]
        M1["Parsers (.ris, .bib, .enw, .nbib, .csv) + Exportadores"]
        M2["Deduplicação (DOI/PMID Exato + RapidFuzz + Auto-Resolver)"]
        M3["ML Compute Ratings (TF-IDF + Regressão Logística 0.5-5.0★)"]
        M4["PDF Manager (Upload + PyMuPDF + Auto-Retrieve Unpaywall/OpenAlex/PMC/arXiv)"]
        M5["Blind Guard + Conflitos + Kappa de Cohen + PRISMA 2020"]
    end

    Storage[("SQLite WAL (crivo.db) + Diretório PDFs")]
    Agent["Antigravity (2º Revisor Cego + Extrator + Buscador de Bases)"]

    WebApp -- "HTTP / Bearer JWT" --> API
    McpPane -- "MCP Apps SDK (callServerTool / updateModelContext / sendMessage)" --> MCP
    Agent -- "MCP Protocol (stdio)" --> MCP
    API --> Engine
    MCP --> Engine
    Engine --> M1 & M2 & M3 & M4 & M5
    Engine --> Storage
```

---

## 2. Modelo de Dados Relacional (SQLite WAL)

Principais tabelas em `backend/crivo/db.py`:

1. **`users`**: `id`, `username`, `email`, `display_name`, `password_hash`, `is_system_agent` (`bool` — `True` para `agent:antigravity`), `is_local_owner` (`bool`), `created_at`.
2. **`reviews`**: `id`, `title`, `description`, `framework` (`PICO` | `PICOC` | `PECO` | `SPIDER` | `FREE`), `framework_data` (JSON com termos por dimensão para highlight colorido), `research_questions` (JSON `[{"id": "RQ1", "question": "..."}]`), `inclusion_criteria` (JSON `[{"code": "CI-1", "text": "..."}]`), `exclusion_criteria` (JSON `[{"code": "CE-1", "text": "..."}]`), `exclusion_reasons` (JSON list), `labels_catalog` (JSON list), `keywords_include` (JSON list), `keywords_exclude` (JSON list), `blind_mode` (`bool`, default `True`), `created_by`, `created_at`, `updated_at`.
3. **`review_members`**: `review_id`, `user_id`, `role` (`owner` | `collaborator` | `reviewer` | `viewer`), `added_at`.
4. **`search_batches`**: `id`, `review_id`, `source_name` (ex.: `PubMed`, `Scopus`, `IEEE Xplore`, `OpenAlex`), `search_query`, `filename`, `file_format`, `records_imported`, `created_by`, `created_at`.
5. **`articles`**: `id`, `review_id`, `batch_id`, `title`, `normalized_title`, `abstract`, `authors` (JSON list), `year`, `journal`, `volume`, `issue`, `pages`, `doi`, `pmid`, `arxiv_id`, `url`, `language`, `publication_type`, `keywords` (JSON list), `raw_payload` (JSON), `dedup_status` (`unique` | `pending_duplicate` | `resolved_duplicate` | `not_duplicate`), `duplicate_of_id`, `duplicate_similarity` (`float`), `ai_rating` (`float`, `0.5`..`5.0`), `stage` (`screening` | `fulltext` | `included` | `excluded`), `consensus_tiab` (`undecided` | `include` | `exclude` | `maybe`), `consensus_fulltext` (`undecided` | `include` | `exclude`), `consensus_exclusion_reason`, `labels` (JSON list), `pdf_status` (`none` | `uploaded` | `not_retrieved`), `created_at`.
6. **`screening_decisions`**: `id`, `article_id`, `review_id`, `user_id`, `stage` (`tiab` | `fulltext`), `decision` (`include` | `exclude` | `maybe`), `exclusion_reason`, `criteria_checks` (JSON `{"CI-1": "pass", "CE-2": "fail"}`), `labels` (JSON list), `notes`, `evidence_quote`, `evidence_page` (`int`, nullable), `updated_at` — `UNIQUE(article_id, user_id, stage)`.
7. **`article_pdfs`**: `id`, `article_id`, `file_path`, `original_filename`, `source` (`upload` | `unpaywall` | `openalex` | `europepmc` | `arxiv`), `page_count`, `extracted_pages_json` (texto por página extraído com `PyMuPDF`), `created_at`.
8. **`extraction_schemas`**: `id`, `review_id`, `version`, `fields_json` (seções de Extração + itens pontuáveis de Qualidade/Risco de Viés), `updated_at`.
9. **`extractions`**: `id`, `article_id`, `review_id`, `user_id`, `is_consensus` (`bool`), `values_json` (valores + `evidence_quote` + `page` por campo), `quality_total_score` (`float`), `updated_at`.
10. **`audit_log`**: `id`, `review_id`, `user_id`, `action`, `target_type`, `target_id`, `details_json`, `created_at`.

---

## 3. Especificação das 15+ Facetas da Workbench

A rota `GET /api/reviews/{id}/facets` (e a tool equivalente no MCP App) retorna contagens vivas respeitando `blind_mode`:
1. `decisions` (`undecided`, `include`, `maybe`, `exclude`, e `conflict` apenas se `blind_mode == False`)
2. `my_decisions` vs `reviewer_progress`
3. `stage` (`screening`, `fulltext`, `included`, `excluded`)
4. `minimum_rating` (`5`, `4`, `3`, `2`, `1`, `unrated`)
5. `highlights` (termos `keywords_include`, `keywords_exclude` e dimensões `P`/`I`/`C`/`O`/`C`)
6. `duplicates` (`unique`, `pending_duplicate`, `resolved_duplicate`, `not_duplicate`)
7. `exclusion_reasons` (contagem por motivo)
8. `labels` (contagem por tag)
9. `pdf_status` (`uploaded`, `none`, `not_retrieved`)
10. `batches` (contagem por base/lote importado)
11. `years` (contagem por ano)
12. `journals` (top periódicos/conferências)
13. `authors` (top autores)
14. `languages` (idiomas detectados/informados)
15. `publication_types` (journal article, conference paper, review, trial, etc.)

---

## 4. Contrato de Ferramentas MCP (`FastMCP`)

### Ferramentas Visíveis ao Modelo (`visibility: ["model"]` ou `["model", "app"]`)
- `list_reviews()` / `create_review(...)` / `get_review_protocol(review_id)` / `update_review_protocol(...)`
- `import_reference_file(review_id, file_path, source_name)`
- `import_articles(review_id, source_name, articles, search_query="")` — permite injetar resultados vindos do PubMed, OpenAlex, Europe PMC e arXiv.
- `run_deduplication(review_id, auto_resolve_threshold=0.98)`
- `compute_ai_ratings(review_id)`
- `get_screening_queue(review_id, stage="tiab", limit=20, offset=0)` — retorna apenas artigos ainda não decididos por `agent:antigravity`, com protocolo completo e **zero vazamento** de votos humanos enquanto `blind_mode=True`.
- `submit_screening_decisions(review_id, stage, decisions)` — grava voto em lote ou individual com `decision`, `exclusion_reason`, `criteria_checks`, `notes`, `evidence_quote` e `evidence_page`.
- `get_article_fulltext(article_id, pages=None)` — retorna texto paginado extraído do PDF pelo `PyMuPDF`.
- `fetch_open_access_pdfs(review_id, article_ids=None)`
- `submit_extraction(review_id, article_id, values)`
- `get_conflicts(review_id, stage="tiab")` — bloqueia detalhes individuais caso `blind_mode=True`.
- `get_prisma_report(review_id)` — retorna JSON completo do PRISMA 2020 + Markdown pronto.
- `open_crivo(review_id=None)` — aponta para `ui://crivo/app.html` com `entrypoints` `aux_pane` e `global`.

### Ferramentas Exclusivas da UI (`visibility: ["app"]`)
- Endpoints espelhados para o painel lateral navegar, filtrar facetas, votar como o `Owner` local, alternar `blind_mode`, subir/ler PDFs e salvar extrações sem estourar o limite de 1 MiB da trajetória do chat.
