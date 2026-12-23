from __future__ import annotations

import asyncio
import smtplib
import ssl
from email.message import EmailMessage

from .config import Settings

PURPOSE_META: dict[str, tuple[str, str]] = {
    "register": (
        "Код подтверждения регистрации — Lust & Love Master",
        "Для завершения регистрации введите этот 6-значный код:",
    ),
    "email_change_old": (
        "Подтверждение смены почты (текущий адрес) — Lust & Love Master",
        "Чтобы подтвердить отвязку текущей почты, введите этот код:",
    ),
    "email_change_new": (
        "Подтверждение новой почты — Lust & Love Master",
        "Чтобы привязать этот адрес к вашему аккаунту, введите этот код:",
    ),
    "password_change": (
        "Код для смены пароля — Lust & Love Master",
        "Для смены пароля в настройках аккаунта введите этот код:",
    ),
    "password_reset": (
        "Восстановление пароля — Lust & Love Master",
        "Чтобы сбросить пароль и восстановить доступ к аккаунту, введите этот код:",
    ),
    "login_2fa": (
        "Код подтверждения входа (2FA) — Lust & Love Master",
        "Для подтверждения входа в аккаунт введите этот 6-значный код:",
    ),
}


def is_smtp_configured(cfg: Settings) -> bool:
    return bool(cfg.smtp_host and cfg.smtp_user and cfg.smtp_password)


def _send_smtp_sync(cfg: Settings, to_email: str, subject: str, intro: str, code: str) -> None:
    msg = EmailMessage()
    sender = cfg.smtp_from or cfg.smtp_user
    msg["From"] = sender
    msg["To"] = to_email
    msg["Subject"] = subject

    plain_body = (
        f"{intro}\n\n"
        f"{code}\n\n"
        f"Код действителен {cfg.email_code_ttl_minutes} мин. "
        "Если вы не запрашивали это письмо, просто проигнорируйте его."
    )
    html_body = f"""\
<!DOCTYPE html>
<html lang="ru">
<body style="margin:0;padding:24px;background:#0b0d13;color:#edf0f7;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
  <div style="max-width:460px;margin:0 auto;background:#11141d;border:1px solid #262b3d;border-radius:16px;padding:28px;">
    <div style="font-size:16px;font-weight:600;margin-bottom:14px;color:#edf0f7;">Lust & Love Master</div>
    <p style="margin:0 0 18px;font-size:14px;line-height:1.6;color:#b5bdd0;">{intro}</p>
    <div style="text-align:center;padding:16px 20px;border-radius:12px;background:#171b26;border:1px solid #353c59;font-size:28px;font-weight:700;letter-spacing:8px;color:#ffffff;font-family:ui-monospace,Menlo,Consolas,monospace;">
      {code}
    </div>
    <p style="margin:18px 0 0;font-size:12px;line-height:1.5;color:#7f889e;">
      Код действителен {cfg.email_code_ttl_minutes} мин. Если вы не запрашивали этот код, просто проигнорируйте письмо.
    </p>
  </div>
</body>
</html>
"""
    msg.set_content(plain_body)
    msg.add_alternative(html_body, subtype="html")

    context = ssl.create_default_context()
    if cfg.smtp_use_ssl:
        with smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_port, timeout=15, context=context) as server:
            server.login(cfg.smtp_user, cfg.smtp_password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=15) as server:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            server.login(cfg.smtp_user, cfg.smtp_password)
            server.send_message(msg)


async def send_verification_code(
    cfg: Settings,
    to_email: str,
    purpose: str,
    code: str,
) -> dict[str, bool]:
    """Отправляет 6-значный код на почту через SMTP.

    Если SMTP не настроен в .env, выводит код в консоль сервера (режим локального теста),
    чтобы можно было сразу проверить весь процесс без падения.
    """
    subject, intro = PURPOSE_META.get(
        purpose,
        ("Код подтверждения — Lust & Love Master", "Ваш 6-значный код подтверждения:"),
    )

    if not is_smtp_configured(cfg):
        print(
            f"\n[MAIL DEV] SMTP не настроен в .env | Кому: {to_email} | "
            f"Назначение: {purpose} | Код: {code}\n",
            flush=True,
        )
        return {"sent": True, "dev_mode": True}

    try:
        await asyncio.to_thread(_send_smtp_sync, cfg, to_email, subject, intro, code)
    except smtplib.SMTPAuthenticationError as exc:
        raise RuntimeError(
            "Ошибка авторизации SMTP: проверьте SMTP_USER и пароль приложения SMTP_PASSWORD в .env."
        ) from exc
    except Exception as exc:
        raise RuntimeError(f"Не удалось отправить письмо на {to_email}: {exc}") from exc

    return {"sent": True, "dev_mode": False}
