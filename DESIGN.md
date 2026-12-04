---
name: Crivo SLR
description: "Systematic Literature Review (SLR) & Scoping Review platform — precision Operate-mode interface for Human + AI collaboration."
colors:
  emerald-signal: "#10b981"
  emerald-hover: "#059669"
  mint-highlight: "#34d399"
  slate-obsidian: "#0b1120"
  midnight-panel: "#111827"
  slate-elevated: "#1e293b"
  hairline-dark: "#293548"
  alabaster-canvas: "#f8fafc"
  pure-surface: "#ffffff"
  mist-surface: "#f1f5f9"
  hairline-light: "#e2e8f0"
  ink-primary-dark: "#f8fafc"
  ink-secondary-dark: "#cbd5e1"
  ink-tertiary-dark: "#94a3b8"
  ink-primary-light: "#0f172a"
  ink-secondary-light: "#475569"
  ink-tertiary-light: "#64748b"
  amber-caution: "#f59e0b"
  rose-exclude: "#f43f5e"
typography:
  display:
    fontFamily: "Inter, system-ui, -apple-system, sans-serif"
    fontSize: "1.5rem"
    fontWeight: 700
    lineHeight: 1.25
    letterSpacing: "-0.02em"
  headline:
    fontFamily: "Inter, system-ui, -apple-system, sans-serif"
    fontSize: "1rem"
    fontWeight: 600
    lineHeight: 1.35
  title:
    fontFamily: "Inter, system-ui, -apple-system, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 600
    lineHeight: 1.4
  body:
    fontFamily: "Inter, system-ui, -apple-system, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "Inter, system-ui, -apple-system, sans-serif"
    fontSize: "0.6875rem"
    fontWeight: 600
    letterSpacing: "0.05em"
rounded:
  sm: "6px"
  md: "8px"
  lg: "12px"
  xl: "16px"
  full: "9999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "16px"
  lg: "24px"
components:
  button-primary:
    backgroundColor: "{colors.emerald-signal}"
    textColor: "{colors.pure-surface}"
    rounded: "{rounded.md}"
    padding: "8px 16px"
  button-primary-hover:
    backgroundColor: "{colors.emerald-hover}"
  card-panel:
    backgroundColor: "{colors.midnight-panel}"
    rounded: "{rounded.lg}"
    padding: "20px"
  input-field:
    backgroundColor: "{colors.slate-obsidian}"
    textColor: "{colors.ink-primary-dark}"
    rounded: "{rounded.md}"
    padding: "8px 12px"
---

# Design System: Crivo SLR

## Overview

**Creative North Star: "The Precision Lab Notebook"**

Crivo SLR is an **Operate-mode** scientific workbench built for high-volume evidence synthesis. Researchers spend hours scanning titles, abstracts, full-text PDFs, and quality checklists; therefore, the interface prioritizes calm legibility, crisp 1px structural boundaries, high-contrast semantic signals (include/exclude/maybe), and zero decorative noise.

Both Light and Dark themes are first-class citizens via CSS custom properties (`--crivo-*`) in `frontend/src/index.css`, while seamlessly deferring to host variables (`--color-background-*`, `--color-text-*`, `--font-sans`) when mounted inside the Antigravity MCP App pane (`ui://crivo/app.html`).

**Key Characteristics:**
- High-density, scannable layouts with generous separation between distinct functional groups.
- Semantic color discipline: Emerald (`#10b981`) for inclusion and primary actions, Amber (`#f59e0b`) for maybe/pending/blind alerts, Rose (`#f43f5e`) for exclusion and destructive actions.
- Tabular numerals (`tabular-nums`) across all counts, Kappa scores, star ratings, and PRISMA 2020 diagrams.

## Colors

A restrained neutral slate architecture anchored by a single Emerald primary accent and strict semantic screening states.

### Primary
- **Emerald Signal** (`#10b981` / hover `#059669`): Primary CTAs, active navigation tab indicator, verified status, `Include` screening actions, and `:focus-visible` ring.

### Neutral (Dark Mode — Default)
- **Slate Obsidian** (`#0b1120`): Root canvas background (`--crivo-bg-primary`) and input fields.
- **Midnight Panel** (`#111827`): Elevated cards, sticky top bar, modals, and workbench panels (`--crivo-bg-secondary`).
- **Slate Elevated** (`#1e293b`): Secondary chips, badges, and subtle interactive surfaces (`--crivo-bg-tertiary`).
- **Hairline Dark** (`#293548`): 1px structural borders and dividers (`--crivo-border`).
- **Inks (Dark):** `#f8fafc` primary, `#cbd5e1` secondary, `#94a3b8` tertiary.

### Neutral (Light Mode)
- **Alabaster Canvas** (`#f8fafc`): Root canvas (`--crivo-bg-primary`).
- **Pure Surface** (`#ffffff`): Cards, modals, and panels (`--crivo-bg-secondary`).
- **Mist Surface** (`#f1f5f9`): Chips and secondary fills (`--crivo-bg-tertiary`).
- **Hairline Light** (`#e2e8f0`): 1px structural borders (`--crivo-border`).
- **Inks (Light):** `#0f172a` primary, `#475569` secondary, `#64748b` tertiary.

### Semantic Screening & Status
- **Emerald (`#10b981`):** `Include` decision, inclusion keyword highlights, verified email.
- **Amber (`#f59e0b`):** `Maybe` decision, `True Blind Mode` active warning, pending email verification/invitations.
- **Rose (`#f43f5e`):** `Exclude` decision, exclusion keyword highlights, validation errors, destructive actions.

