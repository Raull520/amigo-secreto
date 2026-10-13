"""Verificación del envío por email usando un servidor SMTP simulado.

No se conecta a ningún servidor real.

Ejecutar:
    python test_send_email.py
"""

import smtplib

import main
from main import EmailAccount, EmailSendRequest, EmailTarget


class FakeSmtp:
    """Reemplaza smtplib.SMTP / SMTP_SSL y registra qué se envió."""

    instances = []
    bad_password = "badauth"

    def __init__(self, host, port, timeout=None):
        self.host = host
        self.port = port
        self.messages = []
        self.quit_called = False
        FakeSmtp.instances.append(self)

    def ehlo(self):
        pass

    def starttls(self):
        pass

    def login(self, username, password):
        if password == FakeSmtp.bad_password:
            raise smtplib.SMTPAuthenticationError(535, b"bad credentials")

    def send_message(self, message):
        self.messages.append(message)

    def quit(self):
        self.quit_called = True


class FakeSmtpContext:
    """Instala el servidor simulado sólo durante el test."""

    def __enter__(self):
        self._real_smtp = main.smtplib.SMTP
        self._real_smtp_ssl = main.smtplib.SMTP_SSL
        self._real_sleep = main.time.sleep
        FakeSmtp.instances = []
        main.smtplib.SMTP = FakeSmtp
        main.smtplib.SMTP_SSL = FakeSmtp
        main.time.sleep = lambda _seconds: None
        return FakeSmtp

    def __exit__(self, *exc):
        main.smtplib.SMTP = self._real_smtp
        main.smtplib.SMTP_SSL = self._real_smtp_ssl
        main.time.sleep = self._real_sleep
        return False


def account(password="app-password"):
    return EmailAccount(
        host="smtp.gmail.com",
        port=587,
        username="organizador@example.com",
        password=password,
        from_name="Gift Exchange",
    )


def target(label, email, subject="Amigo secreto", body=None):
    return EmailTarget(
        label=label,
        email=email,
        subject=subject,
        body=body or f"{label} le regala a alguien",
    )


def test_each_participant_gets_their_own_email():
    with FakeSmtpContext():
        response = main.send_email(
            EmailSendRequest(
                account=account(),
                messages=[
                    target("Hugo", "hugo@example.com", body="Hugo le regala a Paco"),
                    target("Paco", "paco@example.com", body="Paco le regala a Luis"),
                ],
            )
        )

    sent = FakeSmtp.instances[0].messages
    assert len(sent) == 2, sent
    assert sent[0]["To"] == "hugo@example.com"
    assert sent[1]["To"] == "paco@example.com"
    assert sent[0]["From"] == "Gift Exchange <organizador@example.com>"
    assert (response.sent, response.failed) == (2, 0)


def test_leader_copy_is_a_separate_email_sent_first():
    """El plan B NO se mezcla: es un correo aparte, con su propio asunto."""
    with FakeSmtpContext():
        response = main.send_email(
            EmailSendRequest(
                account=account(),
                messages=[target("Hugo", "hugo@example.com", subject="Tu amigo secreto")],
                backup_message=target(
                    "Plan B — Hugo",
                    "hugo@example.com",
                    subject="Mapeo completo (plan B)",
                    body="Hugo -> Paco",
                ),
            )
        )

    sent = FakeSmtp.instances[0].messages
    assert len(sent) == 2, sent
    assert sent[0]["Subject"] == "Mapeo completo (plan B)"
    assert sent[0].get_content().strip() == "Hugo -> Paco"
    assert sent[1]["Subject"] == "Tu amigo secreto"
    assert response.results[0].kind == "backup"
    assert response.results[1].kind == "assignment"


def test_connection_is_reused_for_the_whole_batch():
    with FakeSmtpContext():
        main.send_email(
            EmailSendRequest(
                account=account(),
                messages=[
                    target("A", "a@example.com"),
                    target("B", "b@example.com"),
                    target("C", "c@example.com"),
                ],
            )
        )

    assert len(FakeSmtp.instances) == 1, len(FakeSmtp.instances)
    assert len(FakeSmtp.instances[0].messages) == 3


def test_bad_password_fails_everything_without_hammering_the_server():
    with FakeSmtpContext():
        response = main.send_email(
            EmailSendRequest(
                account=account(password="badauth"),
                messages=[target("A", "a@example.com"), target("B", "b@example.com")],
            )
        )

    # Un solo intento de conexión: no reintentamos el login por cada destinatario.
    assert len(FakeSmtp.instances) == 1, len(FakeSmtp.instances)
    assert (response.sent, response.failed) == (0, 2)
    assert "Autenticación" in response.results[0].detail
    assert "Autenticación" in response.results[1].detail


def test_missing_messages_rejected():
    try:
        main.send_email(EmailSendRequest(account=account(), messages=[]))
    except main.HTTPException as exc:
        assert exc.status_code == 400
        return
    raise AssertionError("Debía rechazar un envío sin mensajes")


if __name__ == "__main__":
    test_each_participant_gets_their_own_email()
    test_leader_copy_is_a_separate_email_sent_first()
    test_connection_is_reused_for_the_whole_batch()
    test_bad_password_fails_everything_without_hammering_the_server()
    test_missing_messages_rejected()
    print("OK - todos los tests de email pasaron (5/5)")
