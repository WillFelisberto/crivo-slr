---
name: Crivo SLR
description: "Daylight Lab Notebook — light-first academic evidence synthesis workspace for Human + AI collaboration."
colors:
  forest-teal: "#0f766e"
  forest-teal-hover: "#115e59"
  luminous-teal: "#14b8a6"
  ivory-paper: "#faf9f6"
  crisp-sheet: "#ffffff"
  parchment-mist: "#f2efe9"
  hairline-warm: "#e5e0d8"
  ink-graphite: "#1c1917"
  ink-secondary-light: "#44403c"
  ink-tertiary-light: "#78716c"
  charcoal-night: "#121417"
  charcoal-sheet: "#1a1d21"
  charcoal-elevated: "#24282e"
  hairline-charcoal: "#2e333b"
  ink-paper-dark: "#f5f3ef"
  ink-secondary-dark: "#d6d3cd"
  ink-tertiary-dark: "#9c968e"
  emerald-include: "#10b981"
  amber-editorial: "#b45309"
  rose-exclude: "#be123c"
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
    backgroundColor: "{colors.forest-teal}"
    textColor: "{colors.crisp-sheet}"
    rounded: "{rounded.md}"
    padding: "8px 16px"
  button-primary-hover:
    backgroundColor: "{colors.forest-teal-hover}"
  card-panel:
    backgroundColor: "{colors.crisp-sheet}"
    rounded: "{rounded.lg}"
    padding: "20px"
  input-field:
    backgroundColor: "{colors.ivory-paper}"
    textColor: "{colors.ink-graphite}"
    rounded: "{rounded.md}"
    padding: "8px 12px"
---

# Design System: Crivo SLR

## Overview

**Creative North Star: "The Daylight Lab Notebook"**

Crivo SLR is an **Operate-mode** scientific workbench designed for researchers reading hundreds of abstracts, PDFs, and quality matrices in daylight academic environments. Rather than generic dark-mode SaaS defaults, Crivo leads with **warm ivory paper** (`#faf9f6`), **graphite ink** (`#1c1917`), and **Deep Forest-Teal** (`#0f766e`) for primary navigation and actions, paired with a synchronized **Evening Charcoal** (`#121417`) dark theme and full Antigravity MCP App host-token inheritance.

**Key Characteristics:**
- Light-first paper-and-ink legibility (`#faf9f6` / `#ffffff` / `#1c1917`), with effortless Dark Mode toggle (`#121417` / `#1a1d21` / `#f5f3ef`).
- Strict separation between **Brand/Navigation** (`Forest-Teal` `#0f766e`) and **Screening Verdicts** (`Emerald` Include, `Amber` Maybe/Blind, `Rose` Exclude).
- Tabular numerals (`tabular-nums`) across all counts, Kappa scores, star ratings, and PRISMA 2020 diagrams.

## Colors

### Primary (Brand & Navigation)
- **Forest Teal** (`#0f766e` / hover `#115e59`, dark `#14b8a6`): Primary CTAs, active tab indicator, brand mark, `:focus-visible` ring, and text selection tint.

### Neutral (Light Mode — Default)
- **Ivory Paper** (`#faf9f6`): Root canvas (`--crivo-bg-primary`) and input fields.
- **Crisp Sheet** (`#ffffff`): Elevated cards, sticky top bar, modals, and workbench panels (`--crivo-bg-secondary`).
- **Parchment Mist** (`#f2efe9`): Secondary chips, badges, and table headers (`--crivo-bg-tertiary`).
- **Warm Hairline** (`#e5e0d8`): 1px structural borders (`--crivo-border`).
- **Graphite Inks:** `#1c1917` primary, `#44403c` secondary, `#78716c` tertiary.

### Neutral (Dark Mode — Evening Lab)
- **Charcoal Night** (`#121417`): Root canvas (`--crivo-bg-primary`).
- **Charcoal Sheet** (`#1a1d21`): Cards, modals, and panels (`--crivo-bg-secondary`).
- **Charcoal Elevated** (`#24282e`): Chips and secondary fills (`--crivo-bg-tertiary`).
- **Charcoal Hairline** (`#2e333b`): 1px structural borders (`--crivo-border`).
- **Paper Inks (Dark):** `#f5f3ef` primary, `#d6d3cd` secondary, `#9c968e` tertiary.

