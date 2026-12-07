export type ShortcutActionId =
  | 'include'
  | 'exclude'
  | 'maybe'
  | 'nextArticle'
  | 'prevArticle'
  | 'focusLabels'
  | 'focusNotes'
  | 'toggleHighlights'
  | 'openPdf'
  | 'nextUndecided'
  | 'toggleHelp';

export interface ShortcutPreferences {
  actions: Record<ShortcutActionId, string>;
  labelHotkeys: Record<string, string>;
  reasonHotkeys: Record<string, string>;
}

export const DEFAULT_SHORTCUT_ACTIONS: Record<ShortcutActionId, string> = {
  include: 'i',
  exclude: 'e',
  maybe: 'm',
  nextArticle: 'j',
  prevArticle: 'k',
  focusLabels: 'l',
  focusNotes: 'n',
  toggleHighlights: 'h',
  openPdf: 'p',
  nextUndecided: 'space',
  toggleHelp: '?',
};

export const RESERVED_BROWSER_KEYS: ReadonlySet<string> = new Set([
  'tab',
  'enter',
  'escape',
  'f1',
  'f5',
  'f11',
  'f12',
  'ctrl+w',
  'ctrl+t',
  'ctrl+r',
  'ctrl+n',
  'ctrl+q',
  'meta+w',
  'meta+t',
  'meta+r',
  'meta+q',
]);

export function createDefaultShortcutPreferences(): ShortcutPreferences {
  return {
    actions: { ...DEFAULT_SHORTCUT_ACTIONS },
    labelHotkeys: {},
    reasonHotkeys: {},
  };
}

export function normalizeKeyCombo(raw: string): string {
  if (raw === ' ') return 'space';
  const cleaned = raw.trim().toLowerCase();
  if (!cleaned) return '';
  if (cleaned === 'spacebar') return 'space';
  if (cleaned === 'shift+/' || cleaned === '?') return '?';
  return cleaned;
}

export function formatKeyboardEventCombo(e: {
  key: string;
  ctrlKey?: boolean;
  metaKey?: boolean;
  altKey?: boolean;
  shiftKey?: boolean;
}): string {
  const key = e.key;
  if (key === '?' || (e.shiftKey && key === '/')) return '?';
  if (key === ' ') return 'space';
  const parts: string[] = [];
  if (e.ctrlKey) parts.push('ctrl');
  if (e.metaKey) parts.push('meta');
  if (e.altKey) parts.push('alt');
  if (e.shiftKey && key.length > 1) parts.push('shift');
  parts.push(key.toLowerCase());
  return parts.join('+');
}

export function isEditableTarget(target: EventTarget | null): boolean {
  if (!target || typeof target !== 'object') return false;
  const el = target as {
    tagName?: string;
    isContentEditable?: boolean;
    getAttribute?: (name: string) => string | null;
  };
  const tag = (el.tagName || '').toUpperCase();
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return true;
  if (el.isContentEditable) return true;
  const role = el.getAttribute?.('role');
  return role === 'textbox' || role === 'combobox';
}

export interface ShortcutValidationResult {
  valid: boolean;
  errors: string[];
}

export function validateShortcutConfig(
  prefs: ShortcutPreferences
): ShortcutValidationResult {
  const errors: string[] = [];
  const seen = new Map<string, string>();

  const register = (rawKey: string, ownerLabel: string) => {
    const k = normalizeKeyCombo(rawKey);
    if (!k) {
      errors.push(`Empty shortcut for ${ownerLabel}.`);
      return;
    }
    if (RESERVED_BROWSER_KEYS.has(k)) {
      errors.push(`Key '${k}' is reserved by browser/system (${ownerLabel}).`);
      return;
    }
    const prev = seen.get(k);
    if (prev) {
      errors.push(`Conflict: '${k}' is assigned to both '${prev}' and '${ownerLabel}'.`);
    } else {
      seen.set(k, ownerLabel);
    }
  };

  (Object.keys(DEFAULT_SHORTCUT_ACTIONS) as ShortcutActionId[]).forEach((act) => {
    register(prefs.actions[act] ?? '', `action:${act}`);
  });
  Object.entries(prefs.labelHotkeys).forEach(([k, label]) => {
    if (label.trim()) register(k, `label:${label.trim()}`);
  });
  Object.entries(prefs.reasonHotkeys).forEach(([k, reason]) => {
    if (reason.trim()) register(k, `reason:${reason.trim()}`);
  });

  return { valid: errors.length === 0, errors };
}

const memoryFallbackStore = new Map<string, ShortcutPreferences>();

export function loadLocalShortcutPreferences(
  storageKey = 'crivo_workbench_shortcuts_v1'
): ShortcutPreferences {
  try {
    if (typeof window !== 'undefined' && window.localStorage) {
      const raw = window.localStorage.getItem(storageKey);
      if (raw) {
        const parsed = JSON.parse(raw) as Partial<ShortcutPreferences>;
        return {
          actions: { ...DEFAULT_SHORTCUT_ACTIONS, ...(parsed.actions || {}) },
          labelHotkeys: parsed.labelHotkeys || {},
          reasonHotkeys: parsed.reasonHotkeys || {},
        };
      }
    }
  } catch {
    // Isolated MCP iframe fallback
  }
  return memoryFallbackStore.get(storageKey) || createDefaultShortcutPreferences();
}

export function saveLocalShortcutPreferences(
  prefs: ShortcutPreferences,
  storageKey = 'crivo_workbench_shortcuts_v1'
): void {
  memoryFallbackStore.set(storageKey, prefs);
  try {
    if (typeof window !== 'undefined' && window.localStorage) {
      window.localStorage.setItem(storageKey, JSON.stringify(prefs));
    }
  } catch {
    // Isolated MCP iframe fallback
  }
}
