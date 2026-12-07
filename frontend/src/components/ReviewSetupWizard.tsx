import React, { useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, ChevronLeft, ChevronRight, Sparkles, X } from 'lucide-react';
import type { Dictionary, Locale } from '../i18n';
import { transport } from '../lib/transport';
import type { ProtocolFramework, ReviewDetail } from '../types/crivo';

export const WIZARD_DRAFT_STORAGE_KEY = 'crivo_review_setup_wizard_draft_v1';

export interface WizardDraft {
  step: number;
  templateType: 'slr' | 'scoping' | 'kitchenham' | 'general';
  title: string;
  domain: string;
  description: string;
  framework: ProtocolFramework;
  researchQuestions: string;
  inclusionCriteria: string;
  exclusionCriteria: string;
  conflictMethod: 'consensus' | 'majority';
  quorum: number;
  blindMode: boolean;
  attachAgent: boolean;
  invitees: string;
}

export const INITIAL_WIZARD_DRAFT: WizardDraft = {
  step: 0,
  templateType: 'slr',
  title: '',
  domain: '',
  description: '',
  framework: 'PICO',
  researchQuestions: '',
  inclusionCriteria: '',
  exclusionCriteria: '',
  conflictMethod: 'consensus',
  quorum: 2,
  blindMode: true,
  attachAgent: true,
  invitees: '',
};

const TEMPLATE_PRESETS: Record<
  WizardDraft['templateType'],
  { labelPt: string; labelEn: string; framework: ProtocolFramework; hintPt: string; hintEn: string }
> = {
  slr: {
    labelPt: 'Revisão Sistemática (RSL / PRISMA)',
    labelEn: 'Systematic Review (SLR / PRISMA)',
    framework: 'PICO',
    hintPt: 'Estrutura PICO com foco em síntese de evidências primárias.',
    hintEn: 'PICO structure focused on primary evidence synthesis.',
  },
  scoping: {
    labelPt: 'Revisão de Escopo (Scoping)',
    labelEn: 'Scoping Review (PCC / SPIDER)',
    framework: 'SPIDER',
    hintPt: 'Mapeamento amplo de conceitos e lacunas de pesquisa.',
    hintEn: 'Broad mapping of concepts and research gaps.',
  },
  kitchenham: {
    labelPt: 'Engenharia de Software (Kitchenham)',
    labelEn: 'Software Engineering (Kitchenham)',
    framework: 'PICOC',
    hintPt: 'PICOC com dimensão Contexto para estudos empíricos em ES.',
    hintEn: 'PICOC with Context dimension for empirical SE studies.',
  },
  general: {
    labelPt: 'Protocolo Geral / Livre',
    labelEn: 'General / Free Protocol',
    framework: 'FREE',
    hintPt: 'Critérios livres sem imposição de framework.',
    hintEn: 'Free-form criteria without rigid framework constraints.',
  },
};

export function loadWizardDraft(): WizardDraft | null {
  try {
    const raw = window.localStorage.getItem(WIZARD_DRAFT_STORAGE_KEY);
    if (!raw) return null;
    return { ...INITIAL_WIZARD_DRAFT, ...(JSON.parse(raw) as Partial<WizardDraft>) };
  } catch {
    return null;
  }
}

export function saveWizardDraft(draft: WizardDraft): void {
  try {
    window.localStorage.setItem(WIZARD_DRAFT_STORAGE_KEY, JSON.stringify(draft));
  } catch {
    // Isolated MCP iframe fallback
  }
}

export function clearWizardDraft(): void {
  try {
    window.localStorage.removeItem(WIZARD_DRAFT_STORAGE_KEY);
  } catch {
    // ignore
  }
}

interface ReviewSetupWizardProps {
  t: Dictionary;
  locale: Locale;
  initialDraft?: WizardDraft | null;
  onClose: () => void;
  onCreated: (review: ReviewDetail) => Promise<void>;
}

