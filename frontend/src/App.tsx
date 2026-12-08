import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ArrowLeft,
  BookOpen,
  Filter,
  Globe,
  LogOut,
  Moon,
  Sun,
  User as UserIcon,
} from 'lucide-react';
import { AccountModal } from './components/AccountModal';
import { AuditLogTab } from './components/AuditLogTab';
import { AuthScreen } from './components/AuthScreen';
import { ConflictsTab } from './components/ConflictsTab';
import { ExtractionTab } from './components/ExtractionTab';
import { ImportDedupTab } from './components/ImportDedupTab';
import { LibraryView } from './components/LibraryView';
import { OverviewTab } from './components/OverviewTab';
import { PrismaExportTab } from './components/PrismaExportTab';
import { ResearchPilotTab } from './components/ResearchPilotTab';
import { ProtocolTab } from './components/ProtocolTab';
import { ReviewDashboard } from './components/ReviewDashboard';
import { RiskOfBiasTab } from './components/RiskOfBiasTab';
import { WorkbenchTab } from './components/WorkbenchTab';
import { DICTIONARIES, type Locale } from './i18n';
import { transport, type SurfaceMode } from './lib/transport';
import type { ReviewDetail, ReviewSummary, UserPublic } from './types/crivo';

type ReviewStatusFilter = 'active' | 'archived' | 'deleted';

type ActiveTab =
  | 'overview'
  | 'protocol'
  | 'import'
  | 'workbench'
  | 'extraction'
  | 'rob'
  | 'conflicts'
  | 'prisma'
  | 'researchpilot'
  | 'audit';

const VALID_TABS: ReadonlySet<ActiveTab> = new Set([
  'overview',
  'protocol',
  'import',
  'workbench',
  'extraction',
  'rob',
  'conflicts',
  'prisma',
  'researchpilot',
  'audit',
]);

function syncUrlParams(reviewId: string | null, tab: ActiveTab): void {
  try {
    const params = new URLSearchParams(window.location.search);
    if (reviewId) {
      params.set('review', reviewId);
      params.set('tab', tab);
    } else {
      params.delete('review');
      params.delete('tab');
    }
    const qs = params.toString();
    const nextUrl = `${window.location.pathname}${qs ? `?${qs}` : ''}`;
    window.history.replaceState({}, '', nextUrl);
  } catch {
    // Ignore history updates inside isolated iframes
  }
}