### Semantic Screening & Status
- **Emerald (`#10b981`):** `Include` decision, inclusion keyword highlights, verified email.
- **Editorial Amber (`#b45309` / `#f59e0b`):** `Maybe` decision, `True Blind Mode` active warning, pending verification/invitations.
- **Editorial Rose (`#be123c` / `#f43f5e`):** `Exclude` decision, exclusion keyword highlights, validation errors, destructive actions.

### Named Rules
**The Brand vs. Verdict Rule.** Reserve `Forest-Teal` (`--crivo-accent`) for navigation and primary CTAs, and reserve `Emerald` / `Amber` / `Rose` strictly for methodological screening verdicts and status alerts.

## Typography

**Display & Body Font:** `Inter` (falling back to `system-ui, -apple-system, sans-serif`, or host `--font-sans` in MCP App).
**Monospace Font:** System monospace (`font-mono`) reserved strictly for identifiers (`@username`, `DOI`, `PMID`, `RQ-1`, `CI-1`, `CE-1`), keyboard shortcut badges, and tabular metrics.

### Hierarchy
- **Display** (`700`, `1.5rem`, `1.25`, `-0.02em`): Dashboard heading (`dashTitle`).
- **Headline** (`600`, `1rem`, `1.35`): Modal titles (`AuthScreen`, `AccountModal`) and brand header.
- **Title** (`600`, `0.875rem`, `1.4`): Section cards (`ProtocolTab`, `ConflictsTab`, `PrismaExportTab`).
- **Body** (`400`, `0.75rem`–`0.875rem`, `1.5`): Abstracts, table cells, form inputs, and evidence quotes.
- **Label** (`600`, `0.6875rem`, `0.05em`, uppercase): Facet group headers, form section headers, and table column headers.

### Named Rules
**The Tabular Numerals Rule.** Every numerical column, facet counter, Cohen's Kappa value, and PRISMA flow count uses `font-variant-numeric: tabular-nums`.

## Layout

- **Top Chrome:** Sticky header (`z-20`, `backdrop-blur`) with review context breadcrumb, `@username` account trigger, locale (`PT-BR`/`EN`) & theme toggles, and logout (Web only).
- **Tab Navigation:** Horizontal `role="tablist"` bar under the header for the 7 review stages (`Protocol`, `Import`, `Workbench`, `Extraction`, `Conflicts`, `PRISMA`, `Audit`).
- **Content Containers:** `max-w-6xl mx-auto px-4 py-6` for structured tabs; full-bleed `w-full px-4 py-4` in `WorkbenchTab` and `ExtractionTab`.

## Elevation & Depth

Tonal layering + crisp 1px borders (`--crivo-border`) without decorative drop shadows at rest. Modals use `bg-black/60` backdrop + `shadow-2xl`; focus uses `2px solid var(--crivo-accent)` with `2px` offset.

## Shapes

- **Panels & Cards:** `12px` (`rounded-xl`) for section cards; `16px` (`rounded-2xl`) for auth and account modals.
- **Controls & Inputs:** `8px` (`rounded-lg`) for buttons, inputs, selects, and textareas.
- **Badges & Facet Chips:** `6px` (`rounded-md`) for tags; `9999px` (`rounded-full`) for status pills.

## Components

- **Buttons:** Primary CTAs use `bg-teal-700 hover:bg-teal-800 dark:bg-teal-600 dark:hover:bg-teal-500 text-white`; destructive actions use inline 2-step `Confirm` / `Cancel`; icon-only buttons carry `title` and `aria-label`.
- **Modals:** `role="dialog"`, `aria-modal="true"`, `aria-labelledby`, and `Escape` dismissal.
- **Browser Surfaces:** Styled `::selection` (`--crivo-accent-soft`), `accent-color: var(--crivo-accent)`, thin themed scrollbars, and `prefers-reduced-motion` support.

## Do's and Don'ts

### Do:
- **Do** use `--crivo-*` CSS variables so both standalone Web and Antigravity MCP App themes stay synchronized.
- **Do** keep every user-facing string in `frontend/src/i18n/index.ts` (`PT-BR` and `EN`).
- **Do** use inline 2-step confirmation for destructive or irreversible methodological actions (deleting a review, unblinding, removing a member).

### Don't:
- **Don't** hardcode English strings in UI components or facet headers.
- **Don't** use gradient text, decorative blur blobs, or `border-l-2` accent stripes on cards.
- **Don't** strip `:focus-visible` outlines without providing an equivalent high-contrast focus ring.
