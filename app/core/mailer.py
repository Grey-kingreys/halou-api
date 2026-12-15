"""Ce fichier sert à envoyer les emails de l'application (codes de confirmation) par SMTP.

Un seul point d'envoi : `send_email`. En développement, les messages arrivent dans Mailpit
(interface http://localhost:4125, SMTP localhost:4126). Bibliothèque : aiosmtplib (asynchrone, déjà une
dépendance du projet).
"""

from email.message import EmailMessage

import aiosmtplib

from app.core.config import settings
from app.core.exceptions import IntegrationError
from app.core.logging import get_logger


logger = get_logger(__name__)


async def send_email(to: str, subject: str, body: str) -> None:
    """Envoie un email texte.

    Args:
        to: adresse du destinataire.
        subject: objet du message.
        body: corps du message (texte brut).

    Raises:
        IntegrationError: SMTP non configuré, ou serveur injoignable ou qui refuse le message.
    """
    if not settings.SMTP_HOST:
        logger.error("smtp_non_configure")
        raise IntegrationError("L'envoi d'emails n'est pas configuré sur ce serveur.")
    message = EmailMessage()
    message["From"] = settings.SMTP_FROM
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    try:
        await aiosmtplib.send(
            message,
            hostname=settings.SMTP_HOST,
            port=settings.SMTP_PORT,
            username=settings.SMTP_USERNAME or None,
            password=settings.SMTP_PASSWORD or None,
            start_tls=settings.SMTP_STARTTLS,
            timeout=10,
        )
    except (aiosmtplib.SMTPException, OSError) as exc:
        logger.error("smtp_echec", error=str(exc))
        raise IntegrationError("L'email n'a pas pu être envoyé. Réessayez dans un instant.") from exc
