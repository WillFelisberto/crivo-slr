"""Responsive HTML + Plain-Text Transactional Email Templates & SMTP/Outbox Mailer."""

from __future__ import annotations

from dataclasses import dataclass
from email.message import EmailMessage
import html
import json
from pathlib import Path
import smtplib
from typing import Callable, Literal
from urllib.parse import quote as url_quote

from crivo.config import CrivoSettings
from crivo.db import utc_now_iso


@dataclass(frozen=True, slots=True)
class RenderedEmail:
    subject: str
    html_body: str
    text_body: str


def _wrap_crivo_email_layout(
    *,
    lang: str,
    preheader: str,
    badge_text: str,
    heading: str,
    intro: str,
    details_html: str,
    cta_label: str,
    cta_url: str,
    footnote: str,
) -> str:
    safe_pre = html.escape(preheader)
    safe_badge = html.escape(badge_text)
    safe_heading = html.escape(heading)
    safe_intro = html.escape(intro)
    safe_cta = html.escape(cta_label)
    safe_url = html.escape(cta_url, quote=True)
    safe_foot = html.escape(footnote)

    return f"""<!doctype html>
<html lang="{lang}">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>{safe_heading}</title>
  </head>
  <body style="margin:0;padding:0;background-color:#0b1120;font-family:'Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#e2e8f0;">
    <div style="display:none;max-height:0;overflow:hidden;opacity:0;">{safe_pre}</div>
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#0b1120;padding:32px 16px;">
      <tr>
        <td align="center">
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;background-color:#111827;border:1px solid #1e293b;border-radius:16px;overflow:hidden;box-shadow:0 20px 45px rgba(0,0,0,0.45);">
            <!-- Top Accent Bar -->
            <tr>
              <td style="height:4px;background:linear-gradient(90deg,#10b981,#34d399,#059669);"></td>
            </tr>
            <!-- Brand Header -->
            <tr>
              <td style="padding:28px 32px 16px;">
                <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                  <tr>
                    <td>
                      <span style="display:inline-block;padding:6px 12px;border-radius:10px;background-color:rgba(16,185,129,0.14);border:1px solid rgba(16,185,129,0.35);color:#34d399;font-size:14px;font-weight:700;letter-spacing:-0.01em;">
                        Crivo SLR
                      </span>
                    </td>
                    <td align="right">
                      <span style="display:inline-block;padding:4px 10px;border-radius:999px;background-color:#1e293b;color:#94a3b8;font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:0.04em;">
                        {safe_badge}
                      </span>
                    </td>
                  </tr>
                </table>
              </td>
            </tr>
            <!-- Main Content -->
            <tr>
              <td style="padding:8px 32px 28px;">
                <h1 style="margin:0 0 12px;font-size:22px;line-height:1.3;font-weight:700;color:#f8fafc;">
                  {safe_heading}
                </h1>
                <p style="margin:0 0 20px;font-size:14px;line-height:1.6;color:#cbd5e1;">
                  {safe_intro}
                </p>
                {details_html}
                <table role="presentation" cellspacing="0" cellpadding="0" style="margin:24px 0 20px;">
                  <tr>
                    <td align="center" style="border-radius:10px;background-color:#10b981;">
                      <a href="{safe_url}" target="_blank" rel="noopener noreferrer"
                         style="display:inline-block;padding:13px 26px;font-size:14px;font-weight:700;color:#ffffff;text-decoration:none;border-radius:10px;">
                        {safe_cta}
                      </a>
                    </td>
                  </tr>
                </table>
                <p style="margin:0;font-size:12px;line-height:1.5;color:#64748b;word-break:break-all;">
                  {safe_foot}<br />
                  <a href="{safe_url}" style="color:#34d399;text-decoration:underline;">{safe_url}</a>
                </p>
              </td>
            </tr>
            <!-- Footer -->
            <tr>
              <td style="padding:16px 32px;background-color:#0f172a;border-top:1px solid #1e293b;font-size:11px;color:#64748b;">
                Crivo SLR — Open-Source Systematic Literature Review Platform (MIT License)
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>"""


