import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  BookOpen,
  Bot,
  Check,
  Columns3,
  Copy,
  Download,
  FileText,
  FileUp,
  HelpCircle,
  Highlighter,
  History,
  Keyboard,
  PanelLeftClose,
  PanelLeftOpen,
  RotateCcw,
  Rows2,
  Search,
  Sparkles,
  Star,
  Tag,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import type { Dictionary } from '../i18n';
import { transport, type SurfaceMode } from '../lib/transport';
import {
  createDefaultShortcutPreferences,
  formatKeyboardEventCombo,
  isEditableTarget,
  loadLocalShortcutPreferences,
  normalizeKeyCombo,
  saveLocalShortcutPreferences,
  validateShortcutConfig,
  type ShortcutActionId,
  type ShortcutPreferences,
} from '../lib/shortcuts';
import { LibraryAttachModal } from './LibraryAttachModal';
import { AttachmentsBar } from './AttachmentsBar';
import { hasReviewPermission } from '../types/crivo';
import type {
  ArticleFullTextResponse,
  ArticleScreeningView,
  AttachmentType,
  BulkPdfConfirmAssignment,
  BulkPdfPreviewReport,
  DecisionValue,
  ReviewDetail,
  ReviewProtocol,
  ReviewSummary,
  ScreeningHistoryEntry,
  ScreeningStage,
  WorkbenchFacets,
  WorkbenchFilterParams,
} from '../types/crivo';

interface WorkbenchTabProps {
  t: Dictionary;
  review: ReviewDetail;
  surfaceMode: SurfaceMode;
}

interface HighlightRule {
  term: string;
  className: string;
}

const DIMENSION_COLORS: Record<string, string> = {
  purple: 'bg-purple-500/20 text-purple-700 dark:text-purple-300 border border-purple-500/40',
  blue: 'bg-sky-500/20 text-sky-700 dark:text-sky-300 border border-sky-500/40',
  amber: 'bg-amber-500/20 text-amber-700 dark:text-amber-300 border border-amber-500/40',
  emerald: 'bg-teal-500/20 text-teal-700 dark:text-teal-300 border border-teal-500/40',
  cyan: 'bg-cyan-500/20 text-cyan-700 dark:text-cyan-300 border border-cyan-500/40',
  indigo: 'bg-indigo-500/20 text-indigo-700 dark:text-indigo-300 border border-indigo-500/40',
};

function buildHighlightRules(protocol: ReviewProtocol): HighlightRule[] {
  const rules: HighlightRule[] = [];
  for (const kw of protocol.keywords_include) {
    if (kw.trim()) {
      rules.push({
        term: kw.trim(),
        className: 'bg-emerald-500/25 text-emerald-700 dark:text-emerald-300 border border-emerald-500/40 rounded px-0.5',
      });
    }
  }
  for (const kw of protocol.keywords_exclude) {
    if (kw.trim()) {
      rules.push({
        term: kw.trim(),
        className: 'bg-rose-500/25 text-rose-700 dark:text-rose-300 border border-rose-500/40 rounded px-0.5',
      });
    }
  }
  for (const dim of Object.values(protocol.framework_data)) {
    const cls = DIMENSION_COLORS[dim.color] || DIMENSION_COLORS.purple;
    for (const term of dim.terms) {
      if (term.trim()) {
        rules.push({ term: term.trim(), className: `${cls} rounded px-0.5` });
      }
    }
  }
  // Longest terms first so multi-word phrases match before single words
  return rules.sort((a, b) => b.term.length - a.term.length);
}