### Named Rules
**The Semantic Signal Rule.** Emerald, Amber, and Rose carry strict methodological meaning in screening and conflicts; never use them as arbitrary decoration on unrelated chrome.

## Typography

**Display & Body Font:** `Inter` (falling back to `system-ui, -apple-system, sans-serif`, or host `--font-sans` in MCP App).
**Monospace Font:** System monospace (`font-mono`) reserved strictly for identifiers (`@username`, `DOI`, `PMID`, `RQ-1`, `CI-1`, `CE-1`), keyboard shortcut badges, and tabular metrics.

**Character:** Compact, neutral geometric sans-serif tuned for rapid scanning of dense bibliographic metadata and multi-column tables.

### Hierarchy
- **Display** (`700`, `1.5rem`, `1.25`, `-0.02em`): Dashboard heading (`dashTitle`).
- **Headline** (`600`, `1rem`, `1.35`): Modal titles (`AuthScreen`, `AccountModal`) and brand header.
- **Title** (`600`, `0.875rem`, `1.4`): Section cards (`ProtocolTab`, `ConflictsTab`, `PrismaExportTab`).
- **Body** (`400`, `0.75rem`–`0.875rem`, `1.5`): Abstracts, table cells, form inputs, and evidence quotes.
- **Label** (`600`, `0.6875rem`, `0.05em`, uppercase): Facet group headers, form section headers, and table column headers.

### Named Rules
**The Tabular Numerals Rule.** Every numerical column, facet counter, Cohen's Kappa value, and PRISMA flow count uses `font-variant-numeric: tabular-nums` so numbers align vertically without jitter.

## Layout

- **Top Chrome:** Sticky header (`z-20`, `backdrop-blur`) with review context breadcrumb, `@username` account trigger, locale (`PT-BR`/`EN`) & theme toggles, and logout (Web only).
- **Tab Navigation:** Horizontal `role="tablist"` bar under the header for the 7 review stages (`Protocol`, `Import`, `Workbench`, `Extraction`, `Conflicts`, `PRISMA`, `Audit`).
- **Content Containers:** `max-w-6xl mx-auto px-4 py-6` for structured tabs; full-bleed adaptive split workspace (`horizontal` table-over-reader or `vertical` 3-column) in `WorkbenchTab`.
- **Spacing Rhythm:** `4px` / `8px` (`gap-1`, `gap-2`) inside tight control groups; `16px`–`24px` (`p-5`, `space-y-6`) between distinct cards and sections.

## Elevation & Depth

Crivo SLR uses **tonal layering + crisp 1px borders** (`--crivo-border`) rather than heavy drop shadows at rest.

- **Flat-By-Default:** Cards, facet sidebars, and table rows sit flat on `--crivo-bg-secondary` with a `1px` border.
- **Modal Depth:** Overlays (`AccountModal`, keyboard shortcuts dialog) use a `bg-black/60` backdrop with `shadow-2xl` on the dialog surface.
- **Focus Depth:** Global `:focus-visible` uses a `2px solid var(--crivo-accent)` outline with `2px` offset.

## Shapes

- **Panels & Cards:** `12px` (`rounded-xl`) for primary section cards; `16px` (`rounded-2xl`) for auth and account modals.
- **Controls & Inputs:** `8px` (`rounded-lg`) for buttons, text inputs, selects, and textareas.
- **Badges & Facet Chips:** `6px` (`rounded-md`) for code/role tags; `9999px` (`rounded-full`) for status pills and facet counters.

## Components

### Buttons
- **Primary:** `bg-emerald-600 hover:bg-emerald-500 text-white rounded-lg px-4 py-2 text-xs font-semibold`.
- **Secondary / Outline:** `border border-[var(--crivo-border)] hover:border-emerald-500 rounded-lg px-3 py-1.5 text-xs font-medium`.
- **Destructive:** Text/border `text-rose-500 hover:bg-rose-500/10`, with inline 2-step confirmation (`Confirm` / `Cancel`) for irreversible actions like deleting a review.
- **Icon-Only Controls:** Always carry both `title` and `aria-label` with minimum `p-1.5`–`p-2` hit area.

### Cards / Containers
- **Style:** `rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5`.

### Inputs / Fields
- **Style:** `rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs` with `focus-visible` emerald outline. Password fields include an Eye/EyeOff visibility toggle with `aria-label`.

### Modals
- **Accessibility:** `role="dialog"`, `aria-modal="true"`, `aria-labelledby`, and `Escape` key dismissal.

### Browser Surfaces
- Styled `::selection` (`rgba(16, 185, 129, 0.28)`), `accent-color: #10b981`, thin themed scrollbars, and `@media (prefers-reduced-motion: reduce)` transitions.

## Do's and Don'ts

### Do:
- **Do** use `--crivo-*` CSS variables so both standalone Web and Antigravity MCP App themes stay synchronized.
- **Do** keep every user-facing string in `frontend/src/i18n/index.ts` (`PT-BR` and `EN`).
- **Do** use inline 2-step confirmation for destructive actions instead of `window.confirm()`.

### Don't:
- **Don't** hardcode English strings in UI components or facet headers.
- **Don't** use gradient text, decorative blur blobs, or heavy `border-left` accent stripes on cards.
- **Don't** strip `:focus-visible` outlines without providing an equivalent high-contrast focus ring.
