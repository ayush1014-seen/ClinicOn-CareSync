import logging
from html import escape
from smtplib import SMTPException
from urllib.parse import urljoin

from django.conf import settings
from django.core.mail import EmailMultiAlternatives


def _resolve_url(value):
    if not value:
        return ''
    if value.startswith('http://') or value.startswith('https://'):
        return value
    base_url = getattr(settings, 'APP_BASE_URL', 'http://127.0.0.1:8000')
    return urljoin(base_url.rstrip('/') + '/', value.lstrip('/'))


def build_email_html(title, greeting, lines, accent='ClinicOn CareSync', summary=None, highlight=None, facts=None, cta_label=None, cta_url=None):
    summary_html = f"<p style='margin:0 0 18px;font-size:15px;line-height:1.75;color:#4c6276'>{escape(summary)}</p>" if summary else ''
    highlight_html = ''
    if highlight:
        highlight_html = (
            "<div style='margin:0 0 18px;padding:16px 18px;border-radius:18px;background:#eff8ff;border:1px solid #cfe6f8;'>"
            f"<div style='font-size:11px;letter-spacing:.12em;text-transform:uppercase;color:#4d6f88;font-weight:700;'>Secure Code</div>"
            f"<div style='margin-top:8px;font-size:28px;letter-spacing:.18em;color:#10345e;font-weight:800;'>{escape(highlight)}</div>"
            "</div>"
        )
    facts_html = ''
    if facts:
        fact_rows = ''.join(
            f"<tr><td style='padding:10px 0;color:#6a7f92;font-size:13px;width:34%;vertical-align:top;'>{escape(str(label))}</td>"
            f"<td style='padding:10px 0;color:#15324c;font-size:14px;font-weight:600;'>{escape(str(value))}</td></tr>"
            for label, value in facts if value not in (None, '')
        )
        if fact_rows:
            facts_html = (
                "<div style='margin:0 0 18px;padding:18px;border-radius:18px;background:#f7fbfd;border:1px solid #d9e6ec;'>"
                "<table role='presentation' style='width:100%;border-collapse:collapse;'>"
                f"{fact_rows}</table></div>"
            )
    items = ''.join(f"<li style='margin:0 0 10px'>{escape(str(line))}</li>" for line in lines)
    action_html = ''
    resolved_url = _resolve_url(cta_url)
    if cta_label and resolved_url:
        action_html = (
            "<div style='margin-top:22px;'>"
            f"<a href='{escape(resolved_url)}' style='display:inline-block;padding:13px 18px;border-radius:12px;background:linear-gradient(135deg,#0e4b73,#0d7c74);color:#ffffff;text-decoration:none;font-weight:700;'>{escape(cta_label)}</a>"
            "</div>"
        )
    return f"""
    <div style="margin:0;padding:32px;background:#eef5f8;font-family:Arial,sans-serif;color:#183246;">
      <div style="max-width:680px;margin:0 auto;background:#ffffff;border-radius:22px;overflow:hidden;border:1px solid #d9e6ec;box-shadow:0 18px 42px rgba(24,50,70,0.08);">
        <div style="padding:22px 28px;background:linear-gradient(135deg,#0e4b73,#0d7c74);color:#ffffff;">
          <div style="font-size:12px;letter-spacing:.12em;text-transform:uppercase;opacity:.9;">{escape(accent)}</div>
          <h1 style="margin:10px 0 0;font-size:28px;line-height:1.2;">{escape(title)}</h1>
        </div>
        <div style="padding:26px 28px;">
          <p style="margin:0 0 14px;font-size:15px;line-height:1.7;color:#183246;">{escape(greeting)}</p>
          {summary_html}
          {highlight_html}
          {facts_html}
          <ul style="padding-left:18px;margin:0;font-size:15px;line-height:1.7;color:#31495e;">{items}</ul>
          {action_html}
          <p style="margin:22px 0 0;font-size:13px;line-height:1.6;color:#597084;">This message was sent by {escape(accent)}. If you did not expect it, please contact the hospital support desk.</p>
        </div>
      </div>
    </div>
    """


def build_email_text(title, greeting, lines, summary=None, highlight=None, facts=None, cta_label=None, cta_url=None):
    parts = [title, '', greeting]
    if summary:
        parts.extend(['', summary])
    if highlight:
        parts.extend(['', f'Code: {highlight}'])
    if facts:
        visible_facts = [f'{label}: {value}' for label, value in facts if value not in (None, '')]
        if visible_facts:
            parts.extend(['', *visible_facts])
    if lines:
        parts.extend(['', *[f'- {line}' for line in lines]])
    resolved_url = _resolve_url(cta_url)
    if cta_label and resolved_url:
        parts.extend(['', f'{cta_label}: {resolved_url}'])
    return '\n'.join(parts)


def send_platform_email(subject, recipient_list, greeting, lines, summary=None, highlight=None, facts=None, cta_label=None, cta_url=None, accent=None, reply_to=None, cc=None, bcc=None):
    recipients = [email for email in (recipient_list or []) if email]
    if not recipients:
        return False

    accent_label = accent or getattr(settings, 'DEFAULT_FROM_DISPLAY', 'ClinicOn CareSync')
    text_body = build_email_text(subject, greeting, lines, summary=summary, highlight=highlight, facts=facts, cta_label=cta_label, cta_url=cta_url)
    html_body = build_email_html(subject, greeting, lines, accent=accent_label, summary=summary, highlight=highlight, facts=facts, cta_label=cta_label, cta_url=cta_url)

    message = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=recipients,
        cc=[email for email in (cc or []) if email],
        bcc=[email for email in (bcc or []) if email],
        reply_to=[email for email in (reply_to or []) if email],
    )
    message.attach_alternative(html_body, 'text/html')
    try:
        return message.send(fail_silently=False) > 0
    except (OSError, SMTPException) as exc:
        logging.getLogger(__name__).warning('Email delivery failed (%s)', type(exc).__name__)
        return False