function renderHighlightedText(text: string, rules: HighlightRule[], enabled: boolean): React.ReactNode {
  if (!enabled || !text || rules.length === 0) return text;
  const escaped = rules.map((r) => r.term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  const regex = new RegExp(`\\b(${escaped.join('|')})\\b`, 'gi');
  const parts = text.split(regex);
  return parts.map((part, i) => {
    const matched = rules.find((r) => r.term.toLowerCase() === part.toLowerCase());
    if (!matched) return <React.Fragment key={i}>{part}</React.Fragment>;
    return (
      <mark key={i} className={matched.className}>
        {part}
      </mark>
    );
  });
}

function StarRatingDisplay({ rating }: { rating: number | null }) {
  if (rating === null) {
    return <span className="text-[11px] text-[var(--crivo-text-tertiary)]">-</span>;
  }
  return (
    <span className="inline-flex items-center gap-0.5 text-amber-400 text-xs font-semibold">
      <Star className="w-3.5 h-3.5 fill-amber-400" />
      {rating.toFixed(1)}
    </span>
  );
}

export const WorkbenchTab: React.FC<WorkbenchTabProps> = ({
  t,
  review,
  surfaceMode,
}) => {
  const canVote = hasReviewPermission(review.my_role, 'screen_and_extract');
  const canCurate = hasReviewPermission(review.my_role, 'import_and_curate');
  const hostCaps = transport.getHostCapabilities();

  const [facets, setFacets] = useState<WorkbenchFacets | null>(null);
  const [articles, setArticles] = useState<ArticleScreeningView[]>([]);
  const [totalArticlesCount, setTotalArticlesCount] = useState(0);
  const [pageIndex, setPageIndex] = useState(0);
  const pageSize = 50;
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [screeningStage, setScreeningStage] = useState<ScreeningStage>('tiab');
  const [filters, setFilters] = useState<WorkbenchFilterParams>({
    screening_stage: 'tiab',
    sort_by: 'created_asc',
    limit: 200,
  });
  const [searchInput, setSearchInput] = useState('');

  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [layoutMode, setLayoutMode] = useState<'horizontal' | 'vertical'>('horizontal');
  const [highlightsOn, setHighlightsOn] = useState(true);
  const [autoAdvance, setAutoAdvance] = useState(true);
  const [showShortcutsModal, setShowShortcutsModal] = useState(false);
  const [shortcutPrefs, setShortcutPrefs] = useState<ShortcutPreferences>(() =>
    loadLocalShortcutPreferences()
  );
  const [draftShortcuts, setDraftShortcuts] = useState<ShortcutPreferences>(() =>
    loadLocalShortcutPreferences()
  );
  const [shortcutErrors, setShortcutErrors] = useState<string[]>([]);
  const [shortcutSavedMsg, setShortcutSavedMsg] = useState<string | null>(null);
  const [newLabelHotkey, setNewLabelHotkey] = useState({ key: '', label: '' });
  const [newReasonHotkey, setNewReasonHotkey] = useState({ key: '', reason: '' });

  useEffect(() => {
    let cancelled = false;
    transport
      .getUserPreferences()
      .then((prefs) => {
        if (cancelled) return;
        const sc = prefs?.shortcuts as Partial<ShortcutPreferences> | undefined;
        if (sc && sc.actions) {
          const merged: ShortcutPreferences = {
            actions: { ...createDefaultShortcutPreferences().actions, ...sc.actions },
            labelHotkeys: sc.labelHotkeys || {},
            reasonHotkeys: sc.reasonHotkeys || {},
          };
          setShortcutPrefs(merged);
          setDraftShortcuts(merged);
          saveLocalShortcutPreferences(merged);
        }
      })
      .catch(() => {
        // Offline / fallback to local preferences
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const [sidebarWidth, setSidebarWidth] = useState<number>(() => {
    try {
      const saved = Number(window.localStorage.getItem('crivo_wb_sidebar_w'));
      return saved >= 190 && saved <= 420 ? saved : 256;
    } catch {
      return 256;
    }
  });
  const [tableHeight, setTableHeight] = useState<number>(() => {
    try {
      const saved = Number(window.localStorage.getItem('crivo_wb_table_h'));
      return saved >= 140 && saved <= 560 ? saved : 240;
    } catch {
      return 240;
    }
  });
  const [verticalSplitPct, setVerticalSplitPct] = useState<number>(() => {
    try {
      const saved = Number(window.localStorage.getItem('crivo_wb_split_pct'));
      return saved >= 26 && saved <= 68 ? saved : 42;
    } catch {
      return 42;
    }
  });
  const [activeDrag, setActiveDrag] = useState<'sidebar' | 'horizontal' | 'vertical' | null>(
    null
  );
  const splitContainerRef = useRef<HTMLDivElement | null>(null);

  const [selectedIndex, setSelectedIndex] = useState(0);
  const [bulkIds, setBulkIds] = useState<Set<string>>(new Set());
  const [bulkReason, setBulkReason] = useState('');

  // Reader form state for active article
  const [reasonInput, setReasonInput] = useState('');
  const [notesInput, setNotesInput] = useState('');
  const [quoteInput, setQuoteInput] = useState('');
  const [labelInput, setLabelInput] = useState('');
  const [pendingLabels, setPendingLabels] = useState<string[]>([]);
  const [saveStatus, setSaveStatus] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle');
  const [historyOpen, setHistoryOpen] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyEntries, setHistoryEntries] = useState<ScreeningHistoryEntry[]>([]);
  const saveTimerRef = useRef<number | null>(null);

  // Copy to Review modal state
  const [copyModalIds, setCopyModalIds] = useState<string[] | null>(null);
  const [copyTargets, setCopyTargets] = useState<ReviewSummary[]>([]);
  const [copyTargetId, setCopyTargetId] = useState('');
  const [copyFields, setCopyFields] = useState<string[]>([
    'abstract',
    'authors',
    'year',
    'journal',
    'doi',
    'pmid',
    'arxiv_id',
    'url',
    'keywords',
  ]);
  const [copyPdfs, setCopyPdfs] = useState(false);
  const [copyLabels, setCopyLabels] = useState(false);
  const [copySkipDup, setCopySkipDup] = useState(true);
  const [copyDecisions, setCopyDecisions] = useState(false);
  const [libraryAttachArticleId, setLibraryAttachArticleId] = useState<string | null>(null);

  // Side-by-side PDF reader state
  const [pdfOpen, setPdfOpen] = useState(false);
  const [pdfBlobUrl, setPdfBlobUrl] = useState<string | null>(null);
  const [pdfPage, setPdfPage] = useState<number>(1);
  const [pdfFulltext, setPdfFulltext] = useState<ArticleFullTextResponse | null>(null);
  const [selectedAttachmentId, setSelectedAttachmentId] = useState<string | null>(null);
  const [attachmentRefreshNonce, setAttachmentRefreshNonce] = useState(0);

  // Bulk PDF auto-match preview modal state
  const [bulkPreview, setBulkPreview] = useState<BulkPdfPreviewReport | null>(null);
  const [bulkAssign, setBulkAssign] = useState<
    Record<string, { articleId: string; attachmentType: AttachmentType }>
  >({});

  const labelInputRef = useRef<HTMLInputElement | null>(null);
  const notesInputRef = useRef<HTMLTextAreaElement | null>(null);
  const bulkPdfInputRef = useRef<HTMLInputElement | null>(null);
  const singlePdfInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!activeDrag) return;
    const onPointerMove = (ev: PointerEvent) => {
      if (activeDrag === 'sidebar') {
        const next = Math.min(420, Math.max(190, Math.round(ev.clientX - 16)));
        setSidebarWidth(next);
      } else if (activeDrag === 'horizontal' && splitContainerRef.current) {
        const rect = splitContainerRef.current.getBoundingClientRect();
        const next = Math.min(560, Math.max(140, Math.round(ev.clientY - rect.top)));
        setTableHeight(next);
      } else if (activeDrag === 'vertical' && splitContainerRef.current) {
        const rect = splitContainerRef.current.getBoundingClientRect();
        if (rect.width > 0) {
          const pct = Math.min(68, Math.max(26, Math.round(((ev.clientX - rect.left) / rect.width) * 100)));
          setVerticalSplitPct(pct);
        }
      }
    };
    const stopDrag = () => {
      setActiveDrag(null);
      try {
        window.localStorage.setItem('crivo_wb_sidebar_w', String(sidebarWidth));
        window.localStorage.setItem('crivo_wb_table_h', String(tableHeight));
        window.localStorage.setItem('crivo_wb_split_pct', String(verticalSplitPct));
      } catch {
        // ignore storage errors in isolated iframes
      }
    };
    window.addEventListener('pointermove', onPointerMove);
    window.addEventListener('pointerup', stopDrag);
    window.addEventListener('pointercancel', stopDrag);
    window.addEventListener('blur', stopDrag);
    return () => {
      window.removeEventListener('pointermove', onPointerMove);
      window.removeEventListener('pointerup', stopDrag);
      window.removeEventListener('pointercancel', stopDrag);
      window.removeEventListener('blur', stopDrag);
    };
  }, [activeDrag, sidebarWidth, tableHeight, verticalSplitPct]);

  const highlightRules = useMemo(
    () => buildHighlightRules(review.protocol),
    [review.protocol]
  );

  const activeView = articles[selectedIndex] ?? null;

  const loadWorkbench = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [f, pageRes] = await Promise.all([
        transport.getFacets(review.id, screeningStage),
        transport.queryWorkbenchPaginated(review.id, {
          ...filters,
          screening_stage: screeningStage,
          limit: pageSize,
          offset: pageIndex * pageSize,
        }),
      ]);
      setFacets(f);
      setArticles(pageRes.items);
      setTotalArticlesCount(pageRes.total_count);
      setSelectedIndex((prev) =>
        pageRes.items.length === 0 ? 0 : Math.min(prev, pageRes.items.length - 1)
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load workbench.');
    } finally {
      setLoading(false);
    }
  }, [review.id, screeningStage, filters, pageIndex]);

  const prevQueryKeyRef = useRef<string>(`${review.id}|${screeningStage}|${JSON.stringify(filters)}`);

  useEffect(() => {
    const nextKey = `${review.id}|${screeningStage}|${JSON.stringify(filters)}`;
    if (prevQueryKeyRef.current !== nextKey) {
      prevQueryKeyRef.current = nextKey;
      if (pageIndex !== 0) {
        setPageIndex(0);
        return;
      }
    }
    void loadWorkbench();
  }, [review.id, screeningStage, filters, pageIndex, loadWorkbench]);

  // Sync reader inputs when active article changes
  useEffect(() => {
    if (saveTimerRef.current) {
      window.clearTimeout(saveTimerRef.current);
      saveTimerRef.current = null;
    }
    setSaveStatus('idle');
    if (!activeView) {
      setReasonInput('');
      setNotesInput('');
      setQuoteInput('');
      setPendingLabels([]);
      setHistoryEntries([]);
      return;
    }
    const myDec =
      screeningStage === 'tiab'
        ? activeView.my_tiab_decision
        : activeView.my_fulltext_decision;
    const myAnn = activeView.my_annotation;
    setReasonInput(myDec?.exclusion_reason ?? '');
    setNotesInput(myAnn?.notes ?? myDec?.notes ?? '');
    setQuoteInput(myAnn?.evidence_quote ?? myDec?.evidence_quote ?? '');
    setPendingLabels(myAnn?.labels ?? myDec?.labels ?? []);
    if (historyOpen) {
      setHistoryLoading(true);
      void transport
        .getScreeningHistory(review.id, {
          articleId: activeView.article.id,
          stage: screeningStage,
          limit: 50,
        })
        .then(setHistoryEntries)
        .catch(() => setHistoryEntries([]))
        .finally(() => setHistoryLoading(false));
    }
  }, [activeView?.article.id, screeningStage, historyOpen, review.id]);

  useEffect(() => {
    setSelectedAttachmentId(null);
    setPdfPage(1);
  }, [activeView?.article.id]);

  // Clean up Blob URL when switching articles or closing PDF
  useEffect(() => {
    let cancelled = false;
    let activeUrl: string | null = null;

    if (!pdfOpen || !activeView || activeView.article.pdf_status !== 'uploaded') {
      setPdfBlobUrl(null);
      setPdfFulltext(null);
      return;
    }

    (async () => {
      try {
        if (surfaceMode === 'web') {
          const url = await transport.fetchPdfBlobUrl(
            activeView.article.id,
            selectedAttachmentId
          );
          if (!cancelled && url) {
            activeUrl = url;
            setPdfBlobUrl(url);
          }
        }
        const ft = await transport.getArticleFulltext(
          activeView.article.id,
          undefined,
          selectedAttachmentId
        );
        if (!cancelled) setPdfFulltext(ft);
      } catch {
        // Ignore transient PDF load error
      }
    })();

    return () => {
      cancelled = true;
      if (activeUrl) URL.revokeObjectURL(activeUrl);
    };
  }, [
    pdfOpen,
    activeView?.article.id,
    activeView?.article.pdf_status,
    selectedAttachmentId,
    attachmentRefreshNonce,
    surfaceMode,
  ]);

  const castVote = useCallback(
    async (
      decision: DecisionValue,
      overrideReason?: string,
      autoAdvance = false
    ) => {
      if (!activeView || !canVote) return;
      const effectiveReason = overrideReason ?? reasonInput;
      if (
        screeningStage === 'fulltext' &&
        decision === 'exclude' &&
        !effectiveReason.trim()
      ) {
        setError('Full-text exclusion requires an exclusion reason (PRISMA 2020).');
        return;
      }
      setError(null);
      try {
        const myDec =
          screeningStage === 'tiab'
            ? activeView.my_tiab_decision
            : activeView.my_fulltext_decision;
        const effectiveLabels =
          pendingLabels.length > 0 ? pendingLabels : myDec?.labels ?? [];
        await transport.submitDecisions(review.id, screeningStage, [
          {
            article_id: activeView.article.id,
            decision,
            exclusion_reason: decision === 'exclude' ? effectiveReason || null : null,
            labels: effectiveLabels,
            notes: notesInput,
            evidence_quote: quoteInput,
          },
        ]);
        const [updatedView, updatedFacets] = await Promise.all([
          transport.getArticleView(activeView.article.id, screeningStage),
          transport.getFacets(review.id, screeningStage),
        ]);
        setFacets(updatedFacets);
        setArticles((prev) =>
          prev.map((item) =>
            item.article.id === updatedView.article.id ? updatedView : item
          )
        );
        if (autoAdvance) {
          const nextIdx = articles.findIndex(
            (a, idx) =>
              idx > selectedIndex &&
              (screeningStage === 'tiab' ? !a.my_tiab_decision : !a.my_fulltext_decision)
          );
          if (nextIdx !== -1) {
            setSelectedIndex(nextIdx);
          } else if (selectedIndex + 1 < articles.length) {
            setSelectedIndex(selectedIndex + 1);
          }
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to submit decision.');
      }
    },
    [
      activeView,
      canVote,
      reasonInput,
      pendingLabels,
      notesInput,
      quoteInput,
      screeningStage,
      autoAdvance,
      review.id,
      articles,
      selectedIndex,
    ]
  );

  // Configurable Keyboard shortcuts (defaults: I, E, M, J/K, 1-9, L, N, H, P, Space, ?)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (isEditableTarget(e.target)) return;

      if (e.key === 'Escape' && showShortcutsModal) {
        e.preventDefault();
        setShowShortcutsModal(false);
        return;
      }

      const combo = formatKeyboardEventCombo(e);
      if (!combo) return;

      const acts = shortcutPrefs.actions;
      if (combo === normalizeKeyCombo(acts.toggleHelp)) {
        e.preventDefault();
        setDraftShortcuts(shortcutPrefs);
        setShortcutErrors([]);
        setShortcutSavedMsg(null);
        setShowShortcutsModal((v) => !v);
        return;
      }
      if (showShortcutsModal || copyModalIds) return;

      if (combo === normalizeKeyCombo(acts.toggleHighlights)) {
        e.preventDefault();
        setHighlightsOn((v) => !v);
        return;
      }
      if (combo === normalizeKeyCombo(acts.openPdf)) {
        e.preventDefault();
        setPdfOpen((v) => !v);
        return;
      }
      if (combo === normalizeKeyCombo(acts.nextArticle) || e.key === 'ArrowDown') {
        e.preventDefault();
        setSelectedIndex((i) => Math.min(articles.length - 1, i + 1));
        return;
      }
      if (combo === normalizeKeyCombo(acts.prevArticle) || e.key === 'ArrowUp') {
        e.preventDefault();
        setSelectedIndex((i) => Math.max(0, i - 1));
        return;
      }
      if (combo === normalizeKeyCombo(acts.focusLabels)) {
        e.preventDefault();
        labelInputRef.current?.focus();
        return;
      }
      if (combo === normalizeKeyCombo(acts.focusNotes)) {
        e.preventDefault();
        notesInputRef.current?.focus();
        return;
      }
      if (combo === normalizeKeyCombo(acts.include)) {
        e.preventDefault();
        void castVote('include', undefined, autoAdvance);
        return;
      }
      if (combo === normalizeKeyCombo(acts.exclude)) {
        e.preventDefault();
        void castVote('exclude', undefined, autoAdvance);
        return;
      }
      if (combo === normalizeKeyCombo(acts.maybe)) {
        e.preventDefault();
        void castVote('maybe', undefined, autoAdvance);
        return;
      }
      if (combo === normalizeKeyCombo(acts.nextUndecided)) {
        const targetEl = e.target as HTMLElement | null;
        if (targetEl?.closest?.('button, a, [role="button"]')) return;
        e.preventDefault();
        const nextIdx = articles.findIndex(
          (a, idx) =>
            idx > selectedIndex &&
            (screeningStage === 'tiab' ? !a.my_tiab_decision : !a.my_fulltext_decision)
        );
        if (nextIdx !== -1) setSelectedIndex(nextIdx);
        return;
      }

      // Custom label hotkey
      const mappedLabel = Object.entries(shortcutPrefs.labelHotkeys).find(
        ([k]) => normalizeKeyCombo(k) === combo
      )?.[1];
      if (mappedLabel && activeView) {
        e.preventDefault();
        const currentLabels = activeView.my_annotation?.labels || [];
        const exists = currentLabels.includes(mappedLabel);
        const nextLabels = exists
          ? currentLabels.filter((l: string) => l !== mappedLabel)
          : [...currentLabels, mappedLabel];
        void transport
          .saveAnnotation(review.id, activeView.article.id, screeningStage, {
            labels: nextLabels,
          })
          .then((saved) => {
            setArticles((prev) =>
              prev.map((a) =>
                a.article.id === activeView.article.id
                  ? { ...a, my_annotation: saved }
                  : a
              )
            );
          });
        return;
      }

      // Custom exclusion reason hotkey
      const mappedReason = Object.entries(shortcutPrefs.reasonHotkeys).find(
        ([k]) => normalizeKeyCombo(k) === combo
      )?.[1];
      if (mappedReason) {
        e.preventDefault();
        setReasonInput(mappedReason);
        void castVote('exclude', mappedReason, autoAdvance);
        return;
      }

      if (!e.ctrlKey && !e.metaKey && !e.altKey && /^[1-9]$/.test(e.key)) {
        const idx = Number(e.key) - 1;
        const reason = review.protocol.exclusion_reasons[idx];
        if (reason) {
          e.preventDefault();
          setReasonInput(reason);
          void castVote('exclude', reason, false);
        }
      }
    };

    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [
    articles,
    activeView,
    selectedIndex,
    screeningStage,
    autoAdvance,
    showShortcutsModal,
    copyModalIds,
    shortcutPrefs,
    review.id,
    review.protocol.exclusion_reasons,
    castVote,
  ]);

  const persistAnnotation = useCallback(
    async (patch: {
      notes?: string;
      labels?: string[];
      evidence_quote?: string;
    }) => {
      if (!activeView || !canVote) return;
      setSaveStatus('saving');
      setError(null);
      try {
        await transport.saveAnnotation(
          review.id,
          activeView.article.id,
          screeningStage,
          patch
        );
        const [updatedView, updatedFacets] = await Promise.all([
          transport.getArticleView(activeView.article.id, screeningStage),
          transport.getFacets(review.id, screeningStage),
        ]);
        setFacets(updatedFacets);
        setArticles((prev) =>
          prev.map((item) =>
            item.article.id === updatedView.article.id ? updatedView : item
          )
        );
        setSaveStatus('saved');
        if (historyOpen) {
          void transport
            .getScreeningHistory(review.id, {
              articleId: activeView.article.id,
              stage: screeningStage,
              limit: 50,
            })
            .then(setHistoryEntries)
            .catch(() => {});
        }
      } catch (err) {
        setSaveStatus('error');
        setError(err instanceof Error ? err.message : t.wbSaveError);
      }
    },
    [activeView, canVote, review.id, screeningStage, historyOpen, t.wbSaveError]
  );

  const scheduleAnnotationSave = useCallback(
    (patch: { notes?: string; evidence_quote?: string }) => {
      if (saveTimerRef.current) window.clearTimeout(saveTimerRef.current);
      setSaveStatus('saving');
      saveTimerRef.current = window.setTimeout(() => {
        saveTimerRef.current = null;
        void persistAnnotation(patch);
      }, 650);
    },
    [persistAnnotation]
  );

  const handleUndoLastAction = async () => {
    if (!activeView || !canVote) return;
    setError(null);
    setNotice(null);
    try {
      await transport.undoLastAction(
        review.id,
        activeView.article.id,
        screeningStage
      );
      const [updatedView, updatedFacets] = await Promise.all([
        transport.getArticleView(activeView.article.id, screeningStage),
        transport.getFacets(review.id, screeningStage),
      ]);
      setFacets(updatedFacets);
      setArticles((prev) =>
        prev.map((item) =>
          item.article.id === updatedView.article.id ? updatedView : item
        )
      );
      const myDec =
        screeningStage === 'tiab'
          ? updatedView.my_tiab_decision
          : updatedView.my_fulltext_decision;
      const myAnn = updatedView.my_annotation;
      setReasonInput(myDec?.exclusion_reason ?? '');
      setNotesInput(myAnn?.notes ?? myDec?.notes ?? '');
      setQuoteInput(myAnn?.evidence_quote ?? myDec?.evidence_quote ?? '');
      setPendingLabels(myAnn?.labels ?? myDec?.labels ?? []);
      setNotice(t.wbUndoSuccess);
      if (historyOpen) {
        void transport
          .getScreeningHistory(review.id, {
            articleId: activeView.article.id,
            stage: screeningStage,
            limit: 50,
          })
          .then(setHistoryEntries)
          .catch(() => {});
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Undo failed.');
    }
  };

  const toggleLabel = async (rawLabel: string) => {
    const clean = rawLabel.trim();
    if (!activeView || !clean) return;
    const current = activeView.my_annotation?.labels ?? activeView.my_tiab_decision?.labels ?? pendingLabels;
    const baseLabels =
      screeningStage === 'tiab'
        ? (activeView.my_annotation?.labels ?? activeView.my_tiab_decision?.labels ?? pendingLabels)
        : (activeView.my_annotation?.labels ?? activeView.my_fulltext_decision?.labels ?? pendingLabels);
    void current;
    const nextLabels = baseLabels.includes(clean)
      ? baseLabels.filter((l) => l !== clean)
      : [...baseLabels, clean];
    setPendingLabels(nextLabels);
    await persistAnnotation({ labels: nextLabels });
  };

  const handleAddLabel = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = labelInput.trim();
    if (!activeView || !clean) return;
    setLabelInput('');
    const baseLabels =
      screeningStage === 'tiab'
        ? (activeView.my_annotation?.labels ?? activeView.my_tiab_decision?.labels ?? pendingLabels)
        : (activeView.my_annotation?.labels ?? activeView.my_fulltext_decision?.labels ?? pendingLabels);
    const nextLabels = Array.from(new Set([...baseLabels, clean]));
    setPendingLabels(nextLabels);
    await persistAnnotation({ labels: nextLabels });
  };

  const handleEnrollFulltext = async (ids: string[]) => {
    if (ids.length === 0) return;
    setBusy(true);
    setError(null);
    try {
      const res = await transport.enrollArticlesInStage(review.id, ids, 'fulltext');
      setBulkIds(new Set());
      setNotice(
        `${t.wbEnrollFulltext}: +${res.enrolled_count} (${res.already_enrolled_count} already enrolled).`
      );
      await loadWorkbench();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to enroll in Full-Text.');
    } finally {
      setBusy(false);
    }
  };

  const handleBulkVote = async (decision: DecisionValue) => {
    if (bulkIds.size === 0) return;
    if (decision === 'exclude' && !bulkReason.trim()) {
      setError(t.wbReasonPlaceholder);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await transport.submitDecisions(
        review.id,
        screeningStage,
        Array.from(bulkIds).map((id) => ({
          article_id: id,
          decision,
          exclusion_reason: decision === 'exclude' ? bulkReason.trim() : null,
        }))
      );
      setBulkIds(new Set());
      setBulkReason('');
      await loadWorkbench();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Bulk action failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleComputeRatings = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const rep = await transport.computeRatings(review.id);
      setNotice(
        `ML Compute Ratings: ${rep.articles_rated_count} articles scored (trained on ${rep.trained_on_count} decisions).`
      );
      await loadWorkbench();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Compute Ratings failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleFetchOaPdfs = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const rep = await transport.fetchOpenAccessPdfs(review.id);
      setNotice(
        `Open Access PDFs: ${rep.downloaded_count} downloaded, ${rep.already_uploaded_count} already present, ${rep.not_found_count} not found.`
      );
      await loadWorkbench();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'OA PDF retrieval failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleBulkPdfFiles = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []);
    if (files.length === 0) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const rep = await transport.previewBulkPdfMatches(review.id, files);
      const initial: Record<string, { articleId: string; attachmentType: AttachmentType }> = {};
      for (const item of rep.items) {
        if (item.staging_id) {
          initial[item.staging_id] = {
            articleId:
              item.match_status === 'matched' && item.suggested_article_id
                ? item.suggested_article_id
                : '',
            attachmentType: 'published',
          };
        }
      }
      setBulkAssign(initial);
      setBulkPreview(rep);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Bulk PDF preview failed.');
    } finally {
      setBusy(false);
      if (bulkPdfInputRef.current) bulkPdfInputRef.current.value = '';
    }
  };

  const handleConfirmBulkPreview = async () => {
    if (!bulkPreview) return;
    const assignments: BulkPdfConfirmAssignment[] = [];
    for (const item of bulkPreview.items) {
      if (!item.staging_id) continue;
      const chosen = bulkAssign[item.staging_id];
      if (chosen?.articleId) {
        assignments.push({
          staging_id: item.staging_id,
          article_id: chosen.articleId,
          attachment_type: chosen.attachmentType,
          is_primary: true,
        });
      }
    }
    if (assignments.length === 0) {
      setBulkPreview(null);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const attached = await transport.confirmBulkPdfMatches(review.id, assignments);
      setBulkPreview(null);
      setNotice(`Bulk PDF Upload: ${attached.length}/${bulkPreview.total_files} attached.`);
      await loadWorkbench();
      setAttachmentRefreshNonce((n) => n + 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Bulk PDF confirm failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleSinglePdfFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !activeView) return;
    setBusy(true);
    setError(null);
    try {
      await transport.uploadArticlePdf(review.id, activeView.article.id, file);
      setPdfOpen(true);
      await loadWorkbench();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'PDF upload failed.');
    } finally {
      setBusy(false);
      if (singlePdfInputRef.current) singlePdfInputRef.current.value = '';
    }
  };

  const handleJumpToEvidence = async (quote: string, pageHint: number | null) => {
    if (!activeView) return;
    setPdfOpen(true);
    if (pageHint) {
      setPdfPage(pageHint);
      return;
    }
    if (quote) {
      try {
        const loc = await transport.locateEvidence(activeView.article.id, quote);
        if (loc.found && loc.page) setPdfPage(loc.page);
      } catch {
        // fallback to page 1
      }
    }
  };

  const handleDetachPdf = async (articleId: string) => {
    setBusy(true);
    setError(null);
    try {
      await transport.detachArticlePdf(review.id, articleId);
      setPdfOpen(false);
      await loadWorkbench();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Detach PDF failed.');
    } finally {
      setBusy(false);
    }
  };

  const toggleFacet = (patch: Partial<WorkbenchFilterParams>) => {
    setFilters((prev) => ({ ...prev, ...patch }));
  };

  const handleSoftDeleteArticles = async (ids: string[]) => {
    if (!canCurate || ids.length === 0) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await transport.softDeleteArticles(review.id, ids);
      setBulkIds(new Set());
      setNotice(`${res.affected_count} -> ${t.wbTrashView}`);
      await loadWorkbench();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Move to trash failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleRestoreArticles = async (ids: string[]) => {
    if (!canCurate || ids.length === 0) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await transport.restoreArticles(review.id, ids);
      setBulkIds(new Set());
      setNotice(`${res.affected_count} -> ${t.wbActiveView}`);
      await loadWorkbench();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Restore failed.');
    } finally {
      setBusy(false);
    }
  };

  const handlePurgeArticles = async (ids: string[]) => {
    if (review.my_role !== 'owner' || ids.length === 0) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await transport.purgeDeletedArticles(review.id, ids, true);
      setBulkIds(new Set());
      setNotice(`${t.wbPurgeArticles}: ${res.affected_count}`);
      await loadWorkbench();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Purge failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleExportTrashCsv = async () => {
    setError(null);
    try {
      const text = await transport.exportArticlesText(review.id, 'csv', 'deleted');
      const blob = new Blob([text], { type: 'text/csv;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `crivo_${review.id}_trash.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Trash export failed.');
    }
  };

  const openCopyModal = async (ids: string[]) => {
    if (!canCurate || ids.length === 0) return;
    setError(null);
    setCopyDecisions(false);
    setCopyModalIds(ids);
    try {
      const allActive = await transport.listReviews('active');
      const others = allActive.filter((r) => r.id !== review.id);
      setCopyTargets(others);
      setCopyTargetId(others[0]?.id ?? '');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load reviews.');
    }
  };

  const handleSubmitCopy = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!copyModalIds || !copyTargetId) return;
    setBusy(true);
    setError(null);
    try {
      const res = await transport.copyArticlesBetweenReviews(review.id, {
        target_review_id: copyTargetId,
        article_ids: copyModalIds,
        fields: copyFields,
        copy_pdfs: copyPdfs,
        copy_labels: copyLabels,
        skip_duplicates: copySkipDup,
        copy_decisions: review.blind_mode ? false : copyDecisions,
      });
      setCopyModalIds(null);
      setBulkIds(new Set());
      setNotice(
        `${t.copyResultNotice}: ${res.copied_count} copied, ${res.skipped_duplicate_count} skipped, ${res.pdfs_copied_count} PDFs.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Copy failed.');
    } finally {
      setBusy(false);
    }
  };

  const clearAllFilters = () => {
    setSearchInput('');
    setFilters({ screening_stage: screeningStage, sort_by: 'created_asc', limit: 200 });
  };

  const myActiveDecision = activeView
    ? screeningStage === 'tiab'
      ? activeView.my_tiab_decision
      : activeView.my_fulltext_decision
    : null;

  return (
    <div className="flex flex-col gap-3">
      {/* Top Toolbar */}
      <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-3 py-2.5 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setSidebarOpen((v) => !v)}
            className="p-2 rounded-lg border border-[var(--crivo-border)] hover:border-emerald-500 cursor-pointer"
            title={t.wbFacetsTitle}
            aria-label={t.wbFacetsTitle}
          >
            {sidebarOpen ? (
              <PanelLeftClose className="w-4 h-4" />
            ) : (
              <PanelLeftOpen className="w-4 h-4" />
            )}
          </button>

          {/* TIAB / Full-Text Switch */}
          <div className="inline-flex rounded-lg border border-[var(--crivo-border)] p-0.5 bg-[var(--crivo-bg-primary)] text-xs">
            <button
              type="button"
              onClick={() => setScreeningStage('tiab')}
              className={`px-2.5 py-1 rounded-md font-medium cursor-pointer ${
                screeningStage === 'tiab'
                  ? 'bg-emerald-600 text-white'
                  : 'text-[var(--crivo-text-secondary)]'
              }`}
            >
              {t.wbStageTiab}
            </button>
            <button
              type="button"
              onClick={() => setScreeningStage('fulltext')}
              className={`px-2.5 py-1 rounded-md font-medium cursor-pointer ${
                screeningStage === 'fulltext'
                  ? 'bg-emerald-600 text-white'
                  : 'text-[var(--crivo-text-secondary)]'
              }`}
            >
              {t.wbStageFulltext}
            </button>
          </div>

          {/* Search */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              toggleFacet({ search: searchInput });
            }}
            className="relative"
          >
            <Search className="w-3.5 h-3.5 absolute left-2.5 top-2.5 text-[var(--crivo-text-tertiary)]" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder={t.wbSearchPlaceholder}
              className="pl-8 pr-3 py-1.5 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] text-xs w-52 sm:w-64"
            />
          </form>

          {/* Sort */}
          <select
            value={filters.sort_by || 'created_asc'}
            onChange={(e) =>
              toggleFacet({
                sort_by: e.target.value as WorkbenchFilterParams['sort_by'],
              })
            }
            className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5 text-xs"
          >
            <option value="created_asc">{t.wbTableOrder}</option>
            <option value="rating_desc">{t.wbTableRating}</option>
            <option value="year_desc">{t.wbTableYear}</option>
            <option value="title_asc">{t.wbTableTitleAsc}</option>
          </select>

          <button
            type="button"
            onClick={() => setAutoAdvance((v) => !v)}
            aria-pressed={autoAdvance}
            className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
              autoAdvance
                ? 'border-emerald-500/60 bg-emerald-500/15 text-emerald-500'
                : 'border-[var(--crivo-border)] text-[var(--crivo-text-secondary)]'
            }`}
          >
            {t.wbAutoAdvance}
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {/* Layout Switcher */}
          <button
            type="button"
            onClick={() =>
              setLayoutMode((m) => (m === 'horizontal' ? 'vertical' : 'horizontal'))
            }
            className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-2.5 py-1.5 text-xs hover:border-emerald-500 cursor-pointer"
            title={layoutMode === 'horizontal' ? t.wbSplitV : t.wbSplitH}
          >
            {layoutMode === 'horizontal' ? (
              <Columns3 className="w-3.5 h-3.5 text-emerald-500" />
            ) : (
              <Rows2 className="w-3.5 h-3.5 text-emerald-500" />
            )}
            <span className="hidden md:inline">
              {layoutMode === 'horizontal' ? t.wbSplitH : t.wbSplitV}
            </span>
          </button>

          {/* Highlights ON/OFF */}
          <button
            type="button"
            onClick={() => setHighlightsOn((v) => !v)}
            className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-medium cursor-pointer ${
              highlightsOn
                ? 'border-emerald-500/50 bg-emerald-500/15 text-emerald-500'
                : 'border-[var(--crivo-border)] text-[var(--crivo-text-secondary)]'
            }`}
          >
            <Highlighter className="w-3.5 h-3.5" />
            {highlightsOn ? t.wbHighlightsOn : t.wbHighlightsOff}
          </button>

          {/* Compute Ratings */}
          {canVote && (
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleComputeRatings()}
              className="inline-flex items-center gap-1 rounded-lg border border-amber-500/40 bg-amber-500/10 text-amber-500 px-2.5 py-1.5 text-xs font-semibold hover:bg-amber-500/20 cursor-pointer"
            >
              <Sparkles className="w-3.5 h-3.5" />
              {t.wbComputeRatings}
            </button>
          )}

          {/* OA PDFs & Bulk Upload */}
          {canCurate && (
            <>
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleFetchOaPdfs()}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-2.5 py-1.5 text-xs hover:border-emerald-500 cursor-pointer"
              >
                <FileText className="w-3.5 h-3.5 text-emerald-500" />
                <span className="hidden xl:inline">{t.wbFetchOaPdfs}</span>
              </button>
              {surfaceMode === 'web' && (
                <>
                  <input
                    ref={bulkPdfInputRef}
                    type="file"
                    multiple
                    accept=".pdf"
                    onChange={handleBulkPdfFiles}
                    className="hidden"
                  />
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => bulkPdfInputRef.current?.click()}
                    className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-2.5 py-1.5 text-xs hover:border-emerald-500 cursor-pointer"
                  >
                    <FileUp className="w-3.5 h-3.5 text-emerald-500" />
                    <span className="hidden xl:inline">{t.wbBulkPdfUpload}</span>
                  </button>
                </>
              )}
            </>
          )}

          {/* Antigravity 1-click Trigger */}
          {surfaceMode === 'mcp' && hostCaps.message && (
            <button
              type="button"
              onClick={() =>
                void transport.sendAgentMessage(
                  `Please run blind ${screeningStage} screening on the undecided queue of review ${review.id} (${review.title}) using the crivo-reviewer skill.`
                )
              }
              className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-2.5 py-1.5 text-xs font-semibold cursor-pointer"
            >
              <Bot className="w-3.5 h-3.5" />
              {t.wbAskAgentScreen}
            </button>
          )}

          {/* Keyboard Shortcuts Modal Trigger */}
          <button
            type="button"
            onClick={() => {
              setDraftShortcuts(shortcutPrefs);
              setShortcutErrors([]);
              setShortcutSavedMsg(null);
              setShowShortcutsModal(true);
            }}
            className="p-2 rounded-lg border border-[var(--crivo-border)] hover:border-emerald-500 cursor-pointer"
            title={t.wbShortcutsTitle}
            aria-label={t.wbShortcutsTitle}
          >
            <HelpCircle className="w-4 h-4" />
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-xs text-rose-500">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-4 py-2 text-xs text-emerald-500">
          {notice}
        </div>
      )}

      {/* Bulk Action Bar */}
      {bulkIds.size > 0 && (canVote || canCurate) && (
        <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-4 py-2 flex flex-wrap items-center justify-between gap-2 text-xs">
          <span className="font-semibold text-emerald-500 tabular-nums">
            {bulkIds.size} {t.wbBulkSelected}
          </span>
          <div className="flex flex-wrap items-center gap-2">
            {filters.record_status === 'deleted' ? (
              <>
                {canCurate && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleRestoreArticles(Array.from(bulkIds))}
                    className="inline-flex items-center gap-1 rounded bg-emerald-600 hover:bg-emerald-500 text-white px-2.5 py-1 font-semibold cursor-pointer"
                  >
                    <RotateCcw className="w-3.5 h-3.5" />
                    {t.wbRestoreArticles}
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => void handleExportTrashCsv()}
                  className="inline-flex items-center gap-1 rounded border border-[var(--crivo-border)] px-2.5 py-1 cursor-pointer"
                >
                  <Download className="w-3.5 h-3.5" />
                  {t.wbExportTrashCsv}
                </button>
                {review.my_role === 'owner' && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handlePurgeArticles(Array.from(bulkIds))}
                    className="inline-flex items-center gap-1 rounded bg-rose-600 hover:bg-rose-500 text-white px-2.5 py-1 font-semibold cursor-pointer"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    {t.wbPurgeArticles}
                  </button>
                )}
              </>
            ) : (
              <>
                {canVote && (
                  <>
                    <select
                      value={bulkReason}
                      onChange={(e) => setBulkReason(e.target.value)}
                      aria-label={t.wbReasonPlaceholder}
                      className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1 text-xs min-w-[200px]"
                    >
                      <option value="">{t.wbReasonPlaceholder}</option>
                      {review.protocol.exclusion_reasons.map((r, i) => (
                        <option key={r} value={r}>
                          [{i + 1}] {r}
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      onClick={() => void handleBulkVote('include')}
                      className="rounded bg-emerald-600 hover:bg-emerald-500 text-white px-2.5 py-1 font-semibold cursor-pointer"
                    >
                      {t.wbInclude}
                    </button>
                    {screeningStage === 'tiab' && (
                      <button
                        type="button"
                        onClick={() => void handleBulkVote('maybe')}
                        className="rounded bg-amber-600 hover:bg-amber-500 text-white px-2.5 py-1 font-semibold cursor-pointer"
                      >
                        {t.wbMaybe}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => void handleBulkVote('exclude')}
                      className="rounded bg-rose-600 hover:bg-rose-500 text-white px-2.5 py-1 font-semibold cursor-pointer"
                    >
                      {t.wbExclude}
                    </button>
                  </>
                )}
                {canCurate && (
                  <>
                    {screeningStage === 'tiab' && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleEnrollFulltext(Array.from(bulkIds))}
                        className="inline-flex items-center gap-1 rounded border border-emerald-500/50 text-emerald-500 px-2.5 py-1 font-medium cursor-pointer"
                      >
                        <FileText className="w-3.5 h-3.5" />
                        {t.wbEnrollFulltext}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => void openCopyModal(Array.from(bulkIds))}
                      className="inline-flex items-center gap-1 rounded border border-teal-500/50 text-teal-600 dark:text-teal-400 px-2.5 py-1 font-medium cursor-pointer"
                    >
                      <Copy className="w-3.5 h-3.5" />
                      {t.wbCopyToReview}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleSoftDeleteArticles(Array.from(bulkIds))}
                      className="inline-flex items-center gap-1 rounded border border-rose-500/40 text-rose-500 px-2.5 py-1 font-medium cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                      {t.wbMoveToTrash}
                    </button>
                  </>
                )}
              </>
            )}
            <button
              type="button"
              onClick={() => {
                setBulkIds(new Set());
                setBulkReason('');
              }}
              className="rounded border border-[var(--crivo-border)] px-2.5 py-1 cursor-pointer"
            >
              {t.wbBulkClear}
            </button>
          </div>
        </div>
      )}

      {/* Main Rayyan Body: Left Facets + List/Reader */}
      <div className={`flex flex-col md:flex-row gap-1.5 items-stretch ${activeDrag ? 'select-none' : ''}`}>
        {/* 15+ Facets Left Sidebar */}
        {sidebarOpen && facets && (
          <>
            <aside
              style={{ width: `${sidebarWidth}px` }}
              className="w-full md:w-auto shrink-0 rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-3 space-y-4 max-h-[80vh] overflow-y-auto text-xs"
            >
            <div className="flex items-center justify-between">
              <span className="font-bold text-xs uppercase tracking-wider text-[var(--crivo-text-tertiary)]">
                {t.wbFacetsTitle} ({facets.total_active_articles})
              </span>
              <button
                type="button"
                onClick={clearAllFilters}
                className="text-[11px] text-emerald-500 hover:underline cursor-pointer"
              >
                {t.wbClearFilters}
              </button>
            </div>

            {/* Corpus / Trash Switcher */}
            <div className="grid grid-cols-2 gap-1 rounded-lg border border-[var(--crivo-border)] p-0.5 bg-[var(--crivo-bg-primary)] text-[11px]">
              <button
                type="button"
                onClick={() => toggleFacet({ record_status: 'active' })}
                className={`rounded px-2 py-1 font-medium cursor-pointer ${
                  filters.record_status !== 'deleted'
                    ? 'bg-emerald-600 text-white'
                    : 'text-[var(--crivo-text-secondary)]'
                }`}
              >
                {t.wbActiveView} ({facets.total_active_articles})
              </button>
              <button
                type="button"
                onClick={() => toggleFacet({ record_status: 'deleted' })}
                className={`rounded px-2 py-1 font-medium cursor-pointer ${
                  filters.record_status === 'deleted'
                    ? 'bg-rose-600 text-white'
                    : 'text-[var(--crivo-text-secondary)]'
                }`}
              >
                {t.wbTrashView} ({facets.deleted_articles_count ?? 0})
              </button>
            </div>
            {filters.record_status === 'deleted' && (
              <button
                type="button"
                onClick={() => void handleExportTrashCsv()}
                className="w-full inline-flex items-center justify-center gap-1 rounded-lg border border-[var(--crivo-border)] px-2.5 py-1.5 text-[11px] hover:border-emerald-500 cursor-pointer"
              >
                <Download className="w-3 h-3" />
                {t.wbExportTrashCsv}
              </button>
            )}

            {/* 1. My Decisions */}
            <FacetGroup title={t.facetMyDecisions}>
              {Object.entries(facets.my_decisions).map(([k, count]) => (
                <FacetChip
                  key={k}
                  label={k}
                  count={count}
                  active={filters.my_decision === k}
                  onClick={() =>
                    toggleFacet({
                      my_decision:
                        filters.my_decision === k
                          ? null
                          : (k as WorkbenchFilterParams['my_decision']),
                    })
                  }
                />
              ))}
            </FacetGroup>

            {/* 2. Team Consensus / Conflicts (only Blind OFF) */}
            {!facets.blind_mode && (
              <FacetGroup title={t.facetConsensus}>
                {Object.entries(facets.decisions).map(([k, count]) =>
                  count === null ? null : (
                    <FacetChip
                      key={k}
                      label={k}
                      count={count}
                      active={filters.consensus_filter === k}
                      onClick={() =>
                        toggleFacet({
                          consensus_filter:
                            filters.consensus_filter === k
                              ? null
                              : (k as WorkbenchFilterParams['consensus_filter']),
                        })
                      }
                    />
                  )
                )}
              </FacetGroup>
            )}

            {/* 3. Pilot Sample */}
            <FacetGroup title={t.facetPilot}>
              <FacetChip
                label={t.facetPilotOnly}
                count={facets.pilot?.pilot ?? 0}
                active={filters.pilot_only === true}
                onClick={() =>
                  toggleFacet({
                    pilot_only: filters.pilot_only === true ? null : true,
                  })
                }
              />
            </FacetGroup>

            {/* 4. Minimum AI Rating */}
            <FacetGroup title={t.facetMinRating}>
              {(['5', '4', '3', '2', '1'] as const).map((star) => (
                <FacetChip
                  key={star}
                  label={`${star}★+`}
                  count={facets.minimum_rating[star] ?? 0}
                  active={filters.min_rating === Number(star)}
                  onClick={() =>
                    toggleFacet({
                      min_rating:
                        filters.min_rating === Number(star) ? null : Number(star),
                      unrated_only: false,
                    })
                  }
                />
              ))}
            </FacetGroup>

            {/* 5. Highlights (Include / Exclude / PICO) */}
            {(Object.keys(facets.highlights.include).length > 0 ||
              Object.keys(facets.highlights.exclude).length > 0) && (
              <FacetGroup title={t.facetHighlights}>
                {Object.entries(facets.highlights.include).map(([term, count]) => (
                  <FacetChip
                    key={`inc-${term}`}
                    label={`+ ${term}`}
                    count={count}
                    active={filters.highlight_term === term}
                    onClick={() =>
                      toggleFacet({
                        highlight_term: filters.highlight_term === term ? null : term,
                      })
                    }
                  />
                ))}
                {Object.entries(facets.highlights.exclude).map(([term, count]) => (
                  <FacetChip
                    key={`exc-${term}`}
                    label={`- ${term}`}
                    count={count}
                    active={filters.highlight_term === term}
                    onClick={() =>
                      toggleFacet({
                        highlight_term: filters.highlight_term === term ? null : term,
                      })
                    }
                  />
                ))}
              </FacetGroup>
            )}

            {/* 6. PDF Status */}
            <FacetGroup title={t.facetPdf}>
              {Object.entries(facets.pdf_status).map(([k, count]) => (
                <FacetChip
                  key={k}
                  label={k}
                  count={count}
                  active={filters.pdf_status === k}
                  onClick={() =>
                    toggleFacet({
                      pdf_status:
                        filters.pdf_status === k
                          ? null
                          : (k as WorkbenchFilterParams['pdf_status']),
                    })
                  }
                />
              ))}
            </FacetGroup>

            {/* 7. Search Batches */}
            {facets.batches.length > 0 && (
              <FacetGroup title={t.facetBatches}>
                {facets.batches.map((b) => (
                  <FacetChip
                    key={b.batch_id}
                    label={b.source_name}
                    count={b.count}
                    active={filters.batch_id === b.batch_id}
                    onClick={() =>
                      toggleFacet({
                        batch_id: filters.batch_id === b.batch_id ? null : b.batch_id,
                      })
                    }
                  />
                ))}
              </FacetGroup>
            )}

            {/* 8. Exclusion Reasons */}
            {Object.keys(facets.exclusion_reasons).length > 0 && (
              <FacetGroup title={t.facetExclusionReasons}>
                {Object.entries(facets.exclusion_reasons).map(([r, count]) => (
                  <FacetChip
                    key={r}
                    label={r}
                    count={count}
                    active={filters.exclusion_reason === r}
                    onClick={() =>
                      toggleFacet({
                        exclusion_reason: filters.exclusion_reason === r ? null : r,
                      })
                    }
                  />
                ))}
              </FacetGroup>
            )}

            {/* 9. Labels */}
            {Object.keys(facets.labels).length > 0 && (
              <FacetGroup title={t.facetLabels}>
                {Object.entries(facets.labels).map(([lb, count]) => (
                  <FacetChip
                    key={lb}
                    label={lb}
                    count={count}
                    active={filters.label === lb}
                    onClick={() =>
                      toggleFacet({ label: filters.label === lb ? null : lb })
                    }
                  />
                ))}
              </FacetGroup>
            )}

            {/* 10. Years */}
            {Object.keys(facets.years).length > 0 && (
              <FacetGroup title={t.facetYears}>
                {Object.entries(facets.years)
                  .slice(0, 10)
                  .map(([yr, count]) => (
                    <FacetChip
                      key={yr}
                      label={yr}
                      count={count}
                      active={filters.year === Number(yr)}
                      onClick={() =>
                        toggleFacet({
                          year: filters.year === Number(yr) ? null : Number(yr),
                        })
                      }
                    />
                  ))}
              </FacetGroup>
            )}

            {/* 11. Journals */}
            {Object.keys(facets.journals).length > 0 && (
              <FacetGroup title={t.facetJournals}>
                {Object.entries(facets.journals)
                  .slice(0, 8)
                  .map(([j, count]) => (
                    <FacetChip
                      key={j}
                      label={j}
                      count={count}
                      active={filters.journal === j}
                      onClick={() =>
                        toggleFacet({ journal: filters.journal === j ? null : j })
                      }
                    />
                  ))}
              </FacetGroup>
            )}

            {/* 12. Authors, Languages & Types */}
            {Object.keys(facets.languages).length > 0 && (
              <FacetGroup title={t.facetLanguages}>
                {Object.entries(facets.languages).map(([lang, count]) => (
                  <FacetChip
                    key={lang}
                    label={lang}
                    count={count}
                    active={filters.language === lang}
                    onClick={() =>
                      toggleFacet({
                        language: filters.language === lang ? null : lang,
                      })
                    }
                  />
                ))}
              </FacetGroup>
            )}
            </aside>
            <div
              role="separator"
              aria-orientation="vertical"
              aria-label="Resize facets sidebar"
              tabIndex={0}
              onPointerDown={(e) => {
                e.preventDefault();
                setActiveDrag('sidebar');
              }}
              onKeyDown={(e) => {
                if (e.key === 'ArrowLeft') setSidebarWidth((w) => Math.max(190, w - 16));
                if (e.key === 'ArrowRight') setSidebarWidth((w) => Math.min(420, w + 16));
              }}
              className="hidden md:flex w-2 cursor-col-resize touch-none items-center justify-center group shrink-0"
            >
              <div className="h-12 w-1 rounded-full bg-[var(--crivo-border)] group-hover:bg-teal-700 dark:group-hover:bg-teal-400 transition-colors" />
            </div>
          </>
        )}

        {/* List + Reader Container (Horizontal Split vs Vertical 3-Column Split) */}
        <div
          ref={splitContainerRef}
          className={`flex-1 min-w-0 flex ${
            layoutMode === 'horizontal'
              ? 'flex-col'
              : 'flex-col lg:flex-row'
          }`}
        >
          {/* Article Table / Cards */}
          <div
            style={
              layoutMode === 'horizontal'
                ? { height: `${tableHeight}px` }
                : { flexBasis: `${verticalSplitPct}%` }
            }
            className={`rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] overflow-hidden ${
              layoutMode === 'horizontal'
                ? 'w-full shrink-0 overflow-y-auto'
                : 'w-full lg:w-auto lg:shrink-0 max-h-[80vh] overflow-y-auto'
            }`}
          >
            {loading ? (
              <div className="p-8 text-center text-xs text-[var(--crivo-text-secondary)]">
                {t.loading}
              </div>
            ) : articles.length === 0 ? (
              <div className="p-8 text-center text-xs text-[var(--crivo-text-secondary)]">
                {t.wbNoArticles}
              </div>
            ) : (
              <table className="w-full table-fixed text-left text-xs">
                <thead className="sticky top-0 bg-[var(--crivo-bg-tertiary)] border-b border-[var(--crivo-border)] text-[var(--crivo-text-secondary)]">
                  <tr>
                    <th className="p-2 w-8">
                      <input
                        type="checkbox"
                        checked={bulkIds.size === articles.length && articles.length > 0}
                        onChange={(e) => {
                          if (e.target.checked) {
                            setBulkIds(new Set(articles.map((a) => a.article.id)));
                          } else {
                            setBulkIds(new Set());
                          }
                        }}
                      />
                    </th>
                    <th className="p-2">{t.wbColTitle}</th>
                    <th className="p-2 w-14">{t.wbColYear}</th>
                    <th className="p-2 w-16">★</th>
                    <th className="p-2 w-24">{t.wbColMyVote}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--crivo-border)]">
                  {articles.map((view, idx) => {
                    const dec =
                      screeningStage === 'tiab'
                        ? view.my_tiab_decision
                        : view.my_fulltext_decision;
                    const isSelected = idx === selectedIndex;
                    return (
                      <tr
                        key={view.article.id}
                        onClick={() => setSelectedIndex(idx)}
                        className={`cursor-pointer transition-colors ${
                          isSelected
                            ? 'bg-emerald-500/15'
                            : 'hover:bg-[var(--crivo-bg-tertiary)]/50'
                        }`}
                      >
                        <td
                          className="p-2"
                          onClick={(e) => e.stopPropagation()}
                        >
                          <input
                            type="checkbox"
                            checked={bulkIds.has(view.article.id)}
                            onChange={(e) => {
                              const next = new Set(bulkIds);
                              if (e.target.checked) next.add(view.article.id);
                              else next.delete(view.article.id);
                              setBulkIds(next);
                            }}
                          />
                        </td>
                        <td className="p-2 font-medium">
                          <div className="truncate" title={view.article.title}>
                            {view.article.title}
                          </div>
                        </td>
                        <td className="p-2 text-[var(--crivo-text-tertiary)]">
                          {view.article.year ?? '-'}
                        </td>
                        <td className="p-2">
                          <StarRatingDisplay rating={view.article.ai_rating} />
                        </td>
                        <td className="p-2">
                          {dec ? (
                            <span
                              className={`inline-block rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                                dec.decision === 'include'
                                  ? 'bg-emerald-500/20 text-emerald-500'
                                  : dec.decision === 'exclude'
                                    ? 'bg-rose-500/20 text-rose-500'
                                    : 'bg-amber-500/20 text-amber-500'
                              }`}
                            >
                              {dec.decision}
                            </span>
                          ) : (
                            <span className="text-[10px] text-[var(--crivo-text-tertiary)]">
                              {t.wbUndecided}
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
            {totalArticlesCount > pageSize && (
              <div className="flex items-center justify-between border-t border-[var(--crivo-border)] bg-[var(--crivo-bg-tertiary)] px-3 py-1.5 text-[11px]">
                <span className="text-[var(--crivo-text-secondary)] tabular-nums">
                  {t.wbShowingRange} {pageIndex * pageSize + 1}–
                  {Math.min((pageIndex + 1) * pageSize, totalArticlesCount)} / {totalArticlesCount}
                </span>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={pageIndex === 0}
                    onClick={() => setPageIndex((p) => Math.max(0, p - 1))}
                    className="rounded border border-[var(--crivo-border)] px-2 py-0.5 disabled:opacity-40 cursor-pointer"
                  >
                    {t.wbPrevPage}
                  </button>
                  <button
                    type="button"
                    disabled={(pageIndex + 1) * pageSize >= totalArticlesCount}
                    onClick={() => setPageIndex((p) => p + 1)}
                    className="rounded border border-[var(--crivo-border)] px-2 py-0.5 disabled:opacity-40 cursor-pointer"
                  >
                    {t.wbNextPage}
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* Draggable Splitter between Table and Reader */}
          {activeView && (
            <div
              role="separator"
              aria-orientation={layoutMode === 'horizontal' ? 'horizontal' : 'vertical'}
              aria-label="Resize article list and reader"
              tabIndex={0}
              onPointerDown={(e) => {
                e.preventDefault();
                setActiveDrag(layoutMode === 'horizontal' ? 'horizontal' : 'vertical');
              }}
              onKeyDown={(e) => {
                if (layoutMode === 'horizontal') {
                  if (e.key === 'ArrowUp') setTableHeight((h) => Math.max(140, h - 20));
                  if (e.key === 'ArrowDown') setTableHeight((h) => Math.min(560, h + 20));
                } else {
                  if (e.key === 'ArrowLeft') setVerticalSplitPct((p) => Math.max(26, p - 4));
                  if (e.key === 'ArrowRight') setVerticalSplitPct((p) => Math.min(68, p + 4));
                }
              }}
              className={
                layoutMode === 'horizontal'
                  ? 'h-3 w-full cursor-row-resize touch-none flex items-center justify-center group shrink-0'
                  : 'hidden lg:flex w-3 cursor-col-resize touch-none items-center justify-center group shrink-0'
              }
            >
              <div
                className={
                  layoutMode === 'horizontal'
                    ? 'w-16 h-1 rounded-full bg-[var(--crivo-border)] group-hover:bg-teal-700 dark:group-hover:bg-teal-400 transition-colors'
                    : 'h-16 w-1 rounded-full bg-[var(--crivo-border)] group-hover:bg-teal-700 dark:group-hover:bg-teal-400 transition-colors'
                }
              />
            </div>
          )}

          {/* Detail & Side-by-Side PDF Reader */}
          {activeView && (
            <div
              className={`rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-4 space-y-4 ${
                layoutMode === 'horizontal'
                  ? 'flex-1 min-h-[260px] overflow-y-auto'
                  : 'flex-1 min-w-0 max-h-[80vh] overflow-y-auto'
              }`}
            >
              <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
                {/* Article Content & Decision Controls */}
                <div
                  className={
                    pdfOpen ? 'xl:col-span-6 space-y-3' : 'xl:col-span-12 space-y-3'
                  }
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <h3 className="text-base font-bold leading-snug">
                      {renderHighlightedText(
                        activeView.article.title,
                        highlightRules,
                        highlightsOn
                      )}
                    </h3>
                    <div className="flex items-center gap-2 shrink-0">
                      <StarRatingDisplay rating={activeView.article.ai_rating} />
                      {activeView.article.pdf_status === 'uploaded' ? (
                        <div className="flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => setPdfOpen((v) => !v)}
                            className="inline-flex items-center gap-1 rounded-md bg-emerald-500/15 text-emerald-500 px-2 py-1 text-[11px] font-semibold cursor-pointer"
                          >
                            <FileText className="w-3.5 h-3.5" />
                            {pdfOpen ? t.close : t.wbPdfViewerTitle}
                          </button>
                          {canVote && (
                            <button
                              type="button"
                              onClick={() => void handleDetachPdf(activeView.article.id)}
                              title={t.libDetachPdfBtn}
                              className="inline-flex items-center gap-1 rounded-md border border-[var(--crivo-border)] px-2 py-1 text-[11px] text-[var(--crivo-text-secondary)] hover:text-rose-500 cursor-pointer"
                            >
                              {t.libDetachPdfBtn}
                            </button>
                          )}
                        </div>
                      ) : (
                        <div className="flex items-center gap-1">
                          {canVote && (
                            <button
                              type="button"
                              onClick={() => setLibraryAttachArticleId(activeView.article.id)}
                              className="inline-flex items-center gap-1 rounded-md border border-teal-500/50 text-teal-600 dark:text-teal-400 px-2 py-1 text-[11px] hover:bg-teal-500/10 cursor-pointer"
                            >
                              <BookOpen className="w-3 h-3" />
                              {t.libAttachBtn}
                            </button>
                          )}
                          {canCurate && (
                            <>
                              <input
                                ref={singlePdfInputRef}
                                type="file"
                                accept=".pdf"
                                onChange={handleSinglePdfFile}
                                className="hidden"
                              />
                              <button
                                type="button"
                                onClick={() => singlePdfInputRef.current?.click()}
                                className="inline-flex items-center gap-1 rounded-md border border-[var(--crivo-border)] px-2 py-1 text-[11px] hover:border-emerald-500 cursor-pointer"
                              >
                                <Upload className="w-3 h-3" />
                                {t.wbUploadSinglePdf}
                              </button>
                            </>
                          )}
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="text-xs text-[var(--crivo-text-secondary)]">
                    {activeView.article.authors.join('; ') || 'Unknown authors'} •{' '}
                    <span className="font-medium">
                      {activeView.article.journal || '-'}
                    </span>{' '}
                    ({activeView.article.year ?? '-'})
                    {activeView.article.doi && (
                      <span className="ml-2 font-mono text-[11px] text-emerald-500">
                        DOI: {activeView.article.doi}
                      </span>
                    )}
                  </div>

                  {/* Abstract with Highlights */}
                  <div className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-3 text-xs leading-relaxed whitespace-pre-wrap max-h-56 overflow-y-auto">
                    {activeView.article.abstract
                      ? renderHighlightedText(
                          activeView.article.abstract,
                          highlightRules,
                          highlightsOn
                        )
                      : 'No abstract available.'}
                  </div>

                  {/* Rayyan Decision Buttons */}
                  {canVote && (
                    <div className="space-y-2.5 pt-1">
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          onClick={() => void castVote('include', undefined, autoAdvance)}
                          className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-xs font-bold cursor-pointer ${
                            myActiveDecision?.decision === 'include'
                              ? 'bg-emerald-600 text-white ring-2 ring-emerald-400'
                              : 'bg-emerald-500/15 text-emerald-500 hover:bg-emerald-500/25'
                          }`}
                        >
                          <Check className="w-4 h-4" />
                          {t.wbInclude}
                        </button>
                        {screeningStage === 'tiab' && (
                          <button
                            type="button"
                            onClick={() => void castVote('maybe', undefined, autoAdvance)}
                            className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-xs font-bold cursor-pointer ${
                              myActiveDecision?.decision === 'maybe'
                                ? 'bg-amber-600 text-white ring-2 ring-amber-400'
                                : 'bg-amber-500/15 text-amber-500 hover:bg-amber-500/25'
                            }`}
                          >
                            {t.wbMaybe}
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => void castVote('exclude', undefined, autoAdvance)}
                          className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-xs font-bold cursor-pointer ${
                            myActiveDecision?.decision === 'exclude'
                              ? 'bg-rose-600 text-white ring-2 ring-rose-400'
                              : 'bg-rose-500/15 text-rose-500 hover:bg-rose-500/25'
                          }`}
                        >
                          <X className="w-4 h-4" />
                          {t.wbExclude}
                        </button>

                        <select
                          value={reasonInput}
                          onChange={(e) => setReasonInput(e.target.value)}
                          className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5 text-xs flex-1 min-w-[180px]"
                        >
                          <option value="">{t.wbReasonPlaceholder}</option>
                          {review.protocol.exclusion_reasons.map((r, i) => (
                            <option key={r} value={r}>
                              [{i + 1}] {r}
                            </option>
                          ))}
                        </select>

                        <button
                          type="button"
                          onClick={() => void handleUndoLastAction()}
                          title={t.wbUndo}
                          className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-2.5 py-1.5 text-xs hover:border-teal-600 cursor-pointer"
                        >
                          <RotateCcw className="w-3.5 h-3.5" />
                          <span>{t.wbUndo}</span>
                        </button>
                        {canCurate && (
                          filters.record_status === 'deleted' ? (
                            <button
                              type="button"
                              onClick={() => void handleRestoreArticles([activeView.article.id])}
                              className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/50 text-emerald-500 px-2.5 py-1.5 text-xs font-medium cursor-pointer"
                            >
                              <RotateCcw className="w-3.5 h-3.5" />
                              {t.wbRestoreArticles}
                            </button>
                          ) : (
                            <>
                              <button
                                type="button"
                                onClick={() => void openCopyModal([activeView.article.id])}
                                title={t.wbCopyToReview}
                                className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-2.5 py-1.5 text-xs hover:border-teal-600 cursor-pointer"
                              >
                                <Copy className="w-3.5 h-3.5" />
                                <span>{t.wbCopyToReview}</span>
                              </button>
                              <button
                                type="button"
                                onClick={() => void handleSoftDeleteArticles([activeView.article.id])}
                                title={t.wbMoveToTrash}
                                className="inline-flex items-center gap-1 rounded-lg border border-rose-500/40 text-rose-500 px-2.5 py-1.5 text-xs hover:bg-rose-500/10 cursor-pointer"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </>
                          )
                        )}
                      </div>

                      <div className="flex items-center justify-between text-[11px]">
                        <div className="flex items-center gap-2">
                          {saveStatus === 'saving' && (
                            <span className="text-[var(--crivo-text-tertiary)]">{t.wbSaveSaving}</span>
                          )}
                          {saveStatus === 'saved' && (
                            <span className="text-emerald-600 dark:text-emerald-400 font-medium">{t.wbSaveSaved}</span>
                          )}
                          {saveStatus === 'error' && (
                            <button
                              type="button"
                              onClick={() =>
                                void persistAnnotation({
                                  notes: notesInput,
                                  evidence_quote: quoteInput,
                                  labels: pendingLabels,
                                })
                              }
                              className="text-rose-500 hover:underline font-medium cursor-pointer"
                            >
                              {t.wbSaveError} — {t.wbRetry}
                            </button>
                          )}
                        </div>
                        <button
                          type="button"
                          onClick={() => setHistoryOpen((v) => !v)}
                          className="inline-flex items-center gap-1 text-[var(--crivo-text-secondary)] hover:text-teal-700 dark:hover:text-teal-400 cursor-pointer"
                        >
                          <History className="w-3 h-3" />
                          {t.wbHistoryTitle}
                        </button>
                      </div>

                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                        <textarea
                          ref={notesInputRef}
                          rows={2}
                          value={notesInput}
                          onChange={(e) => {
                            const val = e.target.value;
                            setNotesInput(val);
                            scheduleAnnotationSave({ notes: val });
                          }}
                          onBlur={() => {
                            if (saveTimerRef.current) {
                              window.clearTimeout(saveTimerRef.current);
                              saveTimerRef.current = null;
                              void persistAnnotation({ notes: notesInput });
                            }
                          }}
                          placeholder={t.wbNotesPlaceholder}
                          className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5 text-xs"
                        />
                        <div className="space-y-1.5">
                          <input
                            type="text"
                            value={quoteInput}
                            onChange={(e) => {
                              const val = e.target.value;
                              setQuoteInput(val);
                              scheduleAnnotationSave({ evidence_quote: val });
                            }}
                            onBlur={() => {
                              if (saveTimerRef.current) {
                                window.clearTimeout(saveTimerRef.current);
                                saveTimerRef.current = null;
                                void persistAnnotation({ evidence_quote: quoteInput });
                              }
                            }}
                            placeholder={t.wbQuotePlaceholder}
                            className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5 text-xs"
                          />
                          <form onSubmit={handleAddLabel} className="flex gap-1.5">
                            <Tag className="w-3.5 h-3.5 text-[var(--crivo-text-tertiary)] mt-2" />
                            <input
                              ref={labelInputRef}
                              type="text"
                              list="crivo-labels-catalog"
                              value={labelInput}
                              onChange={(e) => setLabelInput(e.target.value)}
                              placeholder={t.wbLabelsPlaceholder}
                              className="flex-1 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1 text-xs"
                            />
                            <datalist id="crivo-labels-catalog">
                              {review.protocol.labels_catalog.map((lb) => (
                                <option key={lb} value={lb} />
                              ))}
                            </datalist>
                          </form>
                        </div>
                      </div>

                      {review.protocol.labels_catalog.length > 0 && (
                        <div className="flex flex-wrap gap-1 pt-0.5">
                          {review.protocol.labels_catalog.map((lb) => {
                            const activeLabels =
                              activeView.my_annotation?.labels ??
                              myActiveDecision?.labels ??
                              pendingLabels;
                            const isSelected = activeLabels.includes(lb);
                            return (
                              <button
                                key={lb}
                                type="button"
                                onClick={() => void toggleLabel(lb)}
                                className={`rounded-full px-2 py-0.5 text-[11px] border transition-colors cursor-pointer ${
                                  isSelected
                                    ? 'border-teal-600 bg-teal-700/15 text-teal-700 dark:text-teal-300 font-semibold'
                                    : 'border-[var(--crivo-border)] text-[var(--crivo-text-secondary)] hover:border-teal-500'
                                }`}
                              >
                                {isSelected ? '✓ ' : '+ '}#{lb}
                              </button>
                            );
                          })}
                        </div>
                      )}

                      {(
                        activeView.my_annotation?.labels ??
                        myActiveDecision?.labels ??
                        pendingLabels
                      ).filter((lb) => !review.protocol.labels_catalog.includes(lb))
                        .length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {(
                            activeView.my_annotation?.labels ??
                            myActiveDecision?.labels ??
                            pendingLabels
                          )
                            .filter(
                              (lb) => !review.protocol.labels_catalog.includes(lb)
                            )
                            .map((lb) => (
                              <button
                                key={lb}
                                type="button"
                                onClick={() => void toggleLabel(lb)}
                                className="rounded-full bg-[var(--crivo-bg-tertiary)] px-2 py-0.5 text-[11px] hover:text-rose-500 cursor-pointer"
                              >
                                #{lb} ×
                              </button>
                            ))}
                        </div>
                      )}

                      {historyOpen && (
                        <div className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-2.5 space-y-1.5 text-[11px]">
                          <div className="font-semibold uppercase tracking-wider text-[var(--crivo-text-tertiary)]">
                            {t.wbHistoryTitle}
                          </div>
                          {historyLoading ? (
                            <div className="text-[var(--crivo-text-tertiary)]">{t.loading}</div>
                          ) : historyEntries.length === 0 ? (
                            <div className="text-[var(--crivo-text-tertiary)]">{t.wbHistoryEmpty}</div>
                          ) : (
                            <div className="space-y-1 max-h-36 overflow-y-auto">
                              {historyEntries.map((h) => (
                                <div
                                  key={h.id}
                                  className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--crivo-border)]/50 pb-1 last:border-0"
                                >
                                  <div className="flex items-center gap-1.5">
                                    <span className="font-mono uppercase text-[10px] px-1 rounded bg-[var(--crivo-bg-tertiary)]">
                                      {h.action_type}
                                    </span>
                                    <span className="font-medium">@{h.username}</span>
                                    <span>
                                      {h.prev_decision || '∅'} → {h.new_decision || '∅'}
                                    </span>
                                    {h.new_reason && (
                                      <span className="text-rose-400">({h.new_reason})</span>
                                    )}
                                  </div>
                                  <span className="font-mono text-[10px] text-[var(--crivo-text-tertiary)]">
                                    v{h.target_version} · {h.source} · {h.created_at.slice(11, 19)}
                                  </span>
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  )}

                  {/* Peer Decisions + Click-to-Evidence (only visible when Blind OFF) */}
                  {!activeView.blind_mode && activeView.peer_decisions.length > 0 && (
                    <div className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-3 space-y-2">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--crivo-text-tertiary)]">
                        {t.wbPeerVotesTitle}
                      </div>
                      {activeView.peer_decisions.map((pd) => (
                        <div
                          key={pd.id}
                          className="text-xs rounded-md border border-[var(--crivo-border)] p-2.5 space-y-1"
                        >
                          <div className="flex items-center gap-2">
                            <span className="font-semibold">
                              {pd.display_name} (@{pd.username})
                            </span>
                            <span className="uppercase font-bold text-[10px]">
                              {pd.decision}
                            </span>
                            {pd.exclusion_reason && (
                              <span className="text-rose-400">
                                — {pd.exclusion_reason}
                              </span>
                            )}
                          </div>
                          {pd.evidence_quote && (
                            <div className="flex flex-wrap items-center gap-2 text-[11px] italic text-[var(--crivo-text-secondary)]">
                              <span>"{pd.evidence_quote}"</span>
                              {activeView.article.pdf_status === 'uploaded' && (
                                <button
                                  type="button"
                                  onClick={() =>
                                    void handleJumpToEvidence(
                                      pd.evidence_quote,
                                      pd.evidence_page
                                    )
                                  }
                                  className="not-italic rounded bg-emerald-500/15 text-emerald-500 px-1.5 py-0.5 font-semibold hover:bg-emerald-500/25 cursor-pointer"
                                >
                                  {t.wbClickToEvidence}
                                  {pd.evidence_page ? ` (p.${pd.evidence_page})` : ''}
                                </button>
                              )}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* Integrated Side-by-Side PDF Reader */}
                {pdfOpen && (
                  <div className="xl:col-span-6 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-2 flex flex-col gap-2 min-h-[420px]">
                    <div className="flex items-center justify-between text-xs px-1">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold">
                          {t.wbPdfViewerTitle} (p.{pdfPage})
                        </span>
                        {pdfFulltext?.text_source === 'ocr' && (
                          <span className="rounded bg-sky-500/15 text-sky-500 px-1.5 py-0.5 text-[10px] font-semibold">
                            {t.pdfOcrLayerBadge}
                          </span>
                        )}
                      </div>
                      {pdfFulltext && (
                        <div className="flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => setPdfPage((p) => Math.max(1, p - 1))}
                            className="px-2 py-0.5 rounded border border-[var(--crivo-border)] cursor-pointer"
                          >
                            ‹
                          </button>
                          <span className="font-mono text-[11px]">
                            {pdfPage}/{pdfFulltext.page_count}
                          </span>
                          <button
                            type="button"
                            onClick={() =>
                              setPdfPage((p) =>
                                Math.min(pdfFulltext.page_count, p + 1)
                              )
                            }
                            className="px-2 py-0.5 rounded border border-[var(--crivo-border)] cursor-pointer"
                          >
                            ›
                          </button>
                        </div>
                      )}
                    </div>

                    <AttachmentsBar
                      t={t}
                      reviewId={review.id}
                      articleId={activeView.article.id}
                      canEdit={canVote}
                      selectedAttachmentId={selectedAttachmentId}
                      onSelectAttachment={(id) => {
                        setSelectedAttachmentId(id);
                        setPdfPage(1);
                      }}
                      onAttachmentsChanged={async () => {
                        await loadWorkbench();
                        setAttachmentRefreshNonce((n) => n + 1);
                      }}
                    />

                    {pdfBlobUrl ? (
                      <iframe
                        key={`${activeView.article.id}-${pdfPage}`}
                        src={`${pdfBlobUrl}#page=${pdfPage}`}
                        title={t.wbPdfViewerTitle}
                        className="w-full flex-1 min-h-[380px] rounded border border-[var(--crivo-border)] bg-white"
                      />
                    ) : pdfFulltext ? (
                      <div className="flex-1 p-3 text-xs leading-relaxed whitespace-pre-wrap overflow-y-auto max-h-[380px]">
                        {pdfFulltext.pages.find((p) => p.page === pdfPage)?.text ||
                          t.wbNoPdf}
                      </div>
                    ) : (
                      <div className="flex-1 flex items-center justify-center text-xs text-[var(--crivo-text-secondary)]">
                        {t.wbNoPdf}
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Keyboard Shortcuts Customizer Modal (?) */}
      {showShortcutsModal && (
        <div
          className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="shortcuts-modal-title"
        >
          <div className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Keyboard className="w-4 h-4 text-emerald-500" />
                <h4 id="shortcuts-modal-title" className="font-semibold text-sm">
                  {t.wbShortcutsTitle}
                </h4>
              </div>
              <button
                type="button"
                onClick={() => setShowShortcutsModal(false)}
                aria-label={t.close}
                className="text-xs text-[var(--crivo-text-tertiary)] hover:text-[var(--crivo-text-primary)] cursor-pointer"
              >
                {t.close}
              </button>
            </div>

            {shortcutErrors.length > 0 && (
              <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-2.5 text-xs text-rose-500 space-y-1">
                {shortcutErrors.map((err, i) => (
                  <div key={i}>{err}</div>
                ))}
              </div>
            )}
            {shortcutSavedMsg && (
              <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 p-2.5 text-xs text-emerald-500">
                {shortcutSavedMsg}
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
              {(
                [
                  ['include', 'Include'],
                  ['exclude', 'Exclude'],
                  ['maybe', 'Maybe'],
                  ['nextArticle', 'Next article (or ↓)'],
                  ['prevArticle', 'Previous article (or ↑)'],
                  ['focusLabels', 'Focus Label input'],
                  ['focusNotes', 'Focus Notes input'],
                  ['toggleHighlights', 'Toggle Highlights'],
                  ['openPdf', 'Toggle PDF Drawer'],
                  ['nextUndecided', 'Next Undecided'],
                  ['toggleHelp', 'Toggle Shortcuts Modal'],
                ] as Array<[ShortcutActionId, string]>
              ).map(([act, desc]) => (
                <label
                  key={act}
                  className="flex items-center justify-between gap-2 rounded border border-[var(--crivo-border)] px-2.5 py-1.5"
                >
                  <span className="text-[var(--crivo-text-secondary)]">{desc}</span>
                  <input
                    type="text"
                    aria-label={desc}
                    value={draftShortcuts.actions[act]}
                    onChange={(e) => {
                      const val = e.target.value;
                      setDraftShortcuts((prev) => ({
                        ...prev,
                        actions: { ...prev.actions, [act]: val },
                      }));
                    }}
                    className="w-24 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2 py-0.5 font-mono text-center text-emerald-500 font-bold"
                  />
                </label>
              ))}
            </div>

            <div className="space-y-2 border-t border-[var(--crivo-border)] pt-3 text-xs">
              <div className="font-semibold">{t.wbShortcutsLabelsTitle}</div>
              <div className="flex flex-wrap gap-2">
                <input
                  type="text"
                  placeholder="Key (e.g. q)"
                  value={newLabelHotkey.key}
                  onChange={(e) => setNewLabelHotkey((p) => ({ ...p, key: e.target.value }))}
                  className="w-28 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2 py-1 font-mono"
                />
                <input
                  type="text"
                  placeholder="Label name"
                  value={newLabelHotkey.label}
                  onChange={(e) => setNewLabelHotkey((p) => ({ ...p, label: e.target.value }))}
                  className="flex-1 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2 py-1"
                />
                <button
                  type="button"
                  onClick={() => {
                    const k = normalizeKeyCombo(newLabelHotkey.key);
                    const lbl = newLabelHotkey.label.trim();
                    if (!k || !lbl) return;
                    setDraftShortcuts((prev) => ({
                      ...prev,
                      labelHotkeys: { ...prev.labelHotkeys, [k]: lbl },
                    }));
                    setNewLabelHotkey({ key: '', label: '' });
                  }}
                  className="rounded border border-[var(--crivo-border)] px-2.5 py-1 font-semibold hover:border-emerald-500 cursor-pointer"
                >
                  +
                </button>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(draftShortcuts.labelHotkeys).map(([k, lbl]) => (
                  <span
                    key={k}
                    className="inline-flex items-center gap-1 rounded bg-[var(--crivo-bg-tertiary)] px-2 py-0.5 font-mono text-[11px]"
                  >
                    {k} → {lbl}
                    <button
                      type="button"
                      onClick={() =>
                        setDraftShortcuts((prev) => {
                          const next = { ...prev.labelHotkeys };
                          delete next[k];
                          return { ...prev, labelHotkeys: next };
                        })
                      }
                      className="text-rose-500 cursor-pointer"
                    >
                      ×
                    </button>
                  </span>
                ))}
              </div>
            </div>

            <div className="space-y-2 border-t border-[var(--crivo-border)] pt-3 text-xs">
              <div className="font-semibold">{t.wbShortcutsReasonsTitle}</div>
              <div className="flex flex-wrap gap-2">
                <input
                  type="text"
                  placeholder="Key (e.g. w)"
                  value={newReasonHotkey.key}
                  onChange={(e) => setNewReasonHotkey((p) => ({ ...p, key: e.target.value }))}
                  className="w-28 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2 py-1 font-mono"
                />
                <select
                  value={newReasonHotkey.reason}
                  onChange={(e) => setNewReasonHotkey((p) => ({ ...p, reason: e.target.value }))}
                  className="flex-1 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2 py-1"
                >
                  <option value="">—</option>
                  {review.protocol.exclusion_reasons.map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  onClick={() => {
                    const k = normalizeKeyCombo(newReasonHotkey.key);
                    const rsn = newReasonHotkey.reason.trim();
                    if (!k || !rsn) return;
                    setDraftShortcuts((prev) => ({
                      ...prev,
                      reasonHotkeys: { ...prev.reasonHotkeys, [k]: rsn },
                    }));
                    setNewReasonHotkey({ key: '', reason: '' });
                  }}
                  className="rounded border border-[var(--crivo-border)] px-2.5 py-1 font-semibold hover:border-emerald-500 cursor-pointer"
                >
                  +
                </button>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(draftShortcuts.reasonHotkeys).map(([k, rsn]) => (
                  <span
                    key={k}
                    className="inline-flex items-center gap-1 rounded bg-[var(--crivo-bg-tertiary)] px-2 py-0.5 font-mono text-[11px]"
                  >
                    {k} → {rsn}
                    <button
                      type="button"
                      onClick={() =>
                        setDraftShortcuts((prev) => {
                          const next = { ...prev.reasonHotkeys };
                          delete next[k];
                          return { ...prev, reasonHotkeys: next };
                        })
                      }
                      className="text-rose-500 cursor-pointer"
                    >
                      ×
                    </button>
                  </span>
                ))}
              </div>
            </div>

            <div className="flex flex-wrap justify-between gap-2 border-t border-[var(--crivo-border)] pt-3">
              <button
                type="button"
                onClick={() => {
                  const defaults = createDefaultShortcutPreferences();
                  setDraftShortcuts(defaults);
                  setShortcutPrefs(defaults);
                  setShortcutErrors([]);
                  saveLocalShortcutPreferences(defaults);
                  void transport.updateUserPreferences({ shortcuts: defaults }).catch(() => {});
                  setShortcutSavedMsg(t.wbShortcutsSaved);
                }}
                className="rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 text-xs font-semibold hover:border-emerald-500 cursor-pointer"
              >
                {t.wbShortcutsReset}
              </button>
              <button
                type="button"
                onClick={() => {
                  const res = validateShortcutConfig(draftShortcuts);
                  if (!res.valid) {
                    setShortcutErrors(res.errors);
                    setShortcutSavedMsg(null);
                    return;
                  }
                  setShortcutErrors([]);
                  setShortcutPrefs(draftShortcuts);
                  saveLocalShortcutPreferences(draftShortcuts);
                  void transport.updateUserPreferences({ shortcuts: draftShortcuts }).catch(() => {});
                  setShortcutSavedMsg(t.wbShortcutsSaved);
                }}
                className="rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-4 py-1.5 text-xs font-semibold cursor-pointer"
              >
                {t.wbShortcutsSave}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Copy References to Review Modal */}
      {copyModalIds && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
          <form
            onSubmit={handleSubmitCopy}
            className="w-full max-w-lg rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-4 shadow-xl text-xs"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold">
                {t.copyModalTitle} ({copyModalIds.length})
              </h3>
              <button
                type="button"
                onClick={() => setCopyModalIds(null)}
                className="text-xs text-[var(--crivo-text-tertiary)] hover:text-[var(--crivo-text-primary)] cursor-pointer"
              >
                {t.close}
              </button>
            </div>

            {copyTargets.length === 0 ? (
              <p className="text-amber-500">{t.copyNoOtherReview}</p>
            ) : (
              <>
                <div className="space-y-1">
                  <label className="block font-medium text-[var(--crivo-text-secondary)]">
                    {t.copyTargetReview}
                  </label>
                  <select
                    required
                    value={copyTargetId}
                    onChange={(e) => setCopyTargetId(e.target.value)}
                    className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs"
                  >
                    {copyTargets.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.title} ({r.framework})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="space-y-1.5">
                  <div className="font-medium text-[var(--crivo-text-secondary)]">
                    {t.copyFieldsLabel}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {[
                      'abstract',
                      'authors',
                      'year',
                      'journal',
                      'doi',
                      'pmid',
                      'arxiv_id',
                      'url',
                      'keywords',
                    ].map((field) => {
                      const checked = copyFields.includes(field);
                      return (
                        <label
                          key={field}
                          className="inline-flex items-center gap-1 rounded border border-[var(--crivo-border)] px-2 py-1 cursor-pointer"
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={(e) =>
                              setCopyFields((prev) =>
                                e.target.checked
                                  ? [...prev, field]
                                  : prev.filter((f) => f !== field)
                              )
                            }
                            className="accent-emerald-600"
                          />
                          <span>{field}</span>
                        </label>
                      );
                    })}
                  </div>
                </div>

                <div className="space-y-2 pt-1">
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={copyPdfs}
                      onChange={(e) => setCopyPdfs(e.target.checked)}
                      className="accent-emerald-600"
                    />
                    {t.copyPdfsOption}
                  </label>
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={copyLabels}
                      onChange={(e) => setCopyLabels(e.target.checked)}
                      className="accent-emerald-600"
                    />
                    {t.copyLabelsOption}
                  </label>
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={copySkipDup}
                      onChange={(e) => setCopySkipDup(e.target.checked)}
                      className="accent-emerald-600"
                    />
                    {t.copySkipDupOption}
                  </label>
                  <label className="flex items-start gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      disabled={review.blind_mode}
                      checked={!review.blind_mode && copyDecisions}
                      onChange={(e) => setCopyDecisions(e.target.checked)}
                      className="mt-0.5 accent-emerald-600"
                    />
                    <span className={review.blind_mode ? 'opacity-60' : ''}>
                      {t.copyDecisionsOption}
                      {review.blind_mode && (
                        <span className="block text-[11px] text-amber-500">
                          {t.copyDecisionsBlindNotice}
                        </span>
                      )}
                    </span>
                  </label>
                </div>
              </>
            )}

            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setCopyModalIds(null)}
                className="rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 cursor-pointer"
              >
                {t.cancel}
              </button>
              <button
                type="submit"
                disabled={busy || copyTargets.length === 0 || !copyTargetId}
                className="rounded-lg bg-teal-700 hover:bg-teal-600 disabled:opacity-40 text-white px-3 py-1.5 font-semibold cursor-pointer"
              >
                {t.copySubmitBtn}
              </button>
            </div>
          </form>
        </div>
      )}

      {libraryAttachArticleId && (
        <LibraryAttachModal
          t={t}
          reviewId={review.id}
          articleId={libraryAttachArticleId}
          onClose={() => setLibraryAttachArticleId(null)}
          onAttached={() => loadWorkbench()}
        />
      )}

      {/* Bulk PDF Auto-Match Preview Modal */}
      {bulkPreview && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-3xl max-h-[85vh] overflow-y-auto rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-4 shadow-xl text-xs">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-sm font-bold">{t.pdfBulkPreviewTitle}</h3>
                <p className="text-[11px] text-[var(--crivo-text-secondary)]">
                  {t.pdfBulkMatched}: {bulkPreview.matched_count} · {t.pdfBulkAmbiguous}:{' '}
                  {bulkPreview.ambiguous_count} · {t.pdfBulkUnmatched}:{' '}
                  {bulkPreview.unmatched_count} · {t.pdfBulkFailed}:{' '}
                  {bulkPreview.failed_count}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setBulkPreview(null)}
                className="text-xs text-[var(--crivo-text-tertiary)] hover:text-[var(--crivo-text-primary)] cursor-pointer"
              >
                {t.close}
              </button>
            </div>

            <div className="space-y-2">
              {bulkPreview.items.map((item, idx) => {
                const sid = item.staging_id;
                const val = sid ? bulkAssign[sid] : undefined;
                const badgeClass =
                  item.match_status === 'matched'
                    ? 'bg-emerald-500/15 text-emerald-500'
                    : item.match_status === 'ambiguous'
                    ? 'bg-amber-500/15 text-amber-500'
                    : item.match_status === 'failed'
                    ? 'bg-rose-500/15 text-rose-500'
                    : 'bg-slate-500/15 text-slate-400';
                return (
                  <div
                    key={`${item.filename}-${idx}`}
                    className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-3 space-y-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold">{item.filename}</span>
                        <span className="font-mono text-[10px] text-[var(--crivo-text-tertiary)]">
                          {item.page_count}p · {item.pipeline_status}
                        </span>
                      </div>
                      <span className={`rounded px-2 py-0.5 text-[10px] font-bold uppercase ${badgeClass}`}>
                        {item.match_status}
                        {item.confidence > 0 ? ` (${Math.round(item.confidence * 100)}%)` : ''}
                      </span>
                    </div>
                    {item.reason && (
                      <div className="text-[11px] text-[var(--crivo-text-secondary)]">
                        {item.reason}
                      </div>
                    )}
                    {sid && (
                      <div className="flex flex-wrap gap-2">
                        <select
                          value={val?.articleId ?? ''}
                          onChange={(e) =>
                            setBulkAssign((prev) => ({
                              ...prev,
                              [sid]: {
                                articleId: e.target.value,
                                attachmentType: val?.attachmentType ?? 'published',
                              },
                            }))
                          }
                          className="flex-1 min-w-[220px] rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2 py-1 text-xs"
                        >
                          <option value="">{t.pdfBulkSkipOption}</option>
                          {item.candidates.map((c) => (
                            <option key={`cand-${c.article_id}`} value={c.article_id}>
                              ★ {Math.round(c.confidence * 100)}% — {c.article_title}
                            </option>
                          ))}
                          {articles
                            .filter(
                              (a) =>
                                !item.candidates.some((c) => c.article_id === a.article.id)
                            )
                            .map((a) => (
                              <option key={a.article.id} value={a.article.id}>
                                {a.article.title} ({a.article.year ?? '-'})
                              </option>
                            ))}
                        </select>
                        <select
                          value={val?.attachmentType ?? 'published'}
                          onChange={(e) =>
                            setBulkAssign((prev) => ({
                              ...prev,
                              [sid]: {
                                articleId: val?.articleId ?? '',
                                attachmentType: e.target.value as AttachmentType,
                              },
                            }))
                          }
                          className="rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2 py-1 text-xs"
                        >
                          <option value="published">published</option>
                          <option value="preprint">preprint</option>
                          <option value="supplement">supplement</option>
                          <option value="correction">correction</option>
                          <option value="other">other</option>
                        </select>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>

            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setBulkPreview(null)}
                className="rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 cursor-pointer"
              >
                {t.cancel}
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleConfirmBulkPreview()}
                className="rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white px-3.5 py-1.5 font-semibold cursor-pointer"
              >
                {t.pdfBulkConfirmBtn}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

const FacetGroup: React.FC<{ title: string; children: React.ReactNode }> = ({
  title,
  children,
}) => (
  <div className="space-y-1">
    <div className="text-[10px] font-bold uppercase tracking-wider text-[var(--crivo-text-tertiary)]">
      {title}
    </div>
    <div className="space-y-0.5">{children}</div>
  </div>
);

const FacetChip: React.FC<{
  label: string;
  count: number;
  active: boolean;
  onClick: () => void;
}> = ({ label, count, active, onClick }) => (
  <button
    type="button"
    onClick={onClick}
    className={`w-full flex items-center justify-between gap-2 rounded px-2 py-1 text-left transition-colors cursor-pointer ${
      active
        ? 'bg-emerald-500/20 text-emerald-500 font-semibold'
        : 'hover:bg-[var(--crivo-bg-tertiary)] text-[var(--crivo-text-secondary)]'
    }`}
  >
    <span className="truncate">{label}</span>
    <span className="font-mono text-[10px] opacity-80">{count}</span>
  </button>
);
