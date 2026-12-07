import React, { useState } from 'react';
import { Eye, EyeOff, Filter, Globe, Moon, Sun } from 'lucide-react';
import type { Dictionary, Locale } from '../i18n';
import { transport } from '../lib/transport';
import type { UserPublic } from '../types/crivo';

interface AuthScreenProps {
  t: Dictionary;
  locale: Locale;
  onToggleLocale: () => void;
  theme: 'light' | 'dark';
  onToggleTheme: () => void;
  onAuthenticated: (user: UserPublic) => void;
  inviteToken?: string | null;
  inviteEmail?: string | null;
}

export const AuthScreen: React.FC<AuthScreenProps> = ({
  t,
  locale,
  onToggleLocale,
  theme,
  onToggleTheme,
  onAuthenticated,
  inviteToken,
  inviteEmail,
}) => {
  const initialResetToken =
    typeof window !== 'undefined'
      ? new URLSearchParams(window.location.search).get('reset_token')
      : null;
  const [mode, setMode] = useState<'login' | 'register' | 'forgot' | 'reset'>(
    initialResetToken ? 'reset' : inviteToken ? 'register' : 'login'
  );
  const [identifier, setIdentifier] = useState(inviteEmail || '');
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState(inviteEmail || '');
  const [displayName, setDisplayName] = useState('');
  const [password, setPassword] = useState('');
  const [resetToken, setResetToken] = useState(initialResetToken || '');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [infoMsg, setInfoMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfoMsg(null);
    setSubmitting(true);
    try {
      if (mode === 'login') {
        const res = await transport.login(identifier, password);
        if (inviteToken) {
          try {
            await transport.acceptInvitation(inviteToken);
          } catch {
            // ignore if already accepted or email mismatch
          }
        }
        onAuthenticated(res.user);
      } else if (mode === 'forgot') {
        const res = await transport.forgotPassword(email, locale);
        setInfoMsg(res.message);
      } else if (mode === 'reset') {
        await transport.resetPassword(resetToken, password);
        setPassword('');
        setMode('login');
        setInfoMsg(
          locale === 'pt-BR'
            ? 'Senha redefinida com sucesso. Faça login com a nova senha.'
            : 'Password reset successfully. Sign in with your new password.'
        );
      } else {
        const res = await transport.register(
          {
            username,
            email,
            display_name: displayName,
            password,
          },
          { inviteToken: inviteToken || undefined, locale }
        );
        onAuthenticated(res.user);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col justify-center items-center px-4 py-10 bg-[var(--crivo-bg-primary)] text-[var(--crivo-text-primary)]">
      <div className="absolute top-4 right-4 flex items-center gap-2">
        <button
          type="button"
          onClick={onToggleLocale}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] text-xs font-medium hover:border-emerald-500 transition-colors cursor-pointer"
        >
          <Globe className="w-3.5 h-3.5 text-emerald-500" />
          {locale === 'pt-BR' ? 'PT-BR' : 'EN'}
        </button>
        <button
          type="button"
          onClick={onToggleTheme}
          title={theme === 'dark' ? t.themeLight : t.themeDark}
          aria-label={theme === 'dark' ? t.themeLight : t.themeDark}
          className="p-2 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] hover:border-emerald-500 transition-colors cursor-pointer"
        >
          {theme === 'dark' ? (
            <Sun className="w-4 h-4 text-amber-400" />
          ) : (
            <Moon className="w-4 h-4 text-slate-600" />
          )}
        </button>
      </div>

      <div className="w-full max-w-md rounded-2xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] shadow-xl p-8">
        <div className="flex items-center gap-3 mb-6">
          <div className="w-11 h-11 rounded-xl bg-teal-700/10 dark:bg-teal-500/15 border border-teal-700/30 dark:border-teal-500/40 flex items-center justify-center">
            <Filter className="w-6 h-6 text-teal-700 dark:text-teal-400" />
          </div>
          <div>
            <h1 className="text-xl font-bold tracking-tight">{t.appName} SLR</h1>
            <p className="text-xs text-[var(--crivo-text-secondary)]">{t.tagline}</p>
          </div>
        </div>

        <h2 className="text-base font-semibold mb-4">
          {mode === 'login' ? t.authLoginTitle : t.authRegisterTitle}
        </h2>

        {inviteToken && (
          <div className="mb-4 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-500">
            {t.inviteBannerTitle}
          </div>
        )}

        {error && (
          <div className="mb-4 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-500">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3.5">
          {mode === 'login' && (
            <div>
              <label className="block text-xs font-medium text-[var(--crivo-text-secondary)] mb-1">
                {t.authIdentifier}
              </label>
              <input
                type="text"
                required
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                placeholder="owner"
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
              />
            </div>
          )}

          {mode === 'register' && (
            <>
              <div>
                <label className="block text-xs font-medium text-[var(--crivo-text-secondary)] mb-1">
                  {t.authUsername}
                </label>
                <input
                  type="text"
                  required
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-[var(--crivo-text-secondary)] mb-1">
                  {t.authEmail}
                </label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-[var(--crivo-text-secondary)] mb-1">
                  {t.authDisplayName}
                </label>
                <input
                  type="text"
                  required
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
                />
              </div>
            </>
          )}

          {infoMsg && (
            <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-700 dark:text-emerald-300">
              {infoMsg}
            </div>
          )}

          {mode === 'forgot' && (
            <div>
              <label className="block text-xs font-medium text-[var(--crivo-text-secondary)] mb-1">
                {t.authEmail}
              </label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
              />
            </div>
          )}

          {mode === 'reset' && (
            <div>
              <label className="block text-xs font-medium text-[var(--crivo-text-secondary)] mb-1">
                Reset Token
              </label>
              <input
                type="text"
                required
                value={resetToken}
                onChange={(e) => setResetToken(e.target.value)}
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
              />
            </div>
          )}

          {mode !== 'forgot' && (
            <div>
              <label className="block text-xs font-medium text-[var(--crivo-text-secondary)] mb-1">
                {t.authPassword}
              </label>
              <div className="relative">
                <input
                  type={showPassword ? 'text' : 'password'}
                  required
                  minLength={mode === 'register' || mode === 'reset' ? 8 : 1}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] pl-3 pr-10 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  className="absolute inset-y-0 right-0 flex items-center px-3 text-[var(--crivo-text-tertiary)] hover:text-[var(--crivo-text-primary)] cursor-pointer"
                >
                  {showPassword ? (
                    <EyeOff className="w-4 h-4" />
                  ) : (
                    <Eye className="w-4 h-4" />
                  )}
                </button>
              </div>
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-lg bg-teal-700 hover:bg-teal-800 dark:bg-teal-600 dark:hover:bg-teal-500 disabled:opacity-60 text-white font-semibold py-2.5 text-sm transition-colors cursor-pointer"
          >
            {submitting
              ? t.loading
              : mode === 'login'
                ? t.authSignIn
                : mode === 'forgot'
                  ? locale === 'pt-BR'
                    ? 'Enviar link de redefinição'
                    : 'Send reset link'
                  : mode === 'reset'
                    ? locale === 'pt-BR'
                      ? 'Redefinir senha'
                      : 'Reset password'
                    : t.authCreateAccount}
          </button>
        </form>

        <div className="mt-5 flex flex-wrap items-center justify-center gap-4 text-center">
          <button
            type="button"
            onClick={() => {
              setError(null);
              setInfoMsg(null);
              setMode(mode === 'login' ? 'register' : 'login');
            }}
            className="text-xs font-medium text-teal-700 dark:text-teal-400 hover:underline cursor-pointer"
          >
            {mode === 'login' ? t.authSwitchToRegister : t.authSwitchToLogin}
          </button>
          {mode === 'login' && (
            <button
              type="button"
              onClick={() => {
                setError(null);
                setInfoMsg(null);
                setMode('forgot');
              }}
              className="text-xs font-medium text-[var(--crivo-text-secondary)] hover:underline cursor-pointer"
            >
              {locale === 'pt-BR' ? 'Esqueci minha senha' : 'Forgot password?'}
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
