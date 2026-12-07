import React, { useEffect, useState } from 'react';
import {
  Bot,
  Dices,
  Eye,
  EyeOff,
  Mail,
  Plus,
  Save,
  Trash2,
  UserPlus,
  Users,
} from 'lucide-react';
import type { Dictionary, Locale } from '../i18n';
import { transport } from '../lib/transport';
import { hasReviewPermission } from '../types/crivo';
import type {
  CalibrationSampleReport,
  CriterionItem,
  ProtocolFramework,
  ResearchQuestion,
  ReviewDetail,
  ReviewInvitationInfo,
  ReviewRole,
} from '../types/crivo';

interface ProtocolTabProps {
  t: Dictionary;
  locale: Locale;
  review: ReviewDetail;
  onUpdated: (updated: ReviewDetail) => void;
}

export const ProtocolTab: React.FC<ProtocolTabProps> = ({
  t,
  locale,
  review,
  onUpdated,
}) => {
  const canEdit = hasReviewPermission(review.my_role, 'edit_protocol');
  const isOwner = review.my_role === 'owner';
  const canManageTeam = hasReviewPermission(review.my_role, 'manage_members');

  const [framework, setFramework] = useState<ProtocolFramework>(review.protocol.framework);
  const [dimEdits, setDimEdits] = useState<
    Record<string, { label: string; description: string; termsCsv: string; color: string }>
  >({});
  const [rqs, setRqs] = useState<ResearchQuestion[]>(review.protocol.research_questions);
  const [incCriteria, setIncCriteria] = useState<CriterionItem[]>(
    review.protocol.inclusion_criteria
  );
  const [excCriteria, setExcCriteria] = useState<CriterionItem[]>(
    review.protocol.exclusion_criteria
  );
  const [reasonsCsv, setReasonsCsv] = useState(
    review.protocol.exclusion_reasons.join(', ')
  );
  const [labelsCsv, setLabelsCsv] = useState(review.protocol.labels_catalog.join(', '));
  const [kwIncCsv, setKwIncCsv] = useState(review.protocol.keywords_include.join(', '));
  const [kwExcCsv, setKwExcCsv] = useState(review.protocol.keywords_exclude.join(', '));

  const [quorum, setQuorum] = useState(review.required_reviewers);
  const [pilotSize, setPilotSize] = useState(20);
  const [pilotSeed, setPilotSeed] = useState(42);
  const [pilotResult, setPilotResult] = useState<CalibrationSampleReport | null>(null);

  const [inviteId, setInviteId] = useState('');
  const [inviteRole, setInviteRole] = useState<ReviewRole>('reviewer');
  const [invitations, setInvitations] = useState<ReviewInvitationInfo[]>([]);
  const [confirmRemoveUserId, setConfirmRemoveUserId] = useState<string | null>(null);

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    setFramework(review.protocol.framework);
    const mapped: Record<
      string,
      { label: string; description: string; termsCsv: string; color: string }
    > = {};
    for (const [key, dim] of Object.entries(review.protocol.framework_data)) {
      mapped[key] = {
        label: dim.label,
        description: dim.description,
        termsCsv: dim.terms.join(', '),
        color: dim.color,
      };
    }
    setDimEdits(mapped);
    setRqs(review.protocol.research_questions);
    setIncCriteria(review.protocol.inclusion_criteria);
    setExcCriteria(review.protocol.exclusion_criteria);
    setReasonsCsv(review.protocol.exclusion_reasons.join(', '));
    setLabelsCsv(review.protocol.labels_catalog.join(', '));
    setKwIncCsv(review.protocol.keywords_include.join(', '));
    setKwExcCsv(review.protocol.keywords_exclude.join(', '));
    setQuorum(review.required_reviewers);
    void transport
      .listInvitations(review.id)
      .then((list) => setInvitations(list.filter((i) => i.status === 'pending')))
      .catch(() => setInvitations([]));
  }, [review]);

  const splitCsv = (raw: string) =>
    raw
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);

  const handleSaveProtocol = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const frameworkDataPayload: Record<string, unknown> = {};
      for (const [k, v] of Object.entries(dimEdits)) {
        frameworkDataPayload[k] = {
          label: v.label,
          description: v.description,
          terms: splitCsv(v.termsCsv),
          color: v.color,
        };
      }
      const updated = await transport.updateProtocol(review.id, {
        framework,
        framework_data: frameworkDataPayload,
        research_questions: rqs.filter((r) => r.question.trim()),
        inclusion_criteria: incCriteria.filter((c) => c.text.trim()),
        exclusion_criteria: excCriteria.filter((c) => c.text.trim()),
        exclusion_reasons: splitCsv(reasonsCsv),
        labels_catalog: splitCsv(labelsCsv),
        keywords_include: splitCsv(kwIncCsv),
        keywords_exclude: splitCsv(kwExcCsv),
      });
      onUpdated(updated);
      setNotice(t.protoSaveSuccess);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save protocol.');
    } finally {
      setSaving(false);
    }
  };

  const handleToggleBlind = async () => {
    setError(null);
    try {
      const updated = await transport.setBlindMode(review.id, !review.blind_mode);
      onUpdated(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to toggle Blind Mode.');
    }
  };

  const handleSaveQuorum = async () => {
    setError(null);
    try {
      const updated = await transport.updateQuorum(review.id, quorum);
      onUpdated(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update quorum.');
    }
  };

  const handleChangeConflictMethod = async (
    method: 'consensus' | 'majority'
  ) => {
    setError(null);
    try {
      const updated = await transport.updateReviewMetadata(review.id, {
        conflict_resolution_method: method,
      });
      onUpdated(updated);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Failed to update conflict method.'
      );
    }
  };

  const handleDrawPilot = async (reset: boolean) => {
    setError(null);
    try {
      const report = await transport.drawPilotSample(
        review.id,
        pilotSize,
        pilotSeed,
        reset
      );
      setPilotResult(report);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to draw pilot sample.');
    }
  };

  const handleInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!inviteId.trim()) return;
    setError(null);
    setNotice(null);
    try {
      const res = await transport.inviteMember(
        review.id,
        inviteId.trim(),
        inviteRole,
        locale
      );
      setInviteId('');
      if (res.outcome === 'invitation_sent') {
        setNotice(t.protoInvitationSentNotice);
      } else {
        setNotice(t.protoMemberAddedNotice);
      }
      onUpdated(await transport.getReview(review.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to invite member.');
    }
  };

  const handleRevokeInvitation = async (invitationId: string) => {
    setError(null);
    try {
      await transport.revokeInvitation(review.id, invitationId);
      setInvitations((prev) => prev.filter((i) => i.id !== invitationId));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to revoke invitation.');
    }
  };

  const handleRoleChange = async (userId: string, newRole: ReviewRole) => {
    setError(null);
    try {
      await transport.updateMemberRole(review.id, userId, newRole);
      onUpdated(await transport.getReview(review.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update role.');
    }
  };

  const handleRemoveMember = async (userId: string) => {
    setError(null);
    try {
      await transport.removeMember(review.id, userId);
      onUpdated(await transport.getReview(review.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to remove member.');
    }
  };

  return (
    <div className="space-y-6">
      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-500">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-500">
          {notice}
        </div>
      )}

      {/* Governance, Quorum & Calibration Pilot */}
      <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-4">
        <h3 className="font-semibold text-sm">{t.protoGovernanceTitle}</h3>
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-end">
          <div className="lg:col-span-3 space-y-1.5">
            <span className="block text-xs text-[var(--crivo-text-secondary)]">
              {t.protoBlindModeLabel}
            </span>
            <button
              type="button"
              disabled={!isOwner}
              onClick={() => void handleToggleBlind()}
              className={`w-full inline-flex items-center justify-center gap-2 rounded-lg px-4 py-2 text-xs font-semibold border transition-colors cursor-pointer disabled:opacity-50 ${
                review.blind_mode
                  ? 'border-amber-500/40 bg-amber-500/10 text-amber-500'
                  : 'border-emerald-500/40 bg-emerald-500/10 text-emerald-500'
              }`}
            >
              {review.blind_mode ? (
                <EyeOff className="w-4 h-4" />
              ) : (
                <Eye className="w-4 h-4" />
              )}
              {review.blind_mode ? t.dashBlindOn : t.dashBlindOff}
            </button>
          </div>

          <div className="lg:col-span-3 space-y-1.5">
            <label className="block text-xs text-[var(--crivo-text-secondary)]">
              {t.protoQuorumLabel}
            </label>
            <div className="flex gap-2">
              <input
                type="number"
                min={1}
                max={20}
                disabled={!isOwner}
                value={quorum}
                onChange={(e) => setQuorum(Number(e.target.value) || 1)}
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs tabular-nums"
              />
              {isOwner && (
                <button
                  type="button"
                  onClick={() => void handleSaveQuorum()}
                  className="rounded-lg bg-teal-700 hover:bg-teal-800 dark:bg-teal-600 dark:hover:bg-teal-500 text-white px-3.5 py-2 text-xs font-semibold whitespace-nowrap cursor-pointer"
                >
                  {t.save}
                </button>
              )}
            </div>
          </div>

          <div className="lg:col-span-3 space-y-1.5">
            <label className="block text-xs text-[var(--crivo-text-secondary)]">
              {t.protoConflictMethodLabel}
            </label>
            <select
              disabled={!isOwner}
              value={review.conflict_resolution_method ?? 'consensus'}
              onChange={(e) =>
                void handleChangeConflictMethod(
                  e.target.value as 'consensus' | 'majority'
                )
              }
              className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs"
            >
              <option value="consensus">{t.protoConflictConsensus}</option>
              <option value="majority">{t.protoConflictMajority}</option>
            </select>
          </div>

          <div className="lg:col-span-12 space-y-1.5">
            <span className="block text-xs text-[var(--crivo-text-secondary)]">
              {t.protoPilotTitle}
            </span>
            <div className="flex flex-wrap xl:flex-nowrap items-end gap-2">
              <label className="space-y-1">
                <span className="block text-[10px] uppercase tracking-wider text-[var(--crivo-text-tertiary)] whitespace-nowrap">
                  {t.protoPilotSize}
                </span>
                <input
                  type="number"
                  min={1}
                  max={500}
                  disabled={!canEdit}
                  value={pilotSize}
                  onChange={(e) => setPilotSize(Number(e.target.value) || 20)}
                  className="w-20 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-2 text-xs tabular-nums"
                />
              </label>
              <label className="space-y-1">
                <span className="block text-[10px] uppercase tracking-wider text-[var(--crivo-text-tertiary)] whitespace-nowrap">
                  {t.protoPilotSeed}
                </span>
                <input
                  type="number"
                  disabled={!canEdit}
                  value={pilotSeed}
                  onChange={(e) => setPilotSeed(Number(e.target.value) || 42)}
                  className="w-20 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-2 text-xs tabular-nums"
                />
              </label>
              {canEdit && (
                <>
                  <button
                    type="button"
                    onClick={() => void handleDrawPilot(false)}
                    className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs font-medium hover:border-emerald-500 cursor-pointer"
                  >
                    <Dices className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                    {t.protoPilotDraw}
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDrawPilot(true)}
                    className="whitespace-nowrap rounded-lg border border-[var(--crivo-border)] px-2.5 py-2 text-xs hover:border-amber-500 cursor-pointer"
                  >
                    {t.protoPilotReset}
                  </button>
                </>
              )}
            </div>
            {pilotResult && (
              <p className="text-[11px] text-emerald-500">
                {pilotResult.pilot_articles_count} {t.protoPilotResult} (seed={pilotResult.seed})
              </p>
            )}
          </div>
        </div>
      </div>

      {/* Protocol Form */}
      <form
        onSubmit={handleSaveProtocol}
        className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-5"
      >
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <label className="text-xs font-semibold text-[var(--crivo-text-secondary)]">
              {t.protoFramework}:
            </label>
            <select
              disabled={!canEdit}
              value={framework}
              onChange={(e) => setFramework(e.target.value as ProtocolFramework)}
              className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-1.5 text-sm font-medium"
            >
              <option value="PICO">PICO</option>
              <option value="PICOC">PICOC</option>
              <option value="PECO">PECO</option>
              <option value="SPIDER">SPIDER</option>
              <option value="FREE">FREE</option>
            </select>
          </div>

          {canEdit && (
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-4 py-2 text-xs font-semibold cursor-pointer"
            >
              <Save className="w-3.5 h-3.5" />
              {saving ? t.loading : t.save}
            </button>
          )}
        </div>

        {/* Dimensions */}
        {Object.keys(dimEdits).length > 0 && (
          <div className="space-y-3">
            <h4 className="text-xs font-semibold uppercase tracking-wider text-[var(--crivo-text-tertiary)]">
              {t.protoDimensions}
            </h4>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {Object.entries(dimEdits).map(([key, dim]) => (
                <div
                  key={key}
                  className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-3 space-y-2"
                >
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold">{dim.label || key}</span>
                    <span className="text-[10px] uppercase font-mono px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-500">
                      {dim.color}
                    </span>
                  </div>
                  <input
                    type="text"
                    disabled={!canEdit}
                    placeholder={t.protoDimDesc}
                    value={dim.description}
                    onChange={(e) =>
                      setDimEdits({
                        ...dimEdits,
                        [key]: { ...dim, description: e.target.value },
                      })
                    }
                    className="w-full rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2.5 py-1.5 text-xs"
                  />
                  <input
                    type="text"
                    disabled={!canEdit}
                    placeholder={t.protoDimTerms}
                    value={dim.termsCsv}
                    onChange={(e) =>
                      setDimEdits({
                        ...dimEdits,
                        [key]: { ...dim, termsCsv: e.target.value },
                      })
                    }
                    className="w-full rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] px-2.5 py-1.5 text-xs"
                  />
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Research Questions */}
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-semibold uppercase tracking-wider text-[var(--crivo-text-tertiary)]">
              {t.protoRqs}
            </h4>
            {canEdit && (
              <button
                type="button"
                onClick={() =>
                  setRqs([
                    ...rqs,
                    { id: `RQ-${rqs.length + 1}`, question: '', motivation: '' },
                  ])
                }
                className="inline-flex items-center gap-1 text-xs text-emerald-500 hover:underline cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" />
                {t.add}
              </button>
            )}
          </div>
          <div className="space-y-2">
            {rqs.map((rq, idx) => (
              <div key={idx} className="flex gap-2 items-center">
                <input
                  type="text"
                  disabled={!canEdit}
                  value={rq.id}
                  onChange={(e) => {
                    const copy = [...rqs];
                    copy[idx] = { ...rq, id: e.target.value };
                    setRqs(copy);
                  }}
                  className="w-20 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5 text-xs font-mono"
                />
                <input
                  type="text"
                  disabled={!canEdit}
                  placeholder={t.protoRqPlaceholder}
                  value={rq.question}
                  onChange={(e) => {
                    const copy = [...rqs];
                    copy[idx] = { ...rq, question: e.target.value };
                    setRqs(copy);
                  }}
                  className="flex-1 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-1.5 text-xs"
                />
                {canEdit && (
                  <button
                    type="button"
                    onClick={() => setRqs(rqs.filter((_, i) => i !== idx))}
                    className="p-1.5 text-rose-500 hover:bg-rose-500/10 rounded cursor-pointer"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>

        {/* Inclusion & Exclusion Criteria */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-emerald-500">
                {t.protoInclusion}
              </h4>
              {canEdit && (
                <button
                  type="button"
                  onClick={() =>
                    setIncCriteria([
                      ...incCriteria,
                      { code: `CI-${incCriteria.length + 1}`, text: '' },
                    ])
                  }
                  className="inline-flex items-center gap-1 text-xs text-emerald-500 hover:underline cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" />
                  {t.add}
                </button>
              )}
            </div>
            {incCriteria.map((c, idx) => (
              <div key={idx} className="flex gap-2 items-center">
                <input
                  type="text"
                  disabled={!canEdit}
                  value={c.code}
                  onChange={(e) => {
                    const copy = [...incCriteria];
                    copy[idx] = { ...c, code: e.target.value };
                    setIncCriteria(copy);
                  }}
                  className="w-16 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2 py-1.5 text-xs font-mono"
                />
                <input
                  type="text"
                  disabled={!canEdit}
                  placeholder={t.protoCriterionPlaceholder}
                  value={c.text}
                  onChange={(e) => {
                    const copy = [...incCriteria];
                    copy[idx] = { ...c, text: e.target.value };
                    setIncCriteria(copy);
                  }}
                  className="flex-1 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5 text-xs"
                />
                {canEdit && (
                  <button
                    type="button"
                    onClick={() =>
                      setIncCriteria(incCriteria.filter((_, i) => i !== idx))
                    }
                    className="p-1 text-rose-500 cursor-pointer"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            ))}
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-rose-500">
                {t.protoExclusion}
              </h4>
              {canEdit && (
                <button
                  type="button"
                  onClick={() =>
                    setExcCriteria([
                      ...excCriteria,
                      { code: `CE-${excCriteria.length + 1}`, text: '' },
                    ])
                  }
                  className="inline-flex items-center gap-1 text-xs text-rose-500 hover:underline cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" />
                  {t.add}
                </button>
              )}
            </div>
            {excCriteria.map((c, idx) => (
              <div key={idx} className="flex gap-2 items-center">
                <input
                  type="text"
                  disabled={!canEdit}
                  value={c.code}
                  onChange={(e) => {
                    const copy = [...excCriteria];
                    copy[idx] = { ...c, code: e.target.value };
                    setExcCriteria(copy);
                  }}
                  className="w-16 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2 py-1.5 text-xs font-mono"
                />
                <input
                  type="text"
                  disabled={!canEdit}
                  placeholder={t.protoCriterionPlaceholder}
                  value={c.text}
                  onChange={(e) => {
                    const copy = [...excCriteria];
                    copy[idx] = { ...c, text: e.target.value };
                    setExcCriteria(copy);
                  }}
                  className="flex-1 rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2.5 py-1.5 text-xs"
                />
                {canEdit && (
                  <button
                    type="button"
                    onClick={() =>
                      setExcCriteria(excCriteria.filter((_, i) => i !== idx))
                    }
                    className="p-1 text-rose-500 cursor-pointer"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>

        {/* Catalogs: Reasons, Labels, Green/Red Keywords */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2">
          <div>
            <label className="block text-xs font-medium text-[var(--crivo-text-secondary)] mb-1">
              {t.protoReasons}
            </label>
            <input
              type="text"
              disabled={!canEdit}
              value={reasonsCsv}
              onChange={(e) => setReasonsCsv(e.target.value)}
              className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-[var(--crivo-text-secondary)] mb-1">
              {t.protoLabels}
            </label>
            <input
              type="text"
              disabled={!canEdit}
              value={labelsCsv}
              onChange={(e) => setLabelsCsv(e.target.value)}
              className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-emerald-500 mb-1">
              {t.protoKwInclude}
            </label>
            <input
              type="text"
              disabled={!canEdit}
              value={kwIncCsv}
              onChange={(e) => setKwIncCsv(e.target.value)}
              className="w-full rounded-lg border border-emerald-500/40 bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-rose-500 mb-1">
              {t.protoKwExclude}
            </label>
            <input
              type="text"
              disabled={!canEdit}
              value={kwExcCsv}
              onChange={(e) => setKwExcCsv(e.target.value)}
              className="w-full rounded-lg border border-rose-500/40 bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs"
            />
          </div>
        </div>
      </form>

      {/* Team & RBAC Management */}
      <div className="rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Users className="w-4 h-4 text-emerald-500" />
            <h3 className="font-semibold text-sm">{t.protoTeamTitle}</h3>
          </div>
        </div>

        {!canManageTeam && (
          <p className="text-xs text-[var(--crivo-text-tertiary)]">
            {t.protoNoTeamManageHint}
          </p>
        )}

        {canManageTeam && (
          <form onSubmit={handleInvite} className="flex flex-wrap gap-2">
            <input
              type="text"
              value={inviteId}
              onChange={(e) => setInviteId(e.target.value)}
              placeholder={t.protoAddMemberPlaceholder}
              className="flex-1 min-w-[200px] rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs"
            />
            <select
              value={inviteRole}
              onChange={(e) => setInviteRole(e.target.value as ReviewRole)}
              className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2 text-xs"
            >
              <option value="reviewer">Reviewer</option>
              <option value="collaborator">Collaborator</option>
              <option value="viewer">Viewer</option>
              {isOwner && (
                <>
                  <option value="review_admin">{t.protoRoleReviewAdmin}</option>
                  <option value="owner">Owner</option>
                </>
              )}
            </select>
            <button
              type="submit"
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-4 py-2 text-xs font-semibold cursor-pointer"
            >
              <UserPlus className="w-3.5 h-3.5" />
              {t.protoAddMemberBtn}
            </button>
          </form>
        )}

        <div className="divide-y divide-[var(--crivo-border)] rounded-lg border border-[var(--crivo-border)]">
          {review.members.map((m) => {
            const isTargetAdmin = m.role === 'owner' || m.role === 'review_admin';
            const canEditTargetMember =
              isOwner || (canManageTeam && !isTargetAdmin);
            return (
            <div
              key={m.user.id}
              className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 text-xs"
            >
              <div className="flex items-center gap-2.5">
                {m.user.is_system_agent && (
                  <Bot className="w-4 h-4 text-emerald-500 shrink-0" />
                )}
                <div>
                  <span className="font-semibold">{m.user.display_name}</span>
                  <span className="ml-2 font-mono text-[11px] text-[var(--crivo-text-tertiary)]">
                    @{m.user.username}
                  </span>
                </div>
              </div>

              <div className="flex items-center gap-2">
                {canEditTargetMember ? (
                  <>
                    <select
                      value={m.role}
                      onChange={(e) =>
                        void handleRoleChange(m.user.id, e.target.value as ReviewRole)
                      }
                      className="rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-2 py-1 text-xs"
                    >
                      {isOwner && (
                        <>
                          <option value="owner" disabled={m.user.is_system_agent}>
                            owner
                          </option>
                          <option value="review_admin" disabled={m.user.is_system_agent}>
                            review_admin
                          </option>
                        </>
                      )}
                      <option value="collaborator">collaborator</option>
                      <option value="reviewer">reviewer</option>
                      <option value="viewer">viewer</option>
                    </select>
                    {confirmRemoveUserId === m.user.id ? (
                      <div className="inline-flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => {
                            setConfirmRemoveUserId(null);
                            void handleRemoveMember(m.user.id);
                          }}
                          className="rounded bg-rose-600 hover:bg-rose-500 text-white px-2 py-1 text-[11px] font-semibold cursor-pointer"
                        >
                          {t.confirm}
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmRemoveUserId(null)}
                          className="rounded border border-[var(--crivo-border)] px-2 py-1 text-[11px] cursor-pointer"
                        >
                          {t.cancel}
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setConfirmRemoveUserId(m.user.id)}
                        title={t.delete}
                        aria-label={t.delete}
                        className="p-1.5 text-rose-500 hover:bg-rose-500/10 rounded cursor-pointer"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </>
                ) : (
                  <span
                    className="rounded bg-[var(--crivo-bg-tertiary)] px-2 py-0.5 font-mono"
                    title={canManageTeam && isTargetAdmin ? t.protoAdminHierarchyHint : undefined}
                  >
                    {m.role}
                  </span>
                )}
              </div>
            </div>
            );
          })}
        </div>

        {invitations.length > 0 && (
          <div className="space-y-2 pt-2">
            <h4 className="text-xs font-semibold uppercase tracking-wider text-[var(--crivo-text-tertiary)]">
              {t.protoPendingInvitations}
            </h4>
            <div className="divide-y divide-[var(--crivo-border)] rounded-lg border border-dashed border-[var(--crivo-border)]">
              {invitations.map((inv) => (
                <div
                  key={inv.id}
                  className="flex flex-wrap items-center justify-between gap-3 px-4 py-2 text-xs"
                >
                  <div className="flex items-center gap-2">
                    <Mail className="w-3.5 h-3.5 text-amber-400" />
                    <span className="font-medium">{inv.email}</span>
                    <span className="rounded bg-[var(--crivo-bg-tertiary)] px-2 py-0.5 font-mono text-[10px]">
                      {inv.role}
                    </span>
                  </div>
                  {isOwner && (
                    <button
                      type="button"
                      onClick={() => void handleRevokeInvitation(inv.id)}
                      className="text-rose-500 hover:underline text-[11px] font-medium cursor-pointer"
                    >
                      {t.protoRevokeInvite}
                    </button>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