export const App: React.FC = () => {
  const [locale, setLocale] = useState<Locale>(() => {
    try {
      const saved = window.localStorage.getItem('crivo_locale');
      return saved === 'en' || saved === 'pt-BR' ? saved : 'pt-BR';
    } catch {
      return 'pt-BR';
    }
  });
  const [theme, setTheme] = useState<'light' | 'dark'>(() => {
    try {
      const saved = window.localStorage.getItem('crivo_theme');
      return saved === 'dark' || saved === 'light' ? saved : 'light';
    } catch {
      return 'light';
    }
  });
  const [surfaceMode, setSurfaceMode] = useState<SurfaceMode>('web');
  const [booting, setBooting] = useState(true);
  const [bootError, setBootError] = useState<string | null>(null);
  const [user, setUser] = useState<UserPublic | null>(null);

  const [reviews, setReviews] = useState<ReviewSummary[]>([]);
  const [reviewFilter, setReviewFilter] = useState<ReviewStatusFilter>('active');
  const [loadingReviews, setLoadingReviews] = useState(false);
  const [activeReview, setActiveReview] = useState<ReviewDetail | null>(null);
  const [activeTab, setActiveTab] = useState<ActiveTab>('protocol');
  const activeTabRef = useRef<ActiveTab>('protocol');
  activeTabRef.current = activeTab;
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const [inviteToken, setInviteToken] = useState<string | null>(null);
  const [inviteEmail, setInviteEmail] = useState<string | null>(null);
  const [globalBanner, setGlobalBanner] = useState<string | null>(null);

  const t = DICTIONARIES[locale];

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark');
    try {
      window.localStorage.setItem('crivo_theme', theme);
    } catch {
      // ignore storage errors in isolated iframes
    }
  }, [theme]);

  useEffect(() => {
    try {
      window.localStorage.setItem('crivo_locale', locale);
    } catch {
      // ignore storage errors in isolated iframes
    }
  }, [locale]);

  const loadReviews = useCallback(async (status: ReviewStatusFilter = 'active') => {
    setLoadingReviews(true);
    try {
      const list = await transport.listReviews(status);
      setReviews(list);
    } finally {
      setLoadingReviews(false);
    }
  }, []);

  const openReview = useCallback(
    async (reviewId: string, targetTab?: ActiveTab) => {
      const detail = await transport.getReview(reviewId);
      setActiveReview(detail);
      setLibraryOpen(false);
      const nextTab = targetTab ?? activeTabRef.current;
      if (targetTab) setActiveTab(targetTab);
      if (transport.getMode() === 'web') {
        syncUrlParams(detail.id, nextTab);
      }
    },
    []
  );

  const runBoot = useCallback(async () => {
    setBooting(true);
    setBootError(null);
    try {
      const params = new URLSearchParams(window.location.search);
      const vToken = params.get('verify_token');
      const iToken = params.get('invite_token');
      const iEmail = params.get('email');

      if (vToken) {
        try {
          const verifiedUser = await transport.verifyEmail(vToken);
          setGlobalBanner(DICTIONARIES[locale].accountVerificationSuccess);
          setUser((prev) => (prev && prev.id === verifiedUser.id ? verifiedUser : prev));
        } catch {
          // ignore invalid/expired token on boot
        }
        try {
          params.delete('verify_token');
          const cleanUrl = `${window.location.pathname}${params.toString() ? `?${params.toString()}` : ''}`;
          window.history.replaceState({}, '', cleanUrl);
        } catch {
          // ignore inside sandboxed iframe
        }
      }

      const sessionUser = await transport.getSessionUser();
      setSurfaceMode(transport.getMode());
      if (sessionUser) {
        if (iToken) {
          try {
            await transport.acceptInvitation(iToken);
          } catch {
            // ignore if email mismatch or already accepted
          }
          try {
            params.delete('invite_token');
            params.delete('email');
            const cleanUrl = `${window.location.pathname}${params.toString() ? `?${params.toString()}` : ''}`;
            window.history.replaceState({}, '', cleanUrl);
          } catch {
            // ignore inside sandboxed iframe
          }
        }
        setUser(sessionUser);
        await loadReviews();

        const urlReviewId = params.get('review');
        const urlTab = params.get('tab') as ActiveTab | null;
        const validTab = urlTab && VALID_TABS.has(urlTab) ? urlTab : 'protocol';
        if (urlReviewId) {
          try {
            const detail = await transport.getReview(urlReviewId);
            setActiveReview(detail);
            setActiveTab(validTab);
          } catch {
            syncUrlParams(null, 'protocol');
          }
        }
      } else if (iToken) {
        setInviteToken(iToken);
        if (iEmail) setInviteEmail(iEmail);
      }
    } catch (err) {
      setBootError(err instanceof Error ? err.message : String(err));
    } finally {
      setBooting(false);
    }
  }, [loadReviews]);

  useEffect(() => {
    const offTheme = transport.onHostThemeChange((newTheme) => setTheme(newTheme));
    const offHint = transport.onActiveReviewHint((reviewId) => {
      void openReview(reviewId);
    });

    void runBoot();

    return () => {
      offTheme();
      offHint();
    };
  }, [runBoot, openReview]);

  const handleAuthenticated = async (authedUser: UserPublic) => {
    setUser(authedUser);
    await loadReviews();
  };

  const handleLogout = () => {
    transport.logout();
    setUser(null);
    setActiveReview(null);
    setReviews([]);
    if (surfaceMode === 'web') {
      syncUrlParams(null, 'protocol');
    }
  };

  if (booting) {
    return (
      <div className="min-h-screen flex items-center justify-center text-sm text-[var(--crivo-text-secondary)]">
        {t.loading}
      </div>
    );
  }

  if (bootError) {
    return (
      <div className="min-h-screen flex flex-col items-center justify-center gap-3 p-6 text-center">
        <div className="max-w-md rounded-xl border border-rose-500/40 bg-rose-500/10 p-5 space-y-3">
          <div className="text-sm font-bold text-rose-500">Crivo SLR — Connection Error</div>
          <p className="text-xs text-[var(--crivo-text-secondary)] break-words">{bootError}</p>
          <button
            type="button"
            onClick={() => void runBoot()}
            className="rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-4 py-1.5 text-xs font-semibold cursor-pointer"
          >
            Retry
          </button>
        </div>
      </div>
    );
  }

  if (!user) {
    return (
      <AuthScreen
        t={t}
        locale={locale}
        onToggleLocale={() => setLocale(locale === 'pt-BR' ? 'en' : 'pt-BR')}
        theme={theme}
        onToggleTheme={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
        onAuthenticated={(u) => void handleAuthenticated(u)}
        inviteToken={inviteToken}
        inviteEmail={inviteEmail}
      />
    );
  }

  const tabs: Array<{ id: ActiveTab; label: string }> = [
    { id: 'overview', label: t.tabOverview },
    { id: 'protocol', label: t.tabProtocol },
    { id: 'import', label: t.tabImport },
    { id: 'workbench', label: t.tabWorkbench },
    { id: 'extraction', label: t.tabExtraction },
    { id: 'rob', label: t.tabRiskOfBias },
    { id: 'conflicts', label: t.tabConflicts },
    { id: 'prisma', label: t.tabPrisma },
    { id: 'researchpilot', label: t.tabResearchPilot },
    { id: 'audit', label: t.tabAudit },
  ];

  return (
    <div className="min-h-screen flex flex-col bg-[var(--crivo-bg-primary)] text-[var(--crivo-text-primary)]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-lg focus:bg-teal-700 focus:px-3 focus:py-2 focus:text-xs focus:font-semibold focus:text-white"
      >
        {t.skipToContent}
      </a>
      {/* Top Bar */}
      <header className="sticky top-0 z-20 border-b border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)]/95 backdrop-blur px-4 py-2.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          {activeReview && (
            <button
              type="button"
              onClick={() => {
                setActiveReview(null);
                setLibraryOpen(false);
                if (surfaceMode === 'web') {
                  syncUrlParams(null, 'protocol');
                }
                void loadReviews(reviewFilter);
              }}
              className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-2.5 py-1.5 text-xs font-medium hover:border-emerald-500 cursor-pointer"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              {t.backToDashboard}
            </button>
          )}
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-teal-700/10 dark:bg-teal-500/15 border border-teal-700/30 dark:border-teal-500/40 flex items-center justify-center">
              <Filter className="w-4 h-4 text-teal-700 dark:text-teal-400" />
            </div>
            <div className="flex items-baseline gap-2 min-w-0">
              <span className="font-bold text-sm tracking-tight shrink-0">{t.appName}</span>
              {activeReview && (
                <span className="text-xs text-[var(--crivo-text-secondary)] truncate max-w-[260px]">
                  / {activeReview.title}
                </span>
              )}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <span className="hidden sm:inline-block rounded-md bg-[var(--crivo-bg-tertiary)] px-2 py-1 text-[11px] font-mono text-[var(--crivo-text-secondary)]">
            {surfaceMode === 'mcp' ? t.surfaceMcp : t.surfaceWeb}
          </span>
          <button
            type="button"
            onClick={() => setLibraryOpen((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
              libraryOpen
                ? 'border-emerald-500 bg-emerald-500/15 text-emerald-500'
                : 'border-[var(--crivo-border)] hover:border-emerald-500'
            }`}
          >
            <BookOpen className="w-3.5 h-3.5 text-emerald-500" />
            <span>{t.navMyLibrary}</span>
          </button>
          <button
            type="button"
            onClick={() => setAccountOpen(true)}
            title={t.accountTitle}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--crivo-border)] px-2.5 py-1.5 text-xs font-medium hover:border-emerald-500 transition-colors cursor-pointer"
          >
            <UserIcon className="w-3.5 h-3.5 text-emerald-500" />
            <span>@{user.username}</span>
            {!user.email_verified && (
              <span
                className="w-2 h-2 rounded-full bg-amber-400"
                title={t.accountUnverifiedBadge}
              />
            )}
          </button>

          <button
            type="button"
            onClick={() => setLocale(locale === 'pt-BR' ? 'en' : 'pt-BR')}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-[var(--crivo-border)] text-xs font-medium hover:border-emerald-500 cursor-pointer"
          >
            <Globe className="w-3.5 h-3.5 text-emerald-500" />
            {locale === 'pt-BR' ? 'PT-BR' : 'EN'}
          </button>

          <button
            type="button"
            onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
            title={theme === 'dark' ? t.themeLight : t.themeDark}
            aria-label={theme === 'dark' ? t.themeLight : t.themeDark}
            className="p-2 rounded-lg border border-[var(--crivo-border)] hover:border-emerald-500 cursor-pointer"
          >
            {theme === 'dark' ? (
              <Sun className="w-4 h-4 text-amber-400" />
            ) : (
              <Moon className="w-4 h-4 text-slate-600" />
            )}
          </button>

          {surfaceMode === 'web' && (
            <button
              type="button"
              onClick={handleLogout}
              title={t.logout}
              aria-label={t.logout}
              className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-2.5 py-2 text-xs text-rose-500 hover:bg-rose-500/10 cursor-pointer"
            >
              <LogOut className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </header>

      {/* Main Area */}
      {globalBanner && (
        <div className="bg-emerald-500/15 border-b border-emerald-500/40 px-4 py-2 text-xs text-emerald-500 flex items-center justify-between">
          <span>{globalBanner}</span>
          <button
            type="button"
            onClick={() => setGlobalBanner(null)}
            className="font-semibold hover:underline cursor-pointer"
          >
            {t.close}
          </button>
        </div>
      )}
      {libraryOpen ? (
        <main className="flex-1">
          <LibraryView
            t={t}
            surfaceMode={surfaceMode}
            onBack={() => setLibraryOpen(false)}
          />
        </main>
      ) : !activeReview ? (
        <main className="flex-1">
          <ReviewDashboard
            t={t}
            locale={locale}
            surfaceMode={surfaceMode}
            reviews={reviews}
            reviewFilter={reviewFilter}
            onFilterChange={(next) => {
              setReviewFilter(next);
              void loadReviews(next);
            }}
            loading={loadingReviews}
            onRefresh={() => loadReviews(reviewFilter)}
            onSelectReview={(id) => void openReview(id)}
          />
        </main>
      ) : (
        <div className="flex-1 flex flex-col">
          <nav
            role="tablist"
            aria-label="Review sections"
            className="border-b border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-4 flex gap-1 overflow-x-auto"
          >
            {tabs.map((tab) => (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={activeTab === tab.id}
                onClick={() => {
                  setActiveTab(tab.id);
                  if (surfaceMode === 'web' && activeReview) {
                    syncUrlParams(activeReview.id, tab.id);
                  }
                }}
                className={`px-3.5 py-2.5 text-xs font-semibold border-b-2 whitespace-nowrap transition-colors cursor-pointer ${
                  activeTab === tab.id
                    ? 'border-teal-700 dark:border-teal-400 text-teal-700 dark:text-teal-400'
                    : 'border-transparent text-[var(--crivo-text-secondary)] hover:text-[var(--crivo-text-primary)]'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </nav>

          <main
            id="main-content"
            className={`flex-1 w-full mx-auto px-4 ${
              activeTab === 'workbench' || activeTab === 'extraction' || activeTab === 'rob'
                ? 'py-4'
                : 'max-w-6xl py-6'
            }`}
          >
            {activeTab === 'overview' && (
              <OverviewTab
                key={activeReview.id}
                t={t}
                locale={locale}
                review={activeReview}
                onNavigateTab={(target) => {
                  setActiveTab(target);
                  if (surfaceMode === 'web') {
                    syncUrlParams(activeReview.id, target);
                  }
                }}
              />
            )}
            {activeTab === 'protocol' && (
              <ProtocolTab
                key={activeReview.id}
                t={t}
                locale={locale}
                review={activeReview}
                onUpdated={(updated) => setActiveReview(updated)}
              />
            )}
            {activeTab === 'import' && (
              <ImportDedupTab
                key={activeReview.id}
                t={t}
                review={activeReview}
                onReviewChanged={() => openReview(activeReview.id)}
              />
            )}
            {activeTab === 'workbench' && (
              <WorkbenchTab
                key={activeReview.id}
                t={t}
                review={activeReview}
                surfaceMode={surfaceMode}
              />
            )}
            {activeTab === 'extraction' && (
              <ExtractionTab
                key={activeReview.id}
                t={t}
                review={activeReview}
                surfaceMode={surfaceMode}
              />
            )}
            {activeTab === 'rob' && (
              <RiskOfBiasTab
                key={activeReview.id}
                t={t}
                locale={locale}
                review={activeReview}
                surfaceMode={surfaceMode}
              />
            )}
            {activeTab === 'conflicts' && (
              <ConflictsTab
                key={activeReview.id}
                t={t}
                review={activeReview}
                surfaceMode={surfaceMode}
                onReviewUpdated={(updated) => setActiveReview(updated)}
              />
            )}
            {activeTab === 'prisma' && (
              <PrismaExportTab key={activeReview.id} t={t} locale={locale} review={activeReview} />
            )}
            {activeTab === 'researchpilot' && (
              <ResearchPilotTab key={activeReview.id} t={t} review={activeReview} />
            )}
            {activeTab === 'audit' && (
              <AuditLogTab key={activeReview.id} t={t} reviewId={activeReview.id} />
            )}
          </main>
        </div>
      )}

      {accountOpen && user && (
        <AccountModal
          t={t}
          locale={locale}
          surfaceMode={surfaceMode}
          user={user}
          onUserUpdated={(updated) => setUser(updated)}
          onClose={() => setAccountOpen(false)}
        />
      )}
    </div>
  );
};

export default App;
