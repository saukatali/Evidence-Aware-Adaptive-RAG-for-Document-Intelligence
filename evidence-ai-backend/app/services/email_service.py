import html
import os
import smtplib
import ssl
from datetime import datetime, timezone
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr
from typing import Dict, Optional

from app.core.config import settings
from app.core.logging import logger


def _find_brand_logo_path() -> Optional[str]:
    """Locate the EvidenceAI transparent PNG logo for inline CID embedding."""
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    candidates = [
        os.path.join(base_dir, "evidence-ai-frontend", "public", "evidenceai-logo-transparent.png"),
        os.path.join(os.path.dirname(__file__), "..", "assets", "evidenceai-logo-transparent.png"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


def mask_email(email: str) -> str:
    """Return a privacy-preserving masked email address, e.g. m***i@gmail.com."""
    clean = (email or "").strip().lower()
    if "@" not in clean:
        return "***"
    local, domain = clean.split("@", 1)
    if len(local) <= 1:
        masked_local = "*"
    elif len(local) == 2:
        masked_local = f"{local[0]}*"
    else:
        visible_tail = local[-1]
        stars = "*" * min(max(len(local) - 2, 2), 6)
        masked_local = f"{local[0]}{stars}{visible_tail}"
    return f"{masked_local}@{domain}"


def build_otp_email_text(user_name: str, otp_code: str, expire_minutes: int) -> str:
    """Plain-text fallback for email clients that do not render HTML."""
    support = (settings.SUPPORT_EMAIL or settings.EMAIL_FROM or "").strip()
    support_line = f"Need help? Contact us at {support}\n" if support else ""
    year = datetime.now(timezone.utc).year
    return (
        f"EvidenceAI — Intelligence You Can Verify\n"
        f"=========================================\n\n"
        f"Verify Your Evidence AI Account\n\n"
        f"Hello {user_name},\n\n"
        f"Thank you for registering with Evidence AI. To complete your registration, "
        f"please enter the six-digit verification code below:\n\n"
        f"    {otp_code}\n\n"
        f"This verification code expires in {expire_minutes} minutes and can only be used once.\n\n"
        f"Security Notice: Never share your verification code with anyone. "
        f"Evidence AI will never ask you to share your OTP.\n\n"
        f"{support_line}"
        f"This is an automated verification email from EvidenceAI.\n"
        f"© {year} EvidenceAI. All rights reserved.\n"
    )


def build_otp_email_html(
    user_name: str,
    otp_code: str,
    expire_minutes: int,
    has_inline_logo: bool = False,
) -> str:
    """
    Responsive, inline-CSS HTML verification email styled with EvidenceAI branding.
    Compatible with Gmail, Outlook, Apple Mail, and mobile email clients.
    """
    safe_name = html.escape(user_name or "Researcher")
    safe_digits = [html.escape(ch) for ch in str(otp_code)]
    support = (settings.SUPPORT_EMAIL or settings.EMAIL_FROM or "").strip()
    safe_support = html.escape(support)
    year = datetime.now(timezone.utc).year

    if has_inline_logo:
        brand_mark_html = (
            '<img src="cid:evidenceai-logo" width="44" height="44" alt="EvidenceAI" '
            'style="display:block;border:0;outline:none;text-decoration:none;border-radius:10px;" />'
        )
    else:
        brand_mark_html = (
            '<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>'
            '<td align="center" valign="middle" width="44" height="44" '
            'style="background-color:#ff6038;border-radius:10px;color:#ffffff;'
            'font-family:Georgia,serif;font-size:22px;font-weight:bold;line-height:44px;">E</td>'
            '</tr></table>'
        )

    digit_cells = "".join(
        f'<td align="center" valign="middle" '
        f'style="padding:0 4px;">'
        f'<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>'
        f'<td align="center" valign="middle" width="44" height="54" '
        f'style="background-color:#ffffff;border:1.5px solid #ff6038;border-radius:10px;'
        f'color:#111111;font-family:\'Courier New\',Courier,monospace;font-size:28px;'
        f'font-weight:700;line-height:54px;letter-spacing:0;">{d}</td>'
        f'</tr></table></td>'
        for d in safe_digits
    )

    support_html = (
        f'<p style="margin:6px 0 0 0;font-family:-apple-system,BlinkMacSystemFont,\'Segoe UI\',Roboto,Arial,sans-serif;'
        f'font-size:12px;line-height:18px;color:#78746e;">'
        f'Need assistance? Contact <a href="mailto:{safe_support}" '
        f'style="color:#ff6038;text-decoration:none;font-weight:600;">{safe_support}</a></p>'
        if safe_support
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta http-equiv="X-UA-Compatible" content="IE=edge" />
  <title>Verify Your Evidence AI Account</title>
</head>
<body style="margin:0;padding:0;background-color:#f4f2ee;-webkit-font-smoothing:antialiased;">
  <!-- Preheader -->
  <div style="display:none;font-size:1px;color:#f4f2ee;line-height:1px;max-height:0;max-width:0;opacity:0;overflow:hidden;">
    Your Evidence AI 6-digit verification code expires in {expire_minutes} minutes.
  </div>

  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:#f4f2ee;padding:32px 12px;">
    <tr>
      <td align="center">
        <!-- Main Container -->
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:560px;background-color:#ffffff;border-radius:16px;overflow:hidden;border:1px solid #e6e2dc;box-shadow:0 8px 30px rgba(0,0,0,0.06);">

          <!-- Branded Header -->
          <tr>
            <td style="background-color:#0b0b0c;padding:28px 32px;border-bottom:3px solid #ff6038;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                <tr>
                  <td width="56" valign="middle">{brand_mark_html}</td>
                  <td valign="middle" style="padding-left:6px;">
                    <div style="font-family:Georgia,'Times New Roman',serif;font-size:26px;font-weight:400;line-height:30px;color:#f5f3ef;letter-spacing:-0.01em;">
                      Evidence<span style="color:#ff6038;font-style:italic;">AI</span>
                    </div>
                    <div style="margin-top:2px;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;font-size:11px;font-weight:600;letter-spacing:0.12em;text-transform:uppercase;color:#a5a19b;">
                      Intelligence You Can Verify
                    </div>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Main Content -->
          <tr>
            <td style="padding:36px 32px 28px 32px;">
              <!-- Pill Badge -->
              <table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:18px;">
                <tr>
                  <td style="background-color:#fff2ee;border:1px solid #ffd4c7;border-radius:999px;padding:5px 12px;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;font-size:11px;font-weight:700;letter-spacing:0.06em;text-transform:uppercase;color:#d9481f;">
                    Email Verification
                  </td>
                </tr>
              </table>

              <h1 style="margin:0 0 14px 0;font-family:Georgia,'Times New Roman',serif;font-size:28px;font-weight:400;line-height:34px;color:#111111;letter-spacing:-0.015em;">
                Verify Your Evidence AI Account
              </h1>

              <p style="margin:0 0 12px 0;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;font-size:15px;line-height:24px;color:#2c2a27;">
                Hello <strong>{safe_name}</strong>,
              </p>

              <p style="margin:0 0 26px 0;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;font-size:15px;line-height:24px;color:#4a4641;">
                Thank you for registering with Evidence AI. To complete your registration, please enter the six-digit verification code below.
              </p>

              <!-- Highlighted OTP Box -->
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:#fff7f4;border:1px solid #ffd5c8;border-radius:14px;">
                <tr>
                  <td align="center" style="padding:24px 16px 22px 16px;">
                    <div style="margin-bottom:12px;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;font-size:11px;font-weight:700;letter-spacing:0.14em;text-transform:uppercase;color:#c9411b;">
                      Your Verification Code
                    </div>
                    <table role="presentation" cellpadding="0" cellspacing="0" border="0" align="center">
                      <tr>
                        {digit_cells}
                      </tr>
                    </table>
                    <div style="margin-top:14px;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;font-size:13px;line-height:19px;color:#6e6861;">
                      This verification code expires in <strong style="color:#111111;">{expire_minutes} minutes</strong> and can only be used once.
                    </div>
                  </td>
                </tr>
              </table>

              <!-- Security Notice -->
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-top:24px;background-color:#f8f7f5;border-left:3px solid #111111;border-radius:0 8px 8px 0;">
                <tr>
                  <td style="padding:14px 16px;">
                    <div style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:0.05em;color:#111111;margin-bottom:4px;">
                      Security Notice
                    </div>
                    <div style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;font-size:13px;line-height:20px;color:#524e49;">
                      Never share your verification code with anyone. Evidence AI will never ask you to share your OTP.
                    </div>
                  </td>
                </tr>
              </table>

              <p style="margin:22px 0 0 0;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;font-size:13px;line-height:20px;color:#78746e;">
                If you did not create an Evidence AI account, you can safely ignore this email.
              </p>
            </td>
          </tr>

          <!-- Footer -->
          <tr>
            <td style="background-color:#faf9f7;border-top:1px solid #ece8e2;padding:22px 32px;text-align:center;">
              <p style="margin:0;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;font-size:13px;font-weight:600;color:#2c2a27;">
                Evidence<span style="color:#ff6038;">AI</span> &middot; Intelligence You Can Verify
              </p>
              <p style="margin:6px 0 0 0;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;font-size:12px;line-height:18px;color:#78746e;">
                This is an automated verification email. Please do not reply directly to this message.
              </p>
              {support_html}
              <p style="margin:10px 0 0 0;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;font-size:11px;color:#9b9690;">
                &copy; {year} EvidenceAI. All rights reserved.
              </p>
            </td>
          </tr>

        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


class EmailService:
    """Environment-configured SMTP email service for EvidenceAI verification emails."""

    def is_configured(self) -> bool:
        return bool(
            settings.EMAIL_ENABLED
            and (settings.SMTP_HOST or "").strip()
            and (settings.SMTP_USER or "").strip()
            and (settings.SMTP_PASSWORD or "").strip()
            and (settings.EMAIL_FROM or settings.SMTP_USER or "").strip()
        )

    def send_otp_email(self, to_email: str, user_name: str, otp_code: str) -> Dict[str, Optional[str]]:
        return self._send_verification_message(
            to_email=to_email,
            user_name=user_name,
            otp_code=otp_code,
            subject=f"Verify Your {settings.APP_NAME} Account",
            badge="Email Verification",
            heading="Verify Your Evidence AI Account",
            intro="Thank you for registering with Evidence AI. To complete your registration, please enter the six-digit verification code below.",
            ignore_note="If you did not create an Evidence AI account, you can safely ignore this email.",
            log_label="registration OTP",
        )

    def send_password_reset_otp_email(self, to_email: str, user_name: str, otp_code: str) -> Dict[str, Optional[str]]:
        return self._send_verification_message(
            to_email=to_email,
            user_name=user_name,
            otp_code=otp_code,
            subject=f"Reset Your {settings.APP_NAME} Password",
            badge="Password Reset",
            heading="Reset Your Evidence AI Password",
            intro="We received a request to reset your Evidence AI account password. Enter the six-digit verification code below to continue.",
            ignore_note="If you did not request a password reset, you can safely ignore this email — your password will remain unchanged.",
            log_label="password reset OTP",
        )

    def _send_verification_message(
        self,
        to_email: str,
        user_name: str,
        otp_code: str,
        subject: str,
        badge: str,
        heading: str,
        intro: str,
        ignore_note: str,
        log_label: str,
    ) -> Dict[str, Optional[str]]:
        if not settings.EMAIL_ENABLED:
            logger.warning("Email sending is disabled (EMAIL_ENABLED=false).")
            return {"sent": False, "error": "Email service is disabled."}

        smtp_host = (settings.SMTP_HOST or "").strip()
        smtp_port = int(settings.SMTP_PORT or 587)
        smtp_user = (settings.SMTP_USER or "").strip()
        # Strip whitespace safely for Gmail 16-char app passwords without ever logging it
        smtp_password = "".join((settings.SMTP_PASSWORD or "").split()) if "gmail" in smtp_host.lower() else (settings.SMTP_PASSWORD or "").strip()
        email_from = (settings.EMAIL_FROM or smtp_user).strip()
        from_name = (settings.EMAIL_FROM_NAME or settings.APP_NAME or "EvidenceAI").strip()
        expire_minutes = int(settings.OTP_EXPIRE_MINUTES or 5)

        if not (smtp_host and smtp_user and smtp_password and email_from):
            logger.error("SMTP configuration is incomplete; cannot send verification email.")
            return {"sent": False, "error": "Email service is not properly configured."}

        logo_path = _find_brand_logo_path()
        has_logo = False

        msg_root = MIMEMultipart("related")
        msg_root["Subject"] = subject
        msg_root["From"] = formataddr((from_name, email_from))
        msg_root["To"] = to_email

        msg_alt = MIMEMultipart("alternative")
        msg_root.attach(msg_alt)

        text_body = build_otp_email_text(user_name=user_name, otp_code=otp_code, expire_minutes=expire_minutes)
        text_body = text_body.replace("Verify Your Evidence AI Account", heading).replace(
            "Thank you for registering with Evidence AI. To complete your registration, please enter the six-digit verification code below.",
            intro,
        )
        msg_alt.attach(MIMEText(text_body, "plain", "utf-8"))

        if logo_path:
            try:
                with open(logo_path, "rb") as f:
                    logo_data = f.read()
                img = MIMEImage(logo_data, _subtype="png")
                img.add_header("Content-ID", "<evidenceai-logo>")
                img.add_header("Content-Disposition", "inline", filename="evidenceai-logo.png")
                msg_root.attach(img)
                has_logo = True
            except Exception as e:
                logger.debug(f"Could not attach inline logo image: {e}")

        html_body = build_otp_email_html(
            user_name=user_name,
            otp_code=otp_code,
            expire_minutes=expire_minutes,
            has_inline_logo=has_logo,
        )
        html_body = (
            html_body.replace("<title>Verify Your Evidence AI Account</title>", f"<title>{html.escape(heading)}</title>")
            .replace("Email Verification", html.escape(badge), 1)
            .replace("Verify Your Evidence AI Account", html.escape(heading), 1)
            .replace(
                "Thank you for registering with Evidence AI. To complete your registration, please enter the six-digit verification code below.",
                html.escape(intro),
                1,
            )
            .replace(
                "If you did not create an Evidence AI account, you can safely ignore this email.",
                html.escape(ignore_note),
                1,
            )
        )
        msg_alt.attach(MIMEText(html_body, "html", "utf-8"))

        try:
            context = ssl.create_default_context()
            timeout = int(getattr(settings, "SMTP_TIMEOUT_SECONDS", 15))
            if smtp_port == 465:
                with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=timeout, context=context) as server:
                    server.login(smtp_user, smtp_password)
                    server.sendmail(email_from, [to_email], msg_root.as_string())
            else:
                with smtplib.SMTP(smtp_host, smtp_port, timeout=timeout) as server:
                    server.ehlo()
                    server.starttls(context=context)
                    server.ehlo()
                    server.login(smtp_user, smtp_password)
                    server.sendmail(email_from, [to_email], msg_root.as_string())

            logger.info(f"Verification {log_label} email delivered to {mask_email(to_email)}")
            return {"sent": True, "error": None}
        except Exception as e:
            # Never log SMTP password or OTP
            logger.error(f"Failed to send {log_label} email to {mask_email(to_email)}: {type(e).__name__}: {str(e)}")
            return {"sent": False, "error": "Unable to send verification email. Please try again later."}


email_service = EmailService()

