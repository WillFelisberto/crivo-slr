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
- **Texto Completo (PDF), Extração & Checklist de Qualidade:** upload individual e em lote com *Auto-Pareamento* (*Bulk PDF Match*), busca gratuita *Open Access* (arXiv, Unpaywall, OpenAlex, Europe PMC), leitor PDF com **Click-to-Evidence**, **seleção explícita** de artigos para extração com controle de versões do formulário e barra de progresso, além de checklist customizável **Kitchenham QA**.
- **Risk of Bias Independente (RoB 2, MMAT 2018 & NOS):** módulo separado da extração de dados com perguntas sinalizadoras e árvore de sugestão **RoB 2** (por desfecho), categorias do **MMAT 2018**, variantes *Cohort* e *Case-Control* da **Newcastle-Ottawa Scale (NOS)**, detecção de *unmatched answers* e consolidação manual auditada.
- **Overview, PRISMA 2020, PRISMA-S & Central de Exportações:** aba **Overview** com progresso por etapa/revisor e alertas acionáveis, diagrama **PRISMA 2020** bilíngue em SVG/PNG, **PRISMA-S** com `searched_at` separado de `imported_at`, estratégias integrais e checklist de 16 itens, **Central de Exportações** (`.csv`/`.ris`/`.bib`/`.enw`, *Screening Report*, duplicatas removidas, *Audit Log* completo, pacote `.zip` com proteção contra *CSV formula injection*) e Backup/Restore (`.zip`/`.crivo.json`).
- **Segurança & Produção (`CRIVO_ENV=production`):** recuperação de senha (*forgot/reset*) com token hash de uso único, rotação de sessão via `token_version`, *rate limiting*, headers de segurança e validação *fail-closed* de segredos em produção.
- **Bilíngue & Acessível:** interface completa em **PT-BR** e **EN** com tema Claro/Escuro, *skip-link*, `focus-visible` e *Audit Log* filtrável.

---

## Notas Metodológicas e Limitações / Methodological Notes

- **Separação de Etapas:** Decisões de triagem (`screening_decisions`), elegibilidade por etapa (`article_stage_memberships`), recuperação de PDF (`article_attachments`), avaliação em texto completo, extração de dados (`extractions`) e risco de viés (`rob_assessments`) são persistidas e auditadas em entidades independentes.
- **Resolução de Conflitos (`Consensus` vs `Majority`) & `Maybe`:** O método padrão é `consensus` (reconciliação explícita pelo `Owner`). No modo `majority`, empates ou votos `Maybe` nunca promovem automaticamente para `Included`. Estatísticas **Kappa de Cohen ($\kappa$)** seguem a escala de Landis & Koch e devem ser interpretadas considerando prevalência e tamanho da amostra.
- **Instrumentos de Risco de Viés:**
  - **Cochrane RoB 2 (`2019-08-22`, Sterne et al., BMJ 2019; CC BY-NC 4.0):** implementa perguntas sinalizadoras por desfecho e árvore determinística de **sugestão**; a sugestão algorítmica **não substitui** o julgamento final do pesquisador nem declara equivalência oficial com planilhas externas da Cochrane.
  - **MMAT (`2018`, Hong et al., uso acadêmico com atribuição):** exige seleção prévia da categoria de desenho + 2 perguntas de triagem + 5 critérios específicos.
  - **Newcastle-Ottawa Scale (`2014`, Wells et al., OHRI):** separa variantes *Cohort* e *Case-Control* (0–9 estrelas).
  - **Kitchenham QA:** mantido como checklist de qualidade customizável na aba de Extração, não rotulado como instrumento de Risco de Viés.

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

Credenciais padrão locais (`CRIVO_ENV=local`): usuário `owner` / senha `crivo-local-owner` (configurável via `.env`).

### 2. Deploy em Equipe / Produção (`CRIVO_ENV=production`)

```bash
cp .env.example .env
# Defina CRIVO_ENV=production, CRIVO_JWT_SECRET (>= 32 bytes) e CRIVO_OWNER_PASSWORD (>= 12 chars)
docker compose up -d --build
```

Em `CRIVO_ENV=production`, o servidor falha fechado (*fail-closed*) caso `CRIVO_JWT_SECRET` ou `CRIVO_OWNER_PASSWORD` estejam ausentes, curtos ou com o valor padrão local. Os dados SQLite WAL e PDFs ficam persistidos no volume `crivo_data`.

### 3. Backup, Restore & Recuperação de Senha

- **Backup/Restore:** exporte pacotes portáteis `.zip` ou `.crivo.json` pelo dashboard/API (`/api/reviews/{review_id}/backup`) e restaure via `POST /api/reviews/restore`.
- **Reset de Senha:** utilize "Esqueci minha senha" na tela de login (`POST /api/auth/forgot-password` + `POST /api/auth/reset-password`); em modo local sem SMTP, os links gerados são gravados em `data/outbox/`.

### 3. Plugin Antigravity (MCP + MCP App)

Os manifestos do plugin ficam em [`plugin/`](./plugin/) (`plugin.json`, `mcp_config.json`, `assets/logo.svg` e `skills/crivo-reviewer/SKILL.md`). No Windows, copie `plugin/` para `~/.gemini/config/plugins/crivo-slr/` e utilize `open_crivo` para abrir o painel interativo no Antigravity.

---

## Licença / License

Distribuído sob a licença **MIT**. Veja [LICENSE](./LICENSE).
