# Crivo (`crivo-slr`)

> **Open-Source Systematic Literature Review (SLR) & Scoping Review Platform — Rayyan-inspired, Multi-User, and MCP-Native for Human + AI Collaboration.**
>
> *Plataforma open-source para Revisão Sistemática da Literatura (RSL) e Revisão de Escopo — inspirada no Rayyan, multiusuário e nativa em MCP para colaboração rigorosa Humano + IA.*

[![License: MIT](https://img.shields.io/badge/License-MIT-emerald.svg)](./LICENSE)

---

## Visão Geral / Overview

**Crivo** reúne a velocidade de triagem consagrada pelo **Rayyan** (incluindo recursos avançados de texto completo, destaques PICO, *Compute Ratings* por Machine Learning local e extração estruturada) com suporte nativo ao **Model Context Protocol (MCP)** e **MCP Apps** para integração direta com agentes como o **Google Antigravity**.

### Principais Funcionalidades / Key Features

- **Multidisciplinar (Saúde & Computação):** suporte a protocolos **PICO**, **PICOC**, **PECO**, **SPIDER**, Questões de Pesquisa (`RQ1..RQn`), Critérios de Inclusão (`CI`) e Exclusão (`CE`).
- **Multiusuário & Equipes (JWT + Docker):** papéis granulares (`Owner`, `Collaborator`, `Reviewer`, `Viewer`) para revisões colaborativas + sessão automática local quando aberto no painel do Antigravity.
- **Importação Multi-Formato & Busca Direta:** `.ris`, `.bib` (BibTeX), `.enw` (EndNote), `.nbib` (PubMed/MEDLINE), `.csv` e injeção direta de buscas via MCP + *Snowballing* (OpenAlex).
- **Desduplicação Sistemática:** detecção exata (`DOI`/`PMID`) + *fuzzy matching* (`rapidfuzz`) com *Auto-Resolver* e comparação lado a lado.
- **Workbench Fiel ao Rayyan:**
  - **15+ facetas dinâmicas** na barra lateral esquerda.
  - **Layout alternável** (*Split Horizontal* clássico ou *Split Vertical* em 3 colunas).
  - **Highlights ON/OFF:** palavras-chave de inclusão (verde), exclusão (vermelho) e entidades **PICO/PICOC** coloridas.
  - **Atalhos rápidos de teclado** (`I`, `E`, `M`, `J`/`K`, `1–9`, `L`, `N`, `H`).
- **Modo Cego Real (*True Blind Mode*):** isolamento estrito entre revisores humanos e o revisor IA (`agent:antigravity`), evitando viés de ancoragem e permitindo o cálculo real do **Kappa de Cohen ($\kappa$)**.
- **`Compute Ratings` (1–5★) 100% Local:** ranqueamento preditivo gratuito com `TF-IDF + Regressão Logística` aprendendo com seus primeiros votos.
- **Texto Completo (PDF), Extração & Qualidade:** upload em lote, busca automática de PDFs *Open Access* (Unpaywall/OpenAlex/EuropePMC/arXiv), leitor PDF lado a lado e formulários dinâmicos (templates **Kitchenham** e **RoB 2**).
- **PRISMA 2020 & Exportações:** diagrama PRISMA 2020 interativo em SVG + exportações completas em `.csv`, `.ris`, `.bib` e `.md`.
- **Bilíngue:** interface completa em **Português (PT-BR)** e **Inglês (EN)**.

---

## Arquitetura do Repositório / Project Structure

```text
crivo-slr/
├── backend/        # Python (uv): FastAPI REST + FastMCP Server + SQLite WAL + ML/Parsers/PDF
├── frontend/       # React + TypeScript + Vite + Tailwind + @modelcontextprotocol/ext-apps
├── plugin/         # Antigravity Plugin manifest (plugin.json, mcp_config.json, SKILL.md)
├── ROADMAP.md      # Plano de entregas em 10 Subtasks incrementais
└── LICENSE         # MIT
```

Veja o plano detalhado de entregas em [ROADMAP.md](./ROADMAP.md).
