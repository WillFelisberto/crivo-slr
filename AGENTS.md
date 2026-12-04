# Crivo (`crivo-slr`) — Instruções para Agentes (`AGENTS.md`)

Você está trabalhando no repositório **`crivo-slr`** (`https://github.com/WillFelisberto/crivo-slr`), uma plataforma open-source (**Licença MIT**) para **Revisão Sistemática da Literatura (RSL)** e **Revisão de Escopo**, inspirada no **Rayyan / Rayyan Pro**, multiusuário e nativa em **Model Context Protocol (MCP + MCP Apps)** para colaboração rigorosa entre pesquisadores humanos e o **Google Antigravity**.

Sempre responda ao usuário em **Português do Brasil (PT-BR)**, de forma objetiva e direta.

---

## 1. Fonte da Verdade do Projeto

Antes de iniciar qualquer implementação, consulte os arquivos do próprio repositório:
- **`ROADMAP.md`**: lista atualizada das **Subtasks incrementais** (sincronizadas com as **Issues do GitHub** `WillFelisberto/crivo-slr`, atualmente #1 a #41).
- **`docs/ARCHITECTURE.md`**: especificação arquitetural e funcional completa consolidada no planejamento inicial (conversa de origem: `c775d84d-24d5-42ed-a40e-f70367922fe8`).
- **`.agents/skills/crivo-dev-workflow/SKILL.md`**: *skill* do workspace com runbook de execução das subtasks e referências técnicas modulares (`database-and-auth.md`, `slr-engines-and-methodology.md` e `hybrid-mcp-app-and-ui.md`).

---

## 2. Fluxo de Trabalho por Subtasks (Obrigatório)

O desenvolvimento deve avançar **uma Subtask por vez**, de forma incremental e validada:

1. **Identifique a próxima Subtask aberta:** verifique `ROADMAP.md` e `gh issue list --repo WillFelisberto/crivo-slr --state open`.
2. **Escopo focado:** implemente apenas os entregáveis da Subtask atual (não atropele etapas futuras sem alinhar com o usuário).
3. **Qualidade e Testes:**
   - Backend (`backend/`): use `uv` (`uv run pytest`) para validar regras de negócio, parsers, deduplicação, *Blind Mode*, ML e APIs.
   - Frontend (`frontend/`): garanta tipagem limpa (`tsc -b`) e build funcional (`npm run build`).
4. **Fechamento da Subtask:**
   - Marque `[x]` na Subtask correspondente em `ROADMAP.md`.
   - Faça commit descritivo fechando a Issue correspondente no GitHub (ex.: `feat(auth): sqlite wal schema, jwt auth and team roles (Closes #1)`) e `git push origin main`.
   - Apresente um resumo curto do que ficou pronto e pergunte se pode avançar para a próxima Subtask.

---

## 3. Stack Tecnológica & Ambiente

- **Backend (`backend/`):** Python 3.14+ gerenciado exclusivamente com **`uv`** (`FastAPI`, `Uvicorn`, `FastMCP`, `Pydantic v2`, `PyJWT`, `bcrypt`, `rapidfuzz`, `scikit-learn`, `rispy`, `bibtexparser`, `PyMuPDF` / `fitz`, `httpx`).
- **Banco de Dados:** **SQLite** configurado obrigatoriamente com `PRAGMA journal_mode=WAL;` e `PRAGMA foreign_keys=ON;` para suportar acesso concorrente entre o servidor HTTP (`FastAPI`) e o servidor `stdio` (`FastMCP`) sem bloqueios.
- **Frontend (`frontend/`):** React + TypeScript + Vite + Tailwind CSS + Lucide Icons + `@modelcontextprotocol/ext-apps` + `vite-plugin-singlefile` (para o bundle do MCP App).
- **Plugin Local Antigravity (`plugin/` -> `~/.gemini/config/plugins/crivo-slr/`):** `plugin.json`, `mcp_config.json` e `skills/crivo-reviewer/SKILL.md`.
- **Deploy Equipe:** `Dockerfile` multi-stage + `docker-compose.yml`.

---

## 4. Invariantes de Arquitetura e Domínio (Não Negociáveis)

1. **Arquitetura Híbrida (Um Único Frontend + Duas Superfícies):**
   - No **Navegador / Docker**, `frontend/src/lib/transport.ts` comunica via HTTP REST (`FastAPI`) usando autenticação **Bearer JWT**.
   - No **Painel Lateral / Tela Cheia do Antigravity (`ui://crivo/app.html`)**, o mesmo frontend detecta o host MCP App (`@modelcontextprotocol/ext-apps`), usa `app.callServerTool(...)` para ler/gravar dados (autenticando automaticamente na conta local `Owner`, pois o iframe isolado do MCP App não persiste `localStorage` nem cookies), aplica as variáveis CSS de tema do host (`applyDocumentTheme` / `applyHostStyleVariables`) e habilita ações nativas (`app.updateModelContext` para *"Debater no Chat"* e `app.sendMessage` para disparar tarefas ao agente).
2. **Modo Cego Estrito (*True Blind Mode*):**
   - Enquanto `review.blind_mode == True`, **nenhum endpoint HTTP nem nenhuma ferramenta MCP** (`get_screening_queue`, `get_article`, etc.) pode expor os votos, motivos ou notas de outros revisores (sejam humanos ou `agent:antigravity`).
   - Conflitos e estatísticas comparativas (**Kappa de Cohen $\kappa$** e % de concordância) só revelam votos individuais quando `blind_mode == False`.
3. **Multidisciplinaridade (PRISMA + Kitchenham):**
   - Protocolos devem suportar `PICO`, `PICOC`, `PECO`, `SPIDER` e Livre, além de Questões de Pesquisa (`RQ-1..n`), Critérios numerados (`CI-1..n`, `CE-1..n`), Motivos de Exclusão e Labels.
4. **Paridade Completa com Rayyan / Rayyan Pro:**
   - **Importação por Lotes (*Search Batches*):** `.ris`, `.bib`, `.enw`, `.nbib`, `.csv` e injeção direta via MCP `import_articles`.
   - **Desduplicação:** match exato (`DOI`/`PMID`) + similaridade `rapidfuzz` com porcentagem + botão `Auto-Resolver` ($\ge 98\%$ ou mesmo DOI) + comparador lado a lado.
   - **Workbench Fiel ao Rayyan:** barra lateral com **15+ facetas vivas**, alternador de layout **Split Horizontal** (tabela acima / leitura abaixo) $\leftrightarrow$ **Split Vertical** (3 colunas), botão **`Highlights ON/OFF`** (inclusão em verde, exclusão em vermelho, termos **PICO/PICOC** coloridos) e atalhos de teclado (`I`, `E`, `M`, `J`/`K`, `1–9`, `L`, `N`, `H`, *auto-advance*).
   - **IA Local + IA Agêntica:** botão **`Compute Ratings`** local (`TF-IDF + LogisticRegression` gerando `0.5` a `5.0` estrelas sem custo de API) **+** revisor `agent:antigravity` via MCP salvando avaliação por critério e `evidence_quote` literal do texto.
   - **Texto Completo (PDF), Extração & Qualidade:** upload de PDFs, extração de texto paginada (`PyMuPDF`), auto-busca *Open Access* gratuita (Unpaywall, OpenAlex, Europe PMC, arXiv), leitor PDF lado a lado e construtor dinâmico de formulários (com templates Matriz RSL, Checklist Kitchenham e RoB 2) com modo cego e consenso.
   - **PRISMA 2020 & Internacionalização:** diagrama PRISMA 2020 vivo em SVG exportável, exportações `.csv`/`.ris`/`.bib`/`.md` e interface **100% bilíngue (`PT-BR` e `EN`)**.

---

## 5. Convenções para MCP App no Antigravity (Windows)

- O recurso de UI do `FastMCP` deve usar URI `ui://crivo/app.html` e MIME `text/html;profile=mcp-app` (< 10 MiB, tudo empacotado em um único HTML sem scripts externos bloqueados pela CSP padrão).
- Registre `ontoolinput`, `ontoolresult` e `onhostcontextchanged` **antes** de `await app.connect()`.
- Limite de `CallToolResult` na trajetória é 1 MiB: busque listas grandes ou páginas de PDF usando ferramentas *app-only* (`meta={"ui": {"visibility": ["app"]}}`).
- No Windows, configure `mcp_config.json` usando `uv` apontando `--directory` para `backend/` (evite depender de `bash`).