def render_verification_email(
    *,
    display_name: str,
    verify_url: str,
    locale: Literal["pt-BR", "en"] = "pt-BR",
) -> RenderedEmail:
    """Render a responsive bilingual verification email."""
    safe_name = html.escape(display_name)
    if locale == "en":
        subject = "Confirm your Crivo SLR email address"
        heading = f"Welcome to Crivo, {display_name}!"
        intro = "Confirm your email address below to activate full team notifications and secure your researcher account."
        cta = "Confirm Email Address"
        foot = "If the button does not work, copy and paste this link into your browser:"
        badge = "Account Verification"
        details_html = (
            '<div style="padding:12px 16px;border-radius:10px;background-color:#0f172a;border:1px solid #1e293b;font-size:13px;color:#94a3b8;">'
            f'Account holder: <strong style="color:#f8fafc;">{safe_name}</strong> • Link expires in 48 hours.'
            "</div>"
        )
        text_body = (
            f"Welcome to Crivo SLR, {display_name}!\n\n"
            f"Confirm your email address using the link below (expires in 48h):\n{verify_url}\n"
        )
    else:
        subject = "Confirme seu e-mail no Crivo SLR"
        heading = f"Bem-vindo(a) ao Crivo, {display_name}!"
        intro = "Confirme seu endereço de e-mail abaixo para ativar notificações de equipe e proteger sua conta de pesquisador."
        cta = "Confirmar Meu E-mail"
        foot = "Se o botão não abrir, copie e cole este link no navegador:"
        badge = "Verificação de Conta"
        details_html = (
            '<div style="padding:12px 16px;border-radius:10px;background-color:#0f172a;border:1px solid #1e293b;font-size:13px;color:#94a3b8;">'
            f'Pesquisador(a): <strong style="color:#f8fafc;">{safe_name}</strong> • O link expira em 48 horas.'
            "</div>"
        )
        text_body = (
            f"Bem-vindo(a) ao Crivo SLR, {display_name}!\n\n"
            f"Confirme seu e-mail pelo link abaixo (expira em 48h):\n{verify_url}\n"
        )

    html_body = _wrap_crivo_email_layout(
        lang=locale,
        preheader=subject,
        badge_text=badge,
        heading=heading,
        intro=intro,
        details_html=details_html,
        cta_label=cta,
        cta_url=verify_url,
        footnote=foot,
    )
    return RenderedEmail(subject=subject, html_body=html_body, text_body=text_body)


def render_review_invitation_email(
    *,
    inviter_name: str,
    review_title: str,
    role: str,
    invite_url: str,
    locale: Literal["pt-BR", "en"] = "pt-BR",
) -> RenderedEmail:
    """Render a responsive bilingual review team invitation email."""
    safe_inviter = html.escape(inviter_name)
    safe_title = html.escape(review_title)
    safe_role = html.escape(role.upper())

    if locale == "en":
        subject = f"Invitation to collaborate on '{review_title}' — Crivo SLR"
        heading = "You have been invited to a Systematic Review"
        intro = f"{inviter_name} invited you to collaborate on a systematic review in Crivo SLR."
        cta = "Accept Invitation & Open Review"
        foot = "Or paste this invitation link into your browser:"
        badge = "Team Invitation"
        details_html = (
            '<div style="padding:14px 16px;border-radius:10px;background-color:#0f172a;border:1px solid #1e293b;font-size:13px;line-height:1.6;color:#cbd5e1;">'
            f'<div><strong>Review:</strong> {safe_title}</div>'
            f'<div><strong>Invited by:</strong> {safe_inviter}</div>'
            f'<div><strong>Assigned Role:</strong> <span style="color:#34d399;font-weight:700;">{safe_role}</span></div>'
            "</div>"
        )
        text_body = (
            f"{inviter_name} invited you to '{review_title}' as {role}.\n\n"
            f"Accept your invitation:\n{invite_url}\n"
        )
    else:
        subject = f"Convite para revisar '{review_title}' — Crivo SLR"
        heading = "Você recebeu um convite para Revisão Sistemática"
        intro = f"{inviter_name} convidou você para colaborar em uma revisão sistemática no Crivo SLR."
        cta = "Aceitar Convite e Entrar"
        foot = "Ou copie e cole este link de convite no navegador:"
        badge = "Convite de Equipe"
        details_html = (
            '<div style="padding:14px 16px;border-radius:10px;background-color:#0f172a;border:1px solid #1e293b;font-size:13px;line-height:1.6;color:#cbd5e1;">'
            f'<div><strong>Revisão:</strong> {safe_title}</div>'
            f'<div><strong>Convidado por:</strong> {safe_inviter}</div>'
            f'<div><strong>Papel atribuído:</strong> <span style="color:#34d399;font-weight:700;">{safe_role}</span></div>'
            "</div>"
        )
        text_body = (
            f"{inviter_name} convidou você para '{review_title}' com papel '{role}'.\n\n"
            f"Aceite o convite pelo link:\n{invite_url}\n"
        )

    html_body = _wrap_crivo_email_layout(
        lang=locale,
        preheader=subject,
        badge_text=badge,
        heading=heading,
        intro=intro,
        details_html=details_html,
        cta_label=cta,
        cta_url=invite_url,
        footnote=foot,
    )
    return RenderedEmail(subject=subject, html_body=html_body, text_body=text_body)


