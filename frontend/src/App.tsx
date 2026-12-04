import React, { useCallback, useEffect, useState } from 'react';
import {
  ArrowLeft,
  Filter,
  Globe,
  LogOut,
  Moon,
  Sun,
} from 'lucide-react';
import { AuditLogTab } from './components/AuditLogTab';
import { AuthScreen } from './components/AuthScreen';
import { ConflictsTab } from './components/ConflictsTab';
import { ExtractionTab } from './components/ExtractionTab';
import { ImportDedupTab } from './components/ImportDedupTab';
import { PrismaExportTab } from './components/PrismaExportTab';
import { ProtocolTab } from './components/ProtocolTab';
import { ReviewDashboard } from './components/ReviewDashboard';
import { WorkbenchTab } from './components/WorkbenchTab';
import { DICTIONARIES, type Locale } from './i18n';
import { transport, type SurfaceMode } from './lib/transport';
import type { ReviewDetail, ReviewSummary, UserPublic } from './types/crivo';

type ActiveTab =
  | 'protocol'
  | 'import'
  | 'workbench'
  | 'extraction'
  | 'conflicts'
  | 'prisma'
  | 'audit';

export const App: React.FC = () => {
  const [locale, setLocale] = useState<Locale>('pt-BR');
  const [theme, setTheme] = useState<'light' | 'dark'>('dark');
  const [surfaceMode, setSurfaceMode] = useState<SurfaceMode>('web');
  const [booting, setBooting] = useState(true);
  const [user, setUser] = useState<UserPublic | null>(null);

  const [reviews, setReviews] = useState<ReviewSummary[]>([]);
  const [loadingReviews, setLoadingReviews] = useState(false);
  const [activeReview, setActiveReview] = useState<ReviewDetail | null>(null);
  const [activeTab, setActiveTab] = useState<ActiveTab>('protocol');

  const t = DICTIONARIES[locale];

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark');
  }, [theme]);

  const loadReviews = useCallback(async () => {
    setLoadingReviews(true);
    try {
      const list = await transport.listReviews();
      setReviews(list);
    } finally {
      setLoadingReviews(false);
    }
  }, []);

  const openReview = useCallback(async (reviewId: string) => {
    const detail = await transport.getReview(reviewId);
    setActiveReview(detail);
  }, []);

  useEffect(() => {
    const offTheme = transport.onHostThemeChange((newTheme) => setTheme(newTheme));
    const offHint = transport.onActiveReviewHint((reviewId) => {
      void openReview(reviewId);
    });

    (async () => {
      try {
        const sessionUser = await transport.getSessionUser();
        setSurfaceMode(transport.getMode());
        if (sessionUser) {
          setUser(sessionUser);
          await loadReviews();
        }
      } finally {
        setBooting(false);
      }
    })();

    return () => {
      offTheme();
      offHint();
    };
  }, [loadReviews, openReview]);

  const handleAuthenticated = async (authedUser: UserPublic) => {
    setUser(authedUser);
    await loadReviews();
  };

  const handleLogout = () => {
    transport.logout();
    setUser(null);
    setActiveReview(null);
    setReviews([]);
  };

  if (booting) {
    return (
      <div className="min-h-screen flex items-center justify-center text-sm text-[var(--crivo-text-secondary)]">
        {t.loading}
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
      />
    );
  }

  const tabs: Array<{ id: ActiveTab; label: string }> = [
    { id: 'protocol', label: t.tabProtocol },
    { id: 'import', label: t.tabImport },
    { id: 'workbench', label: t.tabWorkbench },
    { id: 'extraction', label: t.tabExtraction },
    { id: 'conflicts', label: t.tabConflicts },
    { id: 'prisma', label: t.tabPrisma },
    { id: 'audit', label: t.tabAudit },
  ];

  return (
    <div className="min-h-screen flex flex-col bg-[var(--crivo-bg-primary)] text-[var(--crivo-text-primary)]">
      {/* Top Bar */}
      <header className="sticky top-0 z-20 border-b border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)]/95 backdrop-blur px-4 py-2.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          {activeReview && (
            <button
              type="button"
              onClick={() => {
                setActiveReview(null);
                void loadReviews();
              }}
              className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-2.5 py-1.5 text-xs font-medium hover:border-emerald-500 cursor-pointer"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              {t.backToDashboard}
            </button>
          )}
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-emerald-500/15 border border-emerald-500/40 flex items-center justify-center">
              <Filter className="w-4 h-4 text-emerald-500" />
            </div>
            <div>
              <span className="font-bold text-sm tracking-tight">{t.appName}</span>
              {activeReview && (
                <span className="ml-2 text-xs text-[var(--crivo-text-secondary)] truncate max-w-[260px] inline-block align-bottom">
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
          <span className="text-xs font-medium px-2">@{user.username}</span>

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
            className="p-1.5 rounded-lg border border-[var(--crivo-border)] hover:border-emerald-500 cursor-pointer"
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
              className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-2.5 py-1.5 text-xs text-rose-500 hover:bg-rose-500/10 cursor-pointer"
            >
              <LogOut className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </header>

      {/* Main Area */}
      {!activeReview ? (
        <main className="flex-1">
          <ReviewDashboard
            t={t}
            surfaceMode={surfaceMode}
            reviews={reviews}
            loading={loadingReviews}
            onRefresh={loadReviews}
            onSelectReview={(id) => void openReview(id)}
          />
        </main>
      ) : (
        <div className="flex-1 flex flex-col">
          <nav className="border-b border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-4 flex gap-1 overflow-x-auto">
            {tabs.map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={`px-3.5 py-2.5 text-xs font-semibold border-b-2 whitespace-nowrap transition-colors cursor-pointer ${
                  activeTab === tab.id
                    ? 'border-emerald-500 text-emerald-500'
                    : 'border-transparent text-[var(--crivo-text-secondary)] hover:text-[var(--crivo-text-primary)]'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </nav>

          <main className="flex-1 max-w-6xl w-full mx-auto px-4 py-6">
            {activeTab === 'protocol' && (
              <ProtocolTab
                t={t}
                review={activeReview}
                onUpdated={(updated) => setActiveReview(updated)}
              />
            )}
            {activeTab === 'import' && (
              <ImportDedupTab
                t={t}
                review={activeReview}
                onReviewChanged={() => openReview(activeReview.id)}
              />
            )}
            {activeTab === 'workbench' && (
              <WorkbenchTab
                t={t}
                review={activeReview}
                surfaceMode={surfaceMode}
              />
            )}
            {activeTab === 'extraction' && (
              <ExtractionTab
                t={t}
                review={activeReview}
                surfaceMode={surfaceMode}
              />
            )}
            {activeTab === 'conflicts' && (
              <ConflictsTab
                t={t}
                review={activeReview}
                surfaceMode={surfaceMode}
                onReviewUpdated={(updated) => setActiveReview(updated)}
              />
            )}
            {activeTab === 'prisma' && (
              <PrismaExportTab t={t} review={activeReview} />
            )}
            {activeTab === 'audit' && (
              <AuditLogTab t={t} reviewId={activeReview.id} />
            )}
          </main>
        </div>
      )}
    </div>
  );
};

export default App;
