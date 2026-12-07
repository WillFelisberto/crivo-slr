import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  FileUp,
  RefreshCw,
  ScanText,
  Star,
  Trash2,
} from 'lucide-react';
import type { Dictionary } from '../i18n';
import { transport } from '../lib/transport';
import type { ArticleAttachmentInfo, AttachmentType } from '../types/crivo';

interface AttachmentsBarProps {
  t: Dictionary;
  reviewId: string;
  articleId: string;
  canEdit: boolean;
  selectedAttachmentId: string | null;
  onSelectAttachment: (attachmentId: string | null) => void;
  onAttachmentsChanged: () => void | Promise<void>;
}

export const AttachmentsBar: React.FC<AttachmentsBarProps> = ({
  t,
  reviewId,
  articleId,
  canEdit,
  selectedAttachmentId,
  onSelectAttachment,
  onAttachmentsChanged,
}) => {
  const [attachments, setAttachments] = useState<ArticleAttachmentInfo[]>([]);
  const [newType, setNewType] = useState<AttachmentType>('supplement');
  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const addInputRef = useRef<HTMLInputElement | null>(null);
  const replaceInputRef = useRef<HTMLInputElement | null>(null);
  const [replaceTargetId, setReplaceTargetId] = useState<string | null>(null);

  const selectedAttachmentIdRef = useRef<string | null>(selectedAttachmentId);
  selectedAttachmentIdRef.current = selectedAttachmentId;

  const loadAttachments = useCallback(async () => {
    try {
      const list = await transport.listArticleAttachments(reviewId, articleId, false);
      setAttachments(list);
      const curSel = selectedAttachmentIdRef.current;
      if (list.length > 0 && (!curSel || !list.some((a) => a.id === curSel))) {
        const primary = list.find((a) => a.is_primary) ?? list[0];
        onSelectAttachment(primary.id);
      } else if (list.length === 0) {
        onSelectAttachment(null);
      }
    } catch (err) {
      setAttachments([]);
      setErrorMsg(err instanceof Error ? err.message : 'Failed to load attachments.');
    }
  }, [reviewId, articleId, onSelectAttachment]);

  useEffect(() => {
    setStatusMsg(null);
    setErrorMsg(null);
    void loadAttachments();
  }, [loadAttachments]);

  const activeAtt =
    attachments.find((a) => a.id === selectedAttachmentId) ??
    attachments.find((a) => a.is_primary) ??
    attachments[0] ??
    null;

  const handleAddAttachment = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const created = await transport.addArticleAttachment(
        reviewId,
        articleId,
        file,
        newType,
        attachments.length === 0
      );
      await loadAttachments();
      onSelectAttachment(created.id);
      await onAttachmentsChanged();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Upload failed.');
    } finally {
      setBusy(false);
      if (addInputRef.current) addInputRef.current.value = '';
    }
  };

  const handleReplaceAttachment = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !replaceTargetId) return;
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const updated = await transport.replaceArticleAttachment(
        reviewId,
        articleId,
        replaceTargetId,
        file
      );
      await loadAttachments();
      onSelectAttachment(updated.id);
      await onAttachmentsChanged();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Replace failed.');
    } finally {
      setBusy(false);
      setReplaceTargetId(null);
      if (replaceInputRef.current) replaceInputRef.current.value = '';
    }
  };

  const handleSetPrimary = async (attId: string) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      await transport.setPrimaryAttachment(reviewId, articleId, attId);
      await loadAttachments();
      onSelectAttachment(attId);
      await onAttachmentsChanged();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to set primary.');
    } finally {
      setBusy(false);
    }
  };

  const handleRemoveAttachment = async (attId: string) => {
    if (!window.confirm(t.pdfRemoveConfirm)) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      await transport.removeArticleAttachment(reviewId, articleId, attId);
      await loadAttachments();
      await onAttachmentsChanged();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Remove failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleRunOcr = async (attId: string) => {
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await transport.runAttachmentOcr(reviewId, articleId, attId);
      await loadAttachments();
      await onAttachmentsChanged();
      if (res.success) {
        setStatusMsg(`OCR OK (${res.chars_extracted} chars, ${res.ocr_provider})`);
      } else {
        setErrorMsg(
          `OCR failed (${res.error}). Original PDF hash & readability preserved.`
        );
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'OCR error.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="rounded-lg border border-[var(--crivo-border)] bg-[var(--crivo-bg-secondary)] p-2 space-y-1.5 text-[11px]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-semibold text-[var(--crivo-text-secondary)]">
          {t.pdfAttachmentsTitle} ({attachments.length})
        </span>
        {canEdit && (
          <div className="flex items-center gap-1.5">
            <select
              value={newType}
              onChange={(e) => setNewType(e.target.value as AttachmentType)}
              className="rounded border border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)] px-1.5 py-0.5 text-[10px]"
            >
              <option value="published">published</option>
              <option value="preprint">preprint</option>
              <option value="supplement">supplement</option>
              <option value="correction">correction</option>
              <option value="other">other</option>
            </select>
            <input
              ref={addInputRef}
              type="file"
              accept="application/pdf,.pdf"
              onChange={(e) => void handleAddAttachment(e)}
              className="hidden"
            />
            <input
              ref={replaceInputRef}
              type="file"
              accept="application/pdf,.pdf"
              onChange={(e) => void handleReplaceAttachment(e)}
              className="hidden"
            />
            <button
              type="button"
              disabled={busy}
              onClick={() => addInputRef.current?.click()}
              className="inline-flex items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/10 text-emerald-500 px-2 py-0.5 text-[10px] font-semibold hover:bg-emerald-500/20 cursor-pointer"
            >
              <FileUp className="w-3 h-3" />
              {t.pdfAddAttachment}
            </button>
          </div>
        )}
      </div>

      {attachments.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {attachments.map((att) => {
            const isSelected = activeAtt?.id === att.id;
            return (
              <div
                key={att.id}
                className={`inline-flex items-center gap-1.5 rounded border px-2 py-1 ${
                  isSelected
                    ? 'border-emerald-500 bg-emerald-500/10'
                    : 'border-[var(--crivo-border)] bg-[var(--crivo-bg-primary)]'
                }`}
              >
                <button
                  type="button"
                  onClick={() => onSelectAttachment(att.id)}
                  className="text-left font-medium hover:underline max-w-[140px] truncate cursor-pointer"
                  title={`${att.original_filename} (SHA-256: ${att.sha256.slice(0, 12)}...)`}
                >
                  {att.original_filename}
                </button>
                <span className="rounded bg-[var(--crivo-bg-tertiary)] px-1 text-[9px] font-mono">
                  {att.attachment_type} v{att.version}
                </span>
                {att.is_primary && (
                  <span className="rounded bg-amber-500/15 text-amber-500 px-1 text-[9px] font-semibold">
                    ★ {t.pdfPrimaryBadge}
                  </span>
                )}
                {att.pipeline_status === 'ocr_pending' && !att.ocr_applied && (
                  <span className="rounded bg-amber-500/15 text-amber-500 px-1 text-[9px] font-semibold">
                    {t.pdfOcrPendingBadge}
                  </span>
                )}
                {att.ocr_applied && (
                  <span className="rounded bg-sky-500/15 text-sky-500 px-1 text-[9px] font-semibold">
                    {t.pdfOcrLayerBadge}
                  </span>
                )}
                {canEdit && !att.is_primary && (
                  <button
                    type="button"
                    disabled={busy}
                    title={t.pdfSetPrimary}
                    onClick={() => void handleSetPrimary(att.id)}
                    className="text-[var(--crivo-text-tertiary)] hover:text-amber-500 cursor-pointer"
                  >
                    <Star className="w-3 h-3" />
                  </button>
                )}
                {canEdit && (
                  <button
                    type="button"
                    disabled={busy}
                    title={t.pdfRunOcrBtn}
                    onClick={() => void handleRunOcr(att.id)}
                    className="text-[var(--crivo-text-tertiary)] hover:text-sky-500 cursor-pointer"
                  >
                    <ScanText className="w-3 h-3" />
                  </button>
                )}
                {canEdit && (
                  <button
                    type="button"
                    disabled={busy}
                    title={t.pdfReplaceBtn}
                    onClick={() => {
                      setReplaceTargetId(att.id);
                      replaceInputRef.current?.click();
                    }}
                    className="text-[var(--crivo-text-tertiary)] hover:text-emerald-500 cursor-pointer"
                  >
                    <RefreshCw className="w-3 h-3" />
                  </button>
                )}
                {canEdit && (
                  <button
                    type="button"
                    disabled={busy}
                    title={t.pdfRemoveBtn}
                    onClick={() => void handleRemoveAttachment(att.id)}
                    className="text-[var(--crivo-text-tertiary)] hover:text-rose-500 cursor-pointer"
                  >
                    <Trash2 className="w-3 h-3" />
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}

      {statusMsg && (
        <div className="text-[10px] text-emerald-500">{statusMsg}</div>
      )}
      {errorMsg && (
        <div className="text-[10px] text-rose-500">{errorMsg}</div>
      )}
    </div>
  );
};
