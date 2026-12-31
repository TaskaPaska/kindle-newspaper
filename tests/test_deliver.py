import smtplib

import pytest

from kindle_newspaper import deliver
from kindle_newspaper.cli import main
from kindle_newspaper.deliver import (
    DeliveryError,
    SmtpSettings,
    build_message,
    check_epub,
    dry_run_report,
    send,
)

ENV = {
    "KINDLE_EMAIL": "reader@kindle.example",
    "SMTP_HOST": "smtp.example.com",
    "SMTP_USER": "me@example.com",
    "SMTP_PASSWORD": "pw",
}


@pytest.fixture
def epub(tmp_path):
    path = tmp_path / "paper.epub"
    path.write_bytes(b"PK\x03\x04 fake epub")
    return path


class FakeSMTP:
    instances: list["FakeSMTP"] = []

    def __init__(self, host, port, timeout=None, context=None, fail_login=False):
        self.host, self.port, self.context = host, port, context
        self.calls: list[str] = []
        self.sent = []
        self.fail_login = fail_login
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.calls.append("quit")

    def starttls(self, context=None):
        self.calls.append("starttls")

    def login(self, user, password):
        self.calls.append(f"login {user}")
        if self.fail_login:
            raise smtplib.SMTPAuthenticationError(535, b"bad credentials")

    def send_message(self, msg):
        self.calls.append("send")
        self.sent.append(msg)


@pytest.fixture(autouse=True)
def _reset_fake():
    FakeSMTP.instances.clear()


def test_settings_defaults():
    s = SmtpSettings.from_env(ENV)
    assert (s.port, s.security, s.sender) == (587, "starttls", "me@example.com")


def test_settings_ssl_default_port_and_from():
    s = SmtpSettings.from_env({**ENV, "SMTP_SECURITY": "SSL", "SMTP_FROM": "news@example.com"})
    assert (s.port, s.security, s.sender) == (465, "ssl", "news@example.com")


def test_settings_lists_missing_vars():
    with pytest.raises(DeliveryError, match="KINDLE_EMAIL, SMTP_PASSWORD"):
        SmtpSettings.from_env({"SMTP_HOST": "h", "SMTP_USER": "u", "KINDLE_EMAIL": " "})


@pytest.mark.parametrize(
    ("extra", "match"),
    [({"SMTP_PORT": "abc"}, "SMTP_PORT"), ({"SMTP_SECURITY": "tls"}, "SMTP_SECURITY")],
)
def test_settings_rejects_bad_values(extra, match):
    with pytest.raises(DeliveryError, match=match):
        SmtpSettings.from_env({**ENV, **extra})


def test_check_epub_rejects_missing_empty_wrong_type_and_too_big(tmp_path, monkeypatch):
    with pytest.raises(DeliveryError, match="not found"):
        check_epub(tmp_path / "nope.epub")
    (tmp_path / "empty.epub").write_bytes(b"")
    with pytest.raises(DeliveryError, match="empty"):
        check_epub(tmp_path / "empty.epub")
    (tmp_path / "paper.pdf").write_bytes(b"x")
    with pytest.raises(DeliveryError, match="not an .epub"):
        check_epub(tmp_path / "paper.pdf")
    (tmp_path / "big.epub").write_bytes(b"x" * 11)
    monkeypatch.setattr(deliver, "MAX_ATTACHMENT_BYTES", 10)
    with pytest.raises(DeliveryError, match="50 MB"):
        check_epub(tmp_path / "big.epub")


def test_build_message_attaches_epub(epub):
    msg = build_message(epub, "me@example.com", "reader@kindle.example", subject="Hi")
    assert (msg["From"], msg["To"], msg["Subject"]) == (
        "me@example.com",
        "reader@kindle.example",
        "Hi",
    )
    (att,) = list(msg.iter_attachments())
    assert att.get_content_type() == "application/epub+zip"
    assert att.get_filename() == "paper.epub"
    assert att.get_content() == epub.read_bytes()


def test_build_message_default_subject_has_date(epub):
    msg = build_message(epub, "a@x", "b@x")
    assert msg["Subject"].startswith("Kindle newspaper 20")


def test_send_starttls(epub):
    msg = send(epub, SmtpSettings.from_env(ENV), smtp=FakeSMTP)
    (conn,) = FakeSMTP.instances
    assert (conn.host, conn.port) == ("smtp.example.com", 587)
    assert conn.calls == ["starttls", "login me@example.com", "send", "quit"]
    assert conn.sent == [msg]


def test_send_ssl(epub):
    send(epub, SmtpSettings.from_env({**ENV, "SMTP_SECURITY": "ssl"}), smtp_ssl=FakeSMTP)
    (conn,) = FakeSMTP.instances
    assert conn.port == 465
    assert conn.context is not None
    assert conn.calls == ["login me@example.com", "send", "quit"]


def test_send_login_failure_is_clear(epub):
    def factory(*a, **kw):
        return FakeSMTP(*a, fail_login=True, **kw)

    with pytest.raises(DeliveryError, match="login failed for me@example.com: 535"):
        send(epub, SmtpSettings.from_env(ENV), smtp=factory)


def test_send_connection_error_is_clear(epub):
    def factory(*a, **kw):
        raise ConnectionRefusedError("refused")

    with pytest.raises(DeliveryError, match="smtp.example.com:587"):
        send(epub, SmtpSettings.from_env(ENV), smtp=factory)


def test_dry_run_without_secrets(epub):
    lines, ready = dry_run_report(epub, env={})
    assert not ready
    assert lines[0].startswith("would send paper.epub")
    assert "SMTP_PASSWORD" in lines[1]


def test_dry_run_with_settings_never_shows_password(epub):
    lines, ready = dry_run_report(epub, env={**ENV, "SMTP_PASSWORD": "s3cret"}, subject="S")
    assert ready
    text = "\n".join(lines)
    assert "to: reader@kindle.example" in text
    assert "subject: S" in text
    assert "s3cret" not in text


def test_cli_dry_run(epub, monkeypatch, capsys):
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    assert main(["send", str(epub), "--dry-run"]) == 0
    assert "to: reader@kindle.example" in capsys.readouterr().out


def test_cli_send_without_settings_fails(epub, monkeypatch, capsys):
    for name in ENV:
        monkeypatch.delenv(name, raising=False)
    assert main(["send", str(epub)]) == 1
    assert "FAILED: missing env vars" in capsys.readouterr().out


def test_cli_send(epub, monkeypatch, capsys):
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    assert main(["send", str(epub)]) == 0
    assert "sent paper.epub to reader@kindle.example" in capsys.readouterr().out
    assert FakeSMTP.instances[0].calls[-2] == "send"
