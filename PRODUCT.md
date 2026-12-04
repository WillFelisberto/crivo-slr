# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Academic researchers, systematic review teams, and graduate/postdoctoral investigators conducting Systematic Literature Reviews (SLR) and Scoping Reviews across multidisciplinary domains (Medicine/Health, Computer Science/Software Engineering, Social Sciences). They operate in two environments: standalone Web/Docker multi-user teams and side-by-side inside the Google Antigravity IDE (`ui://crivo/app.html` MCP App).

## Product Purpose

Crivo SLR provides an auditable, open-source (MIT) collaborative workspace for every stage of an evidence synthesis pipeline: protocol definition (PICO/PICOC/PECO/SPIDER, RQs, CI/CE), multi-format bibliographic import and deduplication, blind Title/Abstract and Full-Text screening, local ML relevance prioritization, structured data extraction and risk-of-bias/quality appraisal, inter-rater conflict resolution (Cohen's Kappa $\kappa$), and live PRISMA 2020 / PRISMA-S reporting.

## Positioning

Unlike single-surface cloud tools or opaque AI wrappers, Crivo SLR combines strict **True Blind Mode** governance, zero-cost local ML prioritization (`TF-IDF + LogisticRegression`), and native **Model Context Protocol (MCP + MCP Apps)** integration where `agent:antigravity` participates as an auditable blind second reviewer with literal PDF `evidence_quote` provenance.

## Operating Context

- **Operate** mode dominates: dense, keyboard-driven screening workbenches (`I`, `E`, `M`, `J`/`K`, `1–9`, `H`, `L`, `N`), split horizontal/vertical layouts, 15+ live filter facets, and side-by-side PDF reading with Click-to-Evidence highlighting.
- **Hybrid Dual-Surface Delivery:** A single React + TypeScript bundle serves both HTTP/JWT Web browsers (`dist/`) and the sandboxed Antigravity MCP App iframe (`dist-mcp/index.html`) inheriting host CSS variables and theme.
- **Bilingual Operation:** Full `PT-BR` and `EN` parity across UI copy, email templates, and scientific exports.

## Capabilities and Constraints

- Local-first SQLite WAL persistence (`backend/`) + FastAPI REST + FastMCP `stdio`.
- Strict True Blind Mode invariant: individual reviewer votes, reasons, and notes are never exposed while `blind_mode === true`.
- MCP App singlefile bundle must stay under 10 MiB without external script dependencies blocked by CSP.

## Brand Commitments

- **Name:** Crivo SLR
- **Voice:** Objective, methodological, transparent, and researcher-respecting; zero marketing fluff inside operational surfaces.
- **License:** MIT Open-Source.

## Product Principles

1. **Methodological Integrity First:** Never leak blind votes, never fabricate citations, and preserve full audit trails (`audit_log`).
2. **Speed Under Load:** Keyboard-first screening, instant facet counts, and auto-advance keep high-volume screening effortless.
3. **Human + AI Parity:** AI reviewers are first-class, bounded team members—never silent overrides.
4. **Dual-Surface Coherence:** Web/Docker and Antigravity MCP App share one design language and adapt seamlessly to host themes.

## Accessibility & Inclusion

- WCAG AA contrast across light and dark modes, visible `:focus-visible` emerald rings, `role="dialog"` / `role="tablist"` semantics, `aria-label` on icon-only controls, `tabular-nums` on counts and statistics, and `prefers-reduced-motion` support.
