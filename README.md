# Crivo (`crivo-slr`)

[![CI](https://github.com/WillFelisberto/crivo-slr/actions/workflows/ci.yml/badge.svg)](https://github.com/WillFelisberto/crivo-slr/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-emerald.svg)](./LICENSE)

> **Open-Source Systematic Literature Review (SLR) & Scoping Review Platform — Rayyan-inspired, Multi-User, and MCP-Native for Human + AI Collaboration.**
>
> *Plataforma open-source para Revisão Sistemática da Literatura (RSL) e Revisão de Escopo — inspirada no Rayyan, multiusuário e nativa em MCP para colaboração rigorosa Humano + IA.*

---

## Principais Funcionalidades / Key Features

- **Multidisciplinar (Saúde & Computação):** suporte a protocolos **PICO**, **PICOC**, **PECO**, **SPIDER** e **FREE**, Questões de Pesquisa (`RQ1..RQn`), Critérios de Inclusão (`CI`) e Exclusão (`CE`), Quórum configurável (`required_reviewers`) e **Amostra Piloto de Calibração**.
- **Multiusuário & Sessão Híbrida:** Login/Registro completo via **JWT (`bcrypt` + `PyJWT`)** com papéis (`Owner`, `Collaborator`, `Reviewer`, `Viewer`) no navegador/Docker + sessão automática na conta `Owner` local dentro do **Painel Lateral do Antigravity (`ui://crivo/app.html`)**.
- **Importação Multi-Formato & Snowballing:** `.ris`, `.bib`, `.enw`, `.nbib`, `.csv`/`.tsv`, **`.xml` (PubMed & EndNote)**, injeção direta via MCP e **Snowballing (*backward*/*forward*) via OpenAlex**.
- **Desduplicação Sistemática:** detecção exata (`DOI`/`PMID`/`arXiv`) + *fuzzy matching* (`rapidfuzz`) com *Auto-Resolver* ($\ge 98\%$), enriquecimento automático do registro sobrevivente e comparador lado a lado.
- **Workbench Fiel ao Rayyan:**
  - **15+ facetas dinâmicas** retráteis + filtro de Amostra Piloto.
  - **Layout alternável** (*Split Horizontal* $\leftrightarrow$ *Split Vertical* em 3 colunas) + seleção em lote (*Bulk Select*).
  - **Highlights `ON/OFF`:** inclusão (verde), exclusão (vermelho) e entidades **PICO/PICOC** coloridas.
  - **Atalhos rápidos de teclado:** `I`, `E`, `M`, `J`/`K`, `1–9`, `L`, `N`, `H`, `Espaço` (*auto-advance*) e `?` (modal de atalhos).
- **Modo Cego Real (*True Blind Mode*):** isolamento estrito entre revisores humanos e `agent:antigravity`, liberando conflitos, desempate por maioria e **Kappa de Cohen ($\kappa$ + Landis & Koch)** apenas ao desligar `Blind Mode`.
- **`Compute Ratings` (0.5–5.0★) 100% Local:** ranqueamento preditivo gratuito via `TF-IDF + Regressão Logística`.
- **Texto Completo (PDF), Extração & Qualidade:** upload individual e em lote com *Auto-Pareamento* (*Bulk PDF Match*), busca gratuita *Open Access* (arXiv, Unpaywall, OpenAlex, Europe PMC), leitor PDF com **Click-to-Evidence** e 4 templates (**Matriz RSL**, **Kitchenham QA**, **Cochrane RoB 2** e **Newcastle-Ottawa NOS**).
- **PRISMA 2020, PRISMA-S & Backup Portátil:** diagrama PRISMA 2020 interativo em SVG/PNG (com ramo *Citation Searching*), Apêndice **PRISMA-S** (`.md`/`.csv`), exportações `.csv`/`.ris`/`.bib`/Matriz, *Audit Log* e Backup/Restore (`.zip`/`.crivo.json`).
- **Bilíngue:** interface completa em **PT-BR** e **EN** com tema Claro/Escuro.

---

## Como Executar / Quick Start

### 1. Desenvolvimento Local (Python `uv` + Node/Vite)

```bash
# Backend (FastAPI + SQLite WAL + FastMCP)
uv sync --directory backend
uv run --directory backend pytest -v

# Frontend Web + Bundle MCP App (singlefile)
npm --prefix frontend ci
npm --prefix frontend run build
npm --prefix frontend run build:mcp

# Subir servidor local (http://127.0.0.1:8000)
uv run --directory backend python -m crivo.api --host 127.0.0.1 --port 8000
```

Credenciais padrão locais: usuário `owner` / senha `crivo-local-owner` (configurável via `.env`).

### 2. Deploy em Equipe via Docker

```bash
cp .env.example .env
docker compose up -d --build
```

Acesse `http://localhost:8000`. Os dados SQLite WAL e PDFs ficam persistidos no volume `crivo_data`.

### 3. Plugin Antigravity (MCP + MCP App)

Os manifestos do plugin ficam em [`plugin/`](./plugin/) (`plugin.json`, `mcp_config.json`, `assets/logo.svg` e `skills/crivo-reviewer/SKILL.md`). No Windows, copie `plugin/` para `~/.gemini/config/plugins/crivo-slr/` e utilize `open_crivo` para abrir o painel interativo no Antigravity.

---

## Licença / License

Distribuído sob a licença **MIT**. Veja [LICENSE](./LICENSE).
