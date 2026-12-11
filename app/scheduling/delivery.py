"""Envío de reportes: bandeja local (demostración) o servidor SMTP real."""

import os
import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path


class DeliveryError(RuntimeError):
    """The message could not be sent; trying again may work."""


class PermanentDeliveryError(DeliveryError):
    """Retrying would not help or would duplicate the message."""


def build_message(sender, recipients, subject, body, pdf, filename):
    message = EmailMessage()
    message["From"] = sender
    message["To"] = ", ".join(recipients)
    message["Subject"] = subject
    message.set_content(body)
    message.add_attachment(
        pdf, maintype="application", subtype="pdf", filename=filename
    )
    return message


class OutboxDelivery:
    """Guarda cada correo como archivo ``.eml`` sin enviarlo."""

    def __init__(self, directory):
        self.directory = Path(directory)
        self.sender = "reportes@jinja-rpt.invalid"

    def send(self, message):
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / f"{datetime.now():%Y%m%d-%H%M%S-%f}.eml"
        path.write_bytes(bytes(message))
        return str(path)


class SmtpDelivery:
    """Envía por SMTP con STARTTLS."""

    def __init__(self, host, sender, port=587, user=None, password=None):
        self.host = host
        self.sender = sender
        self.port = port
        self.user = user
        self.password = password

    def send(self, message):
        try:
            with smtplib.SMTP(self.host, self.port, timeout=30) as server:
                server.starttls(context=ssl.create_default_context())
                if self.user:
                    server.login(self.user, self.password)
                refused = server.send_message(message)
        except smtplib.SMTPAuthenticationError as error:
            raise PermanentDeliveryError(
                "El servidor rechazó el usuario o la contraseña SMTP."
            ) from error
        except (smtplib.SMTPException, OSError) as error:
            raise DeliveryError(f"Falló el envío SMTP: {error}") from error

        if refused:
            # Los demás destinatarios ya lo recibieron: no se reenvía.
            raise PermanentDeliveryError(
                f"Destinatarios rechazados: {', '.join(refused)}"
            )
        return f"smtp://{self.host}:{self.port}"


def delivery_from_env(outbox_dir, environ=None):
    environ = os.environ if environ is None else environ
    mode = environ.get("DELIVERY_MODE", "outbox")
    if mode == "outbox":
        return OutboxDelivery(outbox_dir)
    if mode != "smtp":
        raise ValueError("DELIVERY_MODE debe ser 'outbox' o 'smtp'.")

    missing = [name for name in ("SMTP_HOST", "SMTP_FROM") if not environ.get(name)]
    if missing:
        raise ValueError(f"Faltan variables de entorno: {', '.join(missing)}")
    return SmtpDelivery(
        host=environ["SMTP_HOST"],
        sender=environ["SMTP_FROM"],
        port=int(environ.get("SMTP_PORT", "587")),
        user=environ.get("SMTP_USER"),
        password=environ.get("SMTP_PASSWORD"),
    )
