import React, { useEffect, useState } from 'react';
import {
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  Mail,
  Send,
  User as UserIcon,
  X,
} from 'lucide-react';
import type { Dictionary, Locale } from '../i18n';
import { transport, type SurfaceMode } from '../lib/transport';
import type { UserPublic } from '../types/crivo';

interface AccountModalProps {
  t: Dictionary;
  locale: Locale;
  surfaceMode: SurfaceMode;
  user: UserPublic;
  onUserUpdated: (user: UserPublic) => void;
  onClose: () => void;
}

export const AccountModal: React.FC<AccountModalProps> = ({
  t,
  locale,
  surfaceMode,
  user,
  onUserUpdated,
  onClose,
}) => {
  const [displayName, setDisplayName] = useState(user.display_name);
  const [username, setUsername] = useState(user.username);
  const [savingProfile, setSavingProfile] = useState(false);

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showCurrent, setShowCurrent] = useState(false);
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [savingPassword, setSavingPassword] = useState(false);

  const [sendingVerify, setSendingVerify] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose]);

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setSavingProfile(true);
    try {
      const updated = await transport.updateProfile({
        display_name: displayName.trim(),
        username: username.trim(),
      });
      onUserUpdated(updated);
      setNotice(t.accountProfileSaved);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update profile.');
    } finally {
      setSavingProfile(false);
    }
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    if (newPassword !== confirmPassword) {
      setError(t.accountPasswordMismatch);
      return;
    }
    setSavingPassword(true);
    try {
      await transport.changePassword(currentPassword, newPassword);
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setNotice(t.accountPasswordChanged);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to change password.');
    } finally {
      setSavingPassword(false);
    }
  };

  const handleResendVerification = async () => {
    setError(null);
    setNotice(null);
    setSendingVerify(true);
    try {
      await transport.resendVerification(locale);
      setNotice(t.accountVerificationSent);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to send verification.');
    } finally {
      setSendingVerify(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="account-modal-title"
    >
      <div className="w-full max-w-lg max-h-[90vh] overflow-y-auto rounded-2xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] shadow-2xl p-6 space-y-5">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-emerald-500/15 border border-emerald-500/40 flex items-center justify-center">
              <UserIcon className="w-4 h-4 text-emerald-500" />
            </div>
            <div>
              <h2 id="account-modal-title" className="text-base font-bold">{t.accountTitle}</h2>
              <p className="text-[11px] font-mono text-[var(--crivo-text-tertiary)]">
                @{user.username}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t.close}
            className="p-2 rounded-lg hover:bg-[var(--crivo-bg-tertiary)] cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {error && (
          <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-500">
            {error}
          </div>
        )}
        {notice && (
          <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-500">
            {notice}
          </div>
        )}

        {/* Profile Form */}
        <form onSubmit={handleSaveProfile} className="space-y-3 border-b border-[var(--crivo-border)] pb-5">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--crivo-text-tertiary)]">
            {t.accountProfileSection}
          </h3>

          <div>
            <label className="block text-xs font-medium mb-1 text-[var(--crivo-text-secondary)]">
              {t.authDisplayName}
            </label>
            <input
              type="text"
              required
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs"
            />
          </div>

          <div>
            <label className="block text-xs font-medium mb-1 text-[var(--crivo-text-secondary)]">
              {t.authUsername}
            </label>
            <input
              type="text"
              required
              minLength={3}
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs font-mono"
            />
          </div>

          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="text-xs font-medium text-[var(--crivo-text-secondary)]">
                {t.authEmail}
              </label>
              {user.email_verified ? (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-500">
                  <CheckCircle2 className="w-3 h-3" />
                  {t.accountVerifiedBadge}
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] font-semibold text-amber-500">
                  <Mail className="w-3 h-3" />
                  {t.accountUnverifiedBadge}
                </span>
              )}
            </div>
            <input
              type="email"
              value={user.email}
              readOnly
              disabled
              className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-tertiary)]/50 px-3 py-2 text-xs text-[var(--crivo-text-tertiary)] cursor-not-allowed"
            />
            <p className="mt-1 text-[11px] text-[var(--crivo-text-tertiary)]">
              {t.accountEmailImmutableHint}
            </p>
            {!user.email_verified && surfaceMode === 'web' && (
              <button
                type="button"
                disabled={sendingVerify}
                onClick={() => void handleResendVerification()}
                className="mt-2 inline-flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-1.5 text-[11px] font-semibold text-amber-500 hover:bg-amber-500/20 cursor-pointer"
              >
                <Send className="w-3 h-3" />
                {t.accountResendVerification}
              </button>
            )}
          </div>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={savingProfile}
              className="rounded-lg bg-teal-700 hover:bg-teal-800 dark:bg-teal-600 dark:hover:bg-teal-500 disabled:opacity-60 text-white px-4 py-2 text-xs font-semibold cursor-pointer"
            >
              {savingProfile ? t.loading : t.save}
            </button>
          </div>
        </form>

        {/* Change Password Form */}
        <form onSubmit={handleChangePassword} className="space-y-3">
          <div className="flex items-center gap-1.5">
            <KeyRound className="w-3.5 h-3.5 text-emerald-500" />
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--crivo-text-tertiary)]">
              {t.accountPasswordSection}
            </h3>
          </div>

          <div>
            <label className="block text-xs font-medium mb-1 text-[var(--crivo-text-secondary)]">
              {t.accountCurrentPassword}
            </label>
            <div className="relative">
              <input
                type={showCurrent ? 'text' : 'password'}
                required
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 pr-9 text-xs"
              />
              <button
                type="button"
                aria-label={showCurrent ? 'Hide password' : 'Show password'}
                onClick={() => setShowCurrent((v) => !v)}
                className="absolute inset-y-0 right-2 flex items-center text-[var(--crivo-text-tertiary)] hover:text-[var(--crivo-text-primary)] cursor-pointer"
              >
                {showCurrent ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium mb-1 text-[var(--crivo-text-secondary)]">
              {t.accountNewPassword}
            </label>
            <div className="relative">
              <input
                type={showNew ? 'text' : 'password'}
                required
                minLength={8}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 pr-9 text-xs"
              />
              <button
                type="button"
                aria-label={showNew ? 'Hide password' : 'Show password'}
                onClick={() => setShowNew((v) => !v)}
                className="absolute inset-y-0 right-2 flex items-center text-[var(--crivo-text-tertiary)] hover:text-[var(--crivo-text-primary)] cursor-pointer"
              >
                {showNew ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium mb-1 text-[var(--crivo-text-secondary)]">
              {t.accountConfirmPassword}
            </label>
            <div className="relative">
              <input
                type={showConfirm ? 'text' : 'password'}
                required
                minLength={8}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 pr-9 text-xs"
              />
              <button
                type="button"
                aria-label={showConfirm ? 'Hide password' : 'Show password'}
                onClick={() => setShowConfirm((v) => !v)}
                className="absolute inset-y-0 right-2 flex items-center text-[var(--crivo-text-tertiary)] hover:text-[var(--crivo-text-primary)] cursor-pointer"
              >
                {showConfirm ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>

          <div className="flex justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-[var(--crivo-border)] px-4 py-2 text-xs font-medium cursor-pointer"
            >
              {t.close}
            </button>
            <button
              type="submit"
              disabled={savingPassword}
              className="rounded-lg bg-teal-700 hover:bg-teal-800 dark:bg-teal-600 dark:hover:bg-teal-500 disabled:opacity-60 text-white px-4 py-2 text-xs font-semibold cursor-pointer"
            >
              {savingPassword ? t.loading : t.accountChangePasswordBtn}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