export const ReviewSetupWizard: React.FC<ReviewSetupWizardProps> = ({
  t,
  locale,
  initialDraft,
  onClose,
  onCreated,
}) => {
  const [draft, setDraft] = useState<WizardDraft>(initialDraft || INITIAL_WIZARD_DRAFT);
  const [importFile, setImportFile] = useState<File | null>(null);
  const [importSource, setImportSource] = useState('PubMed');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const isUntouched =
      draft.step === 0 &&
      !draft.title.trim() &&
      !draft.domain.trim() &&
      !draft.description.trim() &&
      !draft.researchQuestions.trim() &&
      !draft.inclusionCriteria.trim() &&
      !draft.exclusionCriteria.trim() &&
      !draft.invitees.trim();
    if (!isUntouched) {
      saveWizardDraft(draft);
    }
  }, [draft]);

  const steps =
    locale === 'pt-BR'
      ? ['1. Revisão & Template', '2. Protocolo & Critérios', '3. Governança & Equipe', '4. Importação (Opcional)', '5. Checklist Final']
      : ['1. Review & Template', '2. Protocol & Criteria', '3. Governance & Team', '4. Import (Optional)', '5. Final Checklist'];

  const incList = draft.inclusionCriteria
    .split('\n')
    .map((s) => s.trim())
    .filter(Boolean);
  const excList = draft.exclusionCriteria
    .split('\n')
    .map((s) => s.trim())
    .filter(Boolean);
  const rqList = draft.researchQuestions
    .split('\n')
    .map((s) => s.trim())
    .filter(Boolean);
  const inviteeList = draft.invitees
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean);

  const hasCriteria = incList.length > 0 || excList.length > 0;
  const hasMultipleReviewers =
    1 + (draft.attachAgent ? 1 : 0) + inviteeList.length >= Math.max(2, draft.quorum);

  const handleCreate = async () => {
    if (!draft.title.trim()) {
      setError(locale === 'pt-BR' ? 'Informe o título da revisão.' : 'Review title is required.');
      setDraft((d) => ({ ...d, step: 0 }));
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const desc = draft.domain.trim()
        ? `[${draft.domain.trim()}] ${draft.description.trim()}`.trim()
        : draft.description.trim();

      const created = await transport.createReview({
        title: draft.title.trim(),
        description: desc,
        framework: draft.framework,
        blind_mode: draft.blindMode,
        required_reviewers: draft.quorum,
        conflict_resolution_method: draft.conflictMethod,
        attach_agent: draft.attachAgent,
      });

      if (rqList.length > 0 || incList.length > 0 || excList.length > 0) {
        await transport.updateProtocol(created.id, {
          research_questions: rqList.map((q, i) => ({ id: `RQ-${i + 1}`, question: q })),
          inclusion_criteria: incList.map((txt, i) => ({ code: `CI-${i + 1}`, text: txt })),
          exclusion_criteria: excList.map((txt, i) => ({ code: `CE-${i + 1}`, text: txt })),
        });
      }

      const inviteWarnings: string[] = [];
      for (const ident of inviteeList) {
        try {
          await transport.inviteMember(created.id, ident, 'reviewer', locale);
        } catch (err) {
          inviteWarnings.push(
            `${ident}: ${err instanceof Error ? err.message : String(err)}`
          );
        }
      }
      if (inviteWarnings.length > 0) {
        setError(inviteWarnings.join(' | '));
      }

      if (importFile) {
        await transport.importReferenceFile(
          created.id,
          importFile,
          importSource.trim() || 'Initial Import',
          '',
          true
        );
      }

      clearWizardDraft();
      const refreshed = await transport.getReview(created.id);
      await onCreated(refreshed);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="review-wizard-title"
    >
      <div className="w-full max-w-2xl max-h-[92vh] overflow-y-auto rounded-xl border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-6 space-y-5 shadow-2xl">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-emerald-500" />
            <h3 id="review-wizard-title" className="text-base font-bold">
              {t.wizardTitle}
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t.close}
            className="p-1 rounded hover:bg-[var(--crivo-bg-tertiary)] cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Setup steps">
          {steps.map((label, idx) => (
            <button
              key={label}
              type="button"
              role="tab"
              aria-selected={draft.step === idx}
              onClick={() => setDraft((d) => ({ ...d, step: idx }))}
              className={`px-2.5 py-1 rounded-md text-[11px] font-semibold border cursor-pointer ${
                draft.step === idx
                  ? 'border-emerald-500 bg-emerald-500/15 text-emerald-500'
                  : 'border-[var(--crivo-border)] text-[var(--crivo-text-secondary)]'
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {error && (
          <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-500">
            {error}
          </div>
        )}

        {draft.step === 0 && (
          <div className="space-y-3 text-xs">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {(Object.keys(TEMPLATE_PRESETS) as Array<WizardDraft['templateType']>).map((key) => {
                const preset = TEMPLATE_PRESETS[key];
                const active = draft.templateType === key;
                return (
                  <button
                    key={key}
                    type="button"
                    onClick={() =>
                      setDraft((d) => ({
                        ...d,
                        templateType: key,
                        framework: preset.framework,
                      }))
                    }
                    className={`text-left rounded-lg border p-3 cursor-pointer ${
                      active
                        ? 'border-emerald-500 bg-emerald-500/10'
                        : 'border-[var(--crivo-border)] hover:border-emerald-500/50'
                    }`}
                  >
                    <div className="font-semibold">
                      {locale === 'pt-BR' ? preset.labelPt : preset.labelEn}
                    </div>
                    <div className="text-[11px] text-[var(--crivo-text-secondary)] mt-0.5">
                      {locale === 'pt-BR' ? preset.hintPt : preset.hintEn}
                    </div>
                  </button>
                );
              })}
            </div>
            <div>
              <label className="block font-medium mb-1">{t.createFieldTitle} *</label>
              <input
                type="text"
                value={draft.title}
                onChange={(e) => setDraft((d) => ({ ...d, title: e.target.value }))}
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2"
              />
            </div>
            <div>
              <label className="block font-medium mb-1">
                {locale === 'pt-BR' ? 'Domínio / Área' : 'Domain / Field'}
              </label>
              <input
                type="text"
                value={draft.domain}
                onChange={(e) => setDraft((d) => ({ ...d, domain: e.target.value }))}
                placeholder="Ex: Health Informatics, Software Engineering..."
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2"
              />
            </div>
            <div>
              <label className="block font-medium mb-1">{t.createFieldDesc}</label>
              <textarea
                rows={2}
                value={draft.description}
                onChange={(e) => setDraft((d) => ({ ...d, description: e.target.value }))}
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2"
              />
            </div>
          </div>
        )}

        {draft.step === 1 && (
          <div className="space-y-3 text-xs">
            <div>
              <label className="block font-medium mb-1">{t.createFieldFramework}</label>
              <select
                value={draft.framework}
                onChange={(e) =>
                  setDraft((d) => ({ ...d, framework: e.target.value as ProtocolFramework }))
                }
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2"
              >
                <option value="PICO">PICO</option>
                <option value="PICOC">PICOC (Kitchenham)</option>
                <option value="PECO">PECO</option>
                <option value="SPIDER">SPIDER</option>
                <option value="FREE">FREE</option>
              </select>
            </div>
            <div>
              <label className="block font-medium mb-1">
                {t.protoRqs} ({locale === 'pt-BR' ? '1 por linha' : '1 per line'})
              </label>
              <textarea
                rows={2}
                value={draft.researchQuestions}
                onChange={(e) => setDraft((d) => ({ ...d, researchQuestions: e.target.value }))}
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2"
              />
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block font-medium mb-1">
                  {t.protoInclusion} ({locale === 'pt-BR' ? '1 por linha' : '1 per line'})
                </label>
                <textarea
                  rows={3}
                  value={draft.inclusionCriteria}
                  onChange={(e) => setDraft((d) => ({ ...d, inclusionCriteria: e.target.value }))}
                  className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2"
                />
              </div>
              <div>
                <label className="block font-medium mb-1">
                  {t.protoExclusion} ({locale === 'pt-BR' ? '1 por linha' : '1 per line'})
                </label>
                <textarea
                  rows={3}
                  value={draft.exclusionCriteria}
                  onChange={(e) => setDraft((d) => ({ ...d, exclusionCriteria: e.target.value }))}
                  className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2"
                />
              </div>
            </div>
          </div>
        )}

        {draft.step === 2 && (
          <div className="space-y-3 text-xs">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block font-medium mb-1">
                  {locale === 'pt-BR' ? 'Método de decisão' : 'Decision method'}
                </label>
                <select
                  value={draft.conflictMethod}
                  onChange={(e) =>
                    setDraft((d) => ({
                      ...d,
                      conflictMethod: e.target.value as 'consensus' | 'majority',
                    }))
                  }
                  className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2"
                >
                  <option value="consensus">Consensus</option>
                  <option value="majority">Majority</option>
                </select>
              </div>
              <div>
                <label className="block font-medium mb-1">{t.createFieldQuorum}</label>
                <input
                  type="number"
                  min={1}
                  max={10}
                  value={draft.quorum}
                  onChange={(e) => setDraft((d) => ({ ...d, quorum: Number(e.target.value) || 2 }))}
                  className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2"
                />
              </div>
            </div>
            <label className="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={draft.blindMode}
                onChange={(e) => setDraft((d) => ({ ...d, blindMode: e.target.checked }))}
              />
              <span>{t.createFieldBlind}</span>
            </label>
            <label className="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={draft.attachAgent}
                onChange={(e) => setDraft((d) => ({ ...d, attachAgent: e.target.checked }))}
              />
              <span>{t.createFieldAgent}</span>
            </label>
            <div>
              <label className="block font-medium mb-1">
                {locale === 'pt-BR'
                  ? 'Convidar revisores (usernames/e-mails separados por vírgula — opcional)'
                  : 'Invite reviewers (comma-separated usernames/emails — optional)'}
              </label>
              <input
                type="text"
                value={draft.invitees}
                onChange={(e) => setDraft((d) => ({ ...d, invitees: e.target.value }))}
                className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2"
              />
            </div>
          </div>
        )}

        {draft.step === 3 && (
          <div className="space-y-3 text-xs">
            <p className="text-[var(--crivo-text-secondary)]">
              {locale === 'pt-BR'
                ? 'Opcional: importe um lote inicial (.ris, .bib, .enw, .nbib, .csv) ou pule esta etapa para importar depois.'
                : 'Optional: upload an initial batch (.ris, .bib, .enw, .nbib, .csv) or skip to import later.'}
            </p>
            <input
              type="text"
              value={importSource}
              onChange={(e) => setImportSource(e.target.value)}
              placeholder={t.impSourceLabel}
              className="w-full rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-3 py-2"
            />
            <input
              type="file"
              accept=".ris,.bib,.enw,.nbib,.csv,.tsv,.xml"
              onChange={(e) => setImportFile(e.target.files?.[0] || null)}
              className="block w-full text-xs"
            />
          </div>
        )}

        {draft.step === 4 && (
          <div className="space-y-3 text-xs">
            <div className="font-semibold text-sm">{t.wizardReadinessTitle}</div>
            <div className="space-y-1.5 rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] p-3">
              {[
                [hasCriteria, locale === 'pt-BR' ? `Critérios definidos (${incList.length} CI / ${excList.length} CE)` : `Criteria defined (${incList.length} CI / ${excList.length} CE)`],
                [true, `${draft.conflictMethod} • quorum=${draft.quorum}`],
                [hasMultipleReviewers, locale === 'pt-BR' ? 'Revisores em pares configurados' : 'Peer reviewers configured'],
                [draft.blindMode, `True Blind Mode: ${draft.blindMode ? 'ON' : 'OFF'}`],
                [Boolean(importFile), importFile ? importFile.name : (locale === 'pt-BR' ? 'Importação pendente (pode fazer depois)' : 'Import pending (can be done later)')],
              ].map(([ok, label], i) => (
                <div key={i} className="flex items-center gap-2">
                  {ok ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" />
                  ) : (
                    <AlertTriangle className="w-4 h-4 text-amber-500 shrink-0" />
                  )}
                  <span>{String(label)}</span>
                </div>
              ))}
            </div>
            {(!hasCriteria || !importFile) && (
              <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-amber-600 dark:text-amber-300">
                {locale === 'pt-BR'
                  ? 'Alerta metodológico: defina critérios de inclusão/exclusão e execute deduplicação antes de iniciar a triagem em massa.'
                  : 'Methodological alert: define inclusion/exclusion criteria and run deduplication before bulk screening.'}
              </div>
            )}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--crivo-border)] pt-4 text-xs">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 hover:border-emerald-500 cursor-pointer"
          >
            {t.wizardSaveExit}
          </button>
          <div className="flex items-center gap-2">
            {draft.step > 0 && (
              <button
                type="button"
                onClick={() => setDraft((d) => ({ ...d, step: Math.max(0, d.step - 1) }))}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 cursor-pointer"
              >
                <ChevronLeft className="w-3.5 h-3.5" />
                {t.wizardBack}
              </button>
            )}
            {draft.step < steps.length - 1 ? (
              <>
                {draft.step >= 1 && draft.step <= 3 && (
                  <button
                    type="button"
                    onClick={() => setDraft((d) => ({ ...d, step: Math.min(steps.length - 1, d.step + 1) }))}
                    className="rounded-lg border border-[var(--crivo-border)] px-3 py-1.5 text-[var(--crivo-text-secondary)] cursor-pointer"
                  >
                    {t.wizardSkip}
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setDraft((d) => ({ ...d, step: Math.min(steps.length - 1, d.step + 1) }))}
                  className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white px-4 py-1.5 font-semibold cursor-pointer"
                >
                  {t.wizardNext}
                  <ChevronRight className="w-3.5 h-3.5" />
                </button>
              </>
            ) : (
              <button
                type="button"
                disabled={submitting}
                onClick={() => void handleCreate()}
                className="rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white px-4 py-1.5 font-semibold cursor-pointer"
              >
                {t.wizardFinish}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
