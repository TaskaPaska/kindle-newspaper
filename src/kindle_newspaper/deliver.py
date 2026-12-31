"""Send the EPUB to the Kindle by Send-to-Kindle email.

Settings come from env vars (see .env.example). Amazon only accepts mail from
an address on the account's approved sender list, so SMTP_FROM (or SMTP_USER)
must be on that list.
"""

import os
import smtplib
import ssl
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from email.message import EmailMessage
from pathlib import Path

# Send-to-Kindle by email rejects attachments over 50 MB.
MAX_ATTACHMENT_BYTES = 50 * 1024 * 1024

REQUIRED_VARS = ("KINDLE_EMAIL", "SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD")


class DeliveryError(Exception):
    pass


@dataclass(frozen=True)
class SmtpSettings:
    kindle_email: str
    host: str
    port: int
    user: str
    password: str
    sender: str
    security: str  # "starttls" or "ssl"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "SmtpSettings":
        env = os.environ if env is None else env
        missing = [name for name in REQUIRED_VARS if not env.get(name, "").strip()]
        if missing:
            raise DeliveryError(f"missing env vars: {', '.join(missing)} (see .env.example)")
        security = env.get("SMTP_SECURITY", "starttls").strip().lower() or "starttls"
        if security not in ("starttls", "ssl"):
            raise DeliveryError(f"SMTP_SECURITY must be starttls or ssl, got {security!r}")
        default_port = "465" if security == "ssl" else "587"
        port_text = env.get("SMTP_PORT", "").strip() or default_port
        try:
            port = int(port_text)
        except ValueError:
            raise DeliveryError(f"SMTP_PORT must be a number, got {port_text!r}") from None
        user = env["SMTP_USER"].strip()
        return cls(
            kindle_email=env["KINDLE_EMAIL"].strip(),
            host=env["SMTP_HOST"].strip(),
            port=port,
            user=user,
            password=env["SMTP_PASSWORD"],
            sender=env.get("SMTP_FROM", "").strip() or user,
            security=security,
        )


def check_epub(path: Path) -> int:
    """Return the file size, or raise if it can't be sent."""
    if not path.is_file():
        raise DeliveryError(f"EPUB not found: {path}")
    if path.suffix.lower() != ".epub":
        raise DeliveryError(f"not an .epub file: {path}")
    size = path.stat().st_size
    if size == 0:
        raise DeliveryError(f"EPUB is empty: {path}")
    if size > MAX_ATTACHMENT_BYTES:
        raise DeliveryError(f"EPUB is {size / 1024 / 1024:.1f} MB, Send-to-Kindle allows 50 MB")
    return size


def build_message(epub: Path, sender: str, to: str, subject: str | None = None) -> EmailMessage:
    check_epub(epub)
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to
    msg["Subject"] = subject or f"Kindle newspaper {date.today().isoformat()}"
    msg.set_content("Today's issue is attached.\n")
    msg.add_attachment(
        epub.read_bytes(), maintype="application", subtype="epub+zip", filename=epub.name
    )
    return msg


SmtpFactory = Callable[..., smtplib.SMTP]


def send(
    epub: Path,
    settings: SmtpSettings,
    subject: str | None = None,
    smtp: SmtpFactory | None = None,
    smtp_ssl: SmtpFactory | None = None,
    timeout: float = 60,
) -> EmailMessage:
    """Send the EPUB. smtp/smtp_ssl are injectable for tests."""
    msg = build_message(epub, settings.sender, settings.kindle_email, subject)
    context = ssl.create_default_context()
    try:
        if settings.security == "ssl":
            factory = smtp_ssl or smtplib.SMTP_SSL
            conn = factory(settings.host, settings.port, timeout=timeout, context=context)
        else:
            factory = smtp or smtplib.SMTP
            conn = factory(settings.host, settings.port, timeout=timeout)
        with conn:
            if settings.security == "starttls":
                conn.starttls(context=context)
            conn.login(settings.user, settings.password)
            conn.send_message(msg)
    except smtplib.SMTPAuthenticationError as e:
        raise DeliveryError(f"SMTP login failed for {settings.user}: {e.smtp_code}") from e
    except (smtplib.SMTPException, OSError) as e:
        raise DeliveryError(f"sending failed via {settings.host}:{settings.port}: {e}") from e
    return msg


def dry_run_report(
    epub: Path, env: Mapping[str, str] | None = None, subject: str | None = None
) -> tuple[list[str], bool]:
    """What a real send would do, without connecting, and whether it could.

    Works with no secrets set: it then says which env vars are missing.
    """
    size = check_epub(epub)
    env = os.environ if env is None else env
    lines = [f"would send {epub.name} ({size / 1024:.0f} KB)"]
    try:
        s = SmtpSettings.from_env(env)
    except DeliveryError as e:
        lines.append(f"not ready to send: {e}")
        return lines, False
    msg = build_message(epub, s.sender, s.kindle_email, subject)
    lines += [
        f"to: {s.kindle_email}",
        f"from: {s.sender}",
        f"subject: {msg['Subject']}",
        f"via: {s.host}:{s.port} ({s.security}) as {s.user}",
    ]
    return lines, True
