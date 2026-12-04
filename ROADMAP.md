# Roadmap de Desenvolvimento Incremental — Crivo (`crivo-slr`)

O desenvolvimento do **Crivo** está estruturado em **Subtasks incrementais e testáveis** sincronizadas com as *Issues* do GitHub (`WillFelisberto/crivo-slr`):

- [x] **Subtask 0 — Setup do Repositório, Projeto Local & Roadmap**
  - Estrutura inicial, licença MIT, repositório GitHub, `AGENTS.md`, `docs/ARCHITECTURE.md` e skill `crivo-dev-workflow`.
- [x] **Subtask 1 (Issue #1) — Banco SQLite (WAL) + Autenticação JWT & Equipes**
  - Setup `uv` no `backend/`, schema relacional completo em modo `WAL`, autenticação `bcrypt` + `PyJWT`, bootstrap da conta `Owner` local, convites/papéis (`Owner`, `Collaborator`, `Reviewer`, `Viewer`, `agent:antigravity`) e testes `pytest`.
- [x] **Subtask 2 (Issue #2) — Revisões, Protocolo Multidisciplinar (PICO/PICOC/RQs) & Critérios**
  - CRUD de revisões, templates de protocolo (`PICO`, `PICOC`, `PECO`, `SPIDER`, `FREE`), Questões de Pesquisa (`RQ`), Critérios `CI`/`CE`, Motivos de Exclusão, Labels e listas de palavras-chave.
- [x] **Subtask 3 (Issue #3) — Importadores Multi-Formato & Desduplicação Inteligente**
  - Parsers `.ris`, `.bib`, `.enw`, `.nbib` e `.csv`/`.tsv` com lotes de busca (*Search Batches*), motor de desduplicação `DOI`/`PMID`/`arXiv` + `rapidfuzz`, *Auto-Resolver* com enriquecimento de metadados e resolução manual lado a lado.
- [x] **Subtask 4 (Issue #4) — Motor de Triagem (`Blind Mode`), `Compute Ratings` (1–5★) & Estatísticas**
  - Regras estritas de *True Blind Mode*, decisões de triagem com citação de evidência, modelo ML local (`TF-IDF + LogisticRegression`), resolução de conflitos, Kappa de Cohen ($\kappa$), 15+ facetas e contadores PRISMA 2020.
- [x] **Subtask 5 (Issue #5) — Texto Completo (PDF + Bulk Match), Extração de Dados & Qualidade (Kitchenham/RoB 2/NOS)**
  - Upload individual e em lote com *Auto-Pareamento* (`DOI`/`PMID`/título), extração paginada (`PyMuPDF`) + localizador de página de evidência, auto-busca *Open Access* (arXiv/Unpaywall/OpenAlex/EuropePMC), construtor de formulários + 4 templates (Matriz RSL, Kitchenham, RoB 2 e **Newcastle-Ottawa**), extração às cegas, consenso e exportação da Matriz (`.csv`/`.json`).
- [x] **Subtask 5B (Issue #11) — Parser XML, Snowballing (OpenAlex), Quórum/Piloto, PRISMA-S & Backup**
  - Importador `.xml` (PubMed/EndNote XML), *Snowballing* *backward/forward* via OpenAlex + ramo *Citation searching* no PRISMA 2020, quórum configurável (`required_reviewers` + 3º Revisor *Tie-Breaker*), sorteio de **Lote Piloto de Calibração**, Apêndice **PRISMA-S** e Backup/Restore completo (`.crivo.json`/`.zip`).
- [x] **Subtask 6 (Issue #6) — Servidores FastAPI (REST) + FastMCP & Plugin Antigravity**
  - Rotas HTTP REST completas para Web/Docker (incluindo *Bulk PDF*, *Snowballing*, PRISMA-S, Audit Log e Backup), servidor MCP com ferramentas auditáveis do agente + *app-only tools* e registro do plugin local `crivo-slr` no Antigravity.
- [x] **Subtask 7 (Issue #7) — Frontend Base (React + Tailwind + i18n PT/EN), Auth, Dashboard, Protocolo, Snowballing & Audit Log**
  - Setup Vite + TypeScript + Tailwind, adaptador híbrido (`REST` <-> `MCP App`), dicionários `PT-BR`/`EN`, telas de Login/Equipe, Dashboard com Backup/Restore, Protocolo (Quórum + Amostra Piloto), Importação (`.xml` + *Snowballing* + Duplicatas) e Visualizador de *Audit Log*.
- [x] **Subtask 8 (Issue #8) — Workbench Estilo Rayyan (15+ Facetas, Split H/V, Bulk Actions, Highlights, Teclado, PDF Click-to-Evidence & Gatilhos IA)**
  - Estação principal com 15+ facetas, alternância Horizontal/Vertical, *Bulk Select*, *Highlights ON/OFF* (Verde/Vermelho + PICO colorido), atalhos + modal `?` + *auto-scroll*, *Compute Ratings*, leitor PDF com *Click-to-Evidence* e botões `app.sendMessage` para o Antigravity.
- [x] **Subtask 9 (Issue #9) — Extração/Qualidade na UI, Central de Conflitos/Desempate, PRISMA 2020 SVG/PNG & PRISMA-S**
  - Formulários dinâmicos (incluindo NOS) lado a lado com PDF (*Click-to-Evidence*), Central de Conflitos com 3º revisor e *"Debater no Chat"* (`updateModelContext`), PRISMA 2020 em `.svg`/`.png` (com ramo *Snowballing*) e exportação completa (`.csv`, `.ris`, `.bib`, `.md`, Matriz e PRISMA-S).
- [x] **Subtask 10 (Issue #10) — Bundle MCP App (`singlefile`), Docker & Validação Ponta a Ponta**
  - Build unificado `ui://crivo/app.html` para o painel lateral do Antigravity, `Dockerfile` + `docker-compose.yml` e validação completa com revisão real de demonstração.
- [x] **Subtask 11 (Issue #12) — Pipeline CI/CD no GitHub Actions**
  - Workflow `.github/workflows/ci.yml` executando `uv run pytest`, `tsc -b`, `npm run build` e build `singlefile` automaticamente + badge no `README.md`.
- [x] **Subtask 12 (Issue #13) — Área do Usuário, Troca de Senha/Perfil, Convites & Templates HTML de E-mail**
  - Modal **Minha Conta** (edição de `display_name`/`username` com e-mail imutável, troca de senha via `bcrypt` e status/reenvio de confirmação), serviço `mailer.py` (SMTP opcional + fallback local `data/outbox/` com templates HTML responsivos bilíngues `PT-BR`/`EN`), verificação de e-mail (`verify_token`) e convites por e-mail para colegas sem conta (`invite_token` com auto-ingresso no cadastro).
