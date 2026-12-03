# Hybrid MCP App, Rayyan Workbench & Plugin Specification

## 1. Dual-Surface Transport (`frontend/src/lib/transport.ts`)

Crivo compiles a **single React + TypeScript codebase** that runs on two surfaces:

1. **Standalone Web / Docker (`FastAPI` over HTTP)**:
   - Detects standard browser context (not inside an MCP App host iframe).
   - Stores JWT in `localStorage` (`crivo_token`) and sends `Authorization: Bearer <token>` to `/api/*`.
   - Supports multi-user registration, login, team invitations, and role switching.
2. **Antigravity Side Pane / Global View (`ui://crivo/app.html` via `@modelcontextprotocol/ext-apps`)**:
   - Initializes `const app = new App({ name: 'Crivo', version: '0.1.0' }, {})`.
   - **CRITICAL**: Register `app.ontoolinput`, `app.ontoolresult`, and `app.onhostcontextchanged` **before** calling `await app.connect()`.
   - Applies host theme tokens with `applyDocumentTheme` and `applyHostStyleVariables` (always providing CSS fallbacks).
   - Routes data reads/writes via `app.callServerTool({ name: 'app_...', arguments: ... })` using `visibility: ["app"]` server tools, automatically authenticated as the local `Owner` account (no login wall in ephemeral iframes, and bypassing the 1 MiB trajectory cap on `CallToolResult`).
   - Checks `app.getHostCapabilities()`:
     - When `updateModelContext` is available, shows **"Debater Conflito no Chat"** / **"Anexar Artigo ao Chat"** buttons calling `app.updateModelContext(...)`.
     - When `message` is available, enables 1-click **"Pedir Triagem Cega ao Antigravity"** via `app.sendMessage(...)`.

## 2. Rayyan-Faithful Workbench (`WorkbenchTab.tsx`)

- **Left Sidebar (15+ Live Facets)**:
  1. Screening Decisions (`Undecided`, `Included`, `Maybe`, `Excluded`, plus `Conflict` when `Blind OFF`)
  2. My Decisions & Reviewer Progress
  3. Review Stage (`Screening`, `Full-Text`, `Included`, `Excluded`)
  4. AI Minimum Rating (`5★` down to `1★`, `Unrated`)
  5. Keyword & PICO/PICOC Highlights (`Include` green terms, `Exclude` red terms, `P`/`I`/`C`/`O`/`C` dimension chips)
  6. Duplicates (`Unique`, `Pending Review`, `Resolved Duplicates`, `Not Duplicate`)
  7. Exclusion Reasons
  8. Labels
  9. Full-Text PDF Status (`PDF Uploaded`, `No PDF`, `Not Retrieved`)
  10. Search Batches / Databases
  11. Publication Year range/counts
  12. Top Journals / Venues
  13. Top Authors
  14. Languages
  15. Publication Types
- **Layout Switcher**:
  - `Split Horizontal` (classic Rayyan: sortable compact article table on top + abstract/PDF reader pane below)
  - `Split Vertical` (3-column: facets left + scrollable article cards middle + abstract/PDF reader right)
- **Highlights Toggle (`ON` / `OFF`)**:
  - Highlights `keywords_include` in emerald green, `keywords_exclude` in rose red, and `framework_data` terms (`P`, `I`, `C`, `O`, `C` / `SPIDER`) in distinct semantic badges/colors inside Title & Abstract.
- **Keyboard Shortcuts** (active when focus is not inside an `<input>`/`<textarea>`):
  - `I`: Include | `E`: Exclude | `M`: Maybe
  - `J` / `ArrowDown`: Next article | `K` / `ArrowUp`: Previous article
  - `1`–`9`: Quick-apply exclusion reason `#1..#9`
  - `L`: Focus/open Label picker | `N`: Focus/open Note input | `H`: Toggle Highlights ON/OFF
  - `Space`: Auto-advance to next `Undecided` article

## 3. Internationalization (`frontend/src/i18n/`)

- 100% bilingual UI (`pt-BR` and `en`) with instant language toggle in the top bar.
- Every UI label, facet title, PRISMA box label, Landis & Koch interpretation, and tooltip must come from the typed dictionary.

## 4. Antigravity Plugin Packaging on Windows (`plugin/` -> `~/.gemini/config/plugins/crivo-slr/`)

- `plugin.json`: `name: "crivo-slr"`, `displayName: "Crivo SLR"`, `description`, `logo: "assets/logo.svg"`, and 3 `suggestedPrompts`.
- `mcp_config.json` (Windows-compatible using `uv`, never requiring `bash`):
  ```json
  {
    "mcpServers": {
      "server": {
        "command": "uv",
        "args": [
          "run",
          "--directory",
          "C:/Users/willi/.gemini/antigravity/scratch/crivo-slr/backend",
          "python",
          "-m",
          "crivo.mcp_server",
          "--data-dir",
          "${PLUGIN_DATA}"
        ]
      }
    }
  }
  ```
- Single-file UI bundle (`ui://crivo/app.html`, MIME `text/html;profile=mcp-app`) built via `vite-plugin-singlefile` under 10 MiB.


## 5. Extended UI, PDF & CI Capabilities (Issues #7–#9, #12)

- **Click-to-Evidence PDF Sync**: clicking any `evidence_quote` / `evidence_page` badge opens the integrated PDF reader directly at `evidence_page` and highlights the quoted passage.
- **Bulk Table Actions & `?` Shortcuts Cheatsheet**: multi-row selection checkboxes in the Workbench for batch labeling/decisions, `Space` auto-advance/auto-scroll, and `?` modal listing all keyboard shortcuts.
- **1-Click Agentic Triggers (`app.sendMessage`)**: in Antigravity's side pane (`hostCapabilities.message`), surface buttons to trigger blind AI screening, Open Access PDF search, and structured PDF data extraction directly.
- **Audit Log Viewer, PRISMA-S, High-Res `.png` Export & Portable Backup**: dedicated Audit Log timeline tab, `.svg` + `<canvas>` `.png` PRISMA 2020 export (including the *Citation searching / Snowballing* branch), PRISMA-S Markdown/CSV export, and `.crivo.json`/`.zip` backup/restore.
- **GitHub Actions CI (`.github/workflows/ci.yml`)**: automated `uv run pytest` + `tsc -b` + Vite Web & MCP singlefile builds on push/PR.