def render_password_reset_email(
    *,
    display_name: str,
    reset_url: str,
    locale: Locale = "pt-BR",
) -> RenderedEmail:
    """Render bilingual HTML + plain-text email for password recovery."""
    safe_name = html.escape(display_name)
    safe_url = html.escape(reset_url, quote=True)
    if locale == "en":
        subject = "Crivo SLR — Password reset instructions"
        html_body = (
            f"<p>Hello {safe_name},</p>"
            f"<p>Use the single-use link below to reset your password (expires in 30 minutes):</p>"
            f'<p><a href="{safe_url}">Reset Password</a></p>'
            f"<p>If you did not request this, you can safely ignore this message.</p>"
        )
        text_body = (
            f"Hello {display_name},\n\n"
            f"Reset your password (expires in 30 minutes): {reset_url}\n"
        )
    else:
        subject = "Crivo SLR — Redefinição de senha"
        html_body = (
            f"<p>Olá {safe_name},</p>"
            f"<p>Use o link de uso único abaixo para redefinir sua senha (expira em 30 minutos):</p>"
            f'<p><a href="{safe_url}">Redefinir senha</a></p>'
            f"<p>Se você não solicitou, ignore esta mensagem.</p>"
        )
        text_body = (
            f"Olá {display_name},\n\n"
            f"Redefina sua senha (expira em 30 minutos): {reset_url}\n"
        )
    return RenderedEmail(subject=subject, html_body=html_body, text_body=text_body)


class EmailService:
    """Delivers transactional HTML emails via SMTP or writes dev previews to `data/outbox/`."""

    def __init__(
        self,
        settings: CrivoSettings,
        *,
        custom_sender: Callable[[str, RenderedEmail], None] | None = None,
    ) -> None:
        self.settings = settings
        self.custom_sender = custom_sender
        self.outbox_dir = (settings.data_dir / "outbox").resolve()

    def build_verify_url(self, raw_token: str) -> str:
        return f"{self.settings.app_base_url}/?verify_token={url_quote(raw_token)}"

    def build_reset_url(self, raw_token: str) -> str:
        return f"{self.settings.app_base_url}/?reset_token={url_quote(raw_token)}"

    def build_invite_url(self, raw_token: str, email: str) -> str:
        return (
            f"{self.settings.app_base_url}/?invite_token={url_quote(raw_token)}"
            f"&invite_email={url_quote(email)}"
        )

    def send(self, to_email: str, rendered: RenderedEmail) -> str:
        """Send via custom hook, SMTP (when configured), or local outbox fallback. Returns delivery mode."""
        if self.custom_sender is not None:
            self.custom_sender(to_email, rendered)
            return "custom"

        if self.settings.smtp_host:
            msg = EmailMessage()
            msg["Subject"] = rendered.subject
            msg["From"] = self.settings.smtp_from
            msg["To"] = to_email
            msg.set_content(rendered.text_body)
            msg.add_alternative(rendered.html_body, subtype="html")

            with smtplib.SMTP(
                self.settings.smtp_host, self.settings.smtp_port, timeout=15
            ) as smtp:
                if self.settings.smtp_use_tls:
                    smtp.starttls()
                if self.settings.smtp_user:
                    smtp.login(self.settings.smtp_user, self.settings.smtp_password)
                smtp.send_message(msg)
            return "smtp"

        # Dev / Offline fallback: persist preview HTML + metadata in data/outbox/
        self.outbox_dir.mkdir(parents=True, exist_ok=True)
        stamp = utc_now_iso().replace(":", "-").replace(".", "-")
        safe_to = "".join(ch if ch.isalnum() else "_" for ch in to_email)[:40]
        base = f"{stamp}_{safe_to}"
        (self.outbox_dir / f"{base}.html").write_text(
            rendered.html_body, encoding="utf-8"
        )
        (self.outbox_dir / f"{base}.json").write_text(
            json.dumps(
                {
                    "to": to_email,
                    "subject": rendered.subject,
                    "text": rendered.text_body,
                    "created_at": utc_now_iso(),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return "outbox"
