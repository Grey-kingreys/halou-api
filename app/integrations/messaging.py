"""Ce fichier sert à envoyer les codes de confirmation par SMS ou par e-mail.

Démo (`SMS_PROVIDER=simulation`) : rien ne part, le message est journalisé et, hors production, le code est
renvoyé par l'API pour que l'écran puisse le pré-remplir (CHA-02 : « En démo, le code par SMS est simulé »).
Un vrai fournisseur (agrégateur SMS guinéen, SMTP) se branche ici sans toucher au reste.
"""

from app.core.config import settings
from app.core.constants import CodeChannel
from app.core.logging import get_logger


logger = get_logger(__name__)


def mask(channel: str, destination: str) -> str:
    """Masque un numéro ou une adresse pour l'afficher et le journaliser.

    Args:
        channel: sms ou email.
        destination: numéro E.164 ou adresse e-mail.

    Returns:
        Par exemple « +224 62• ••• •56 » ou « a•••@gmail.com ».
    """
    if channel == CodeChannel.EMAIL:
        name, _, domain = destination.partition("@")
        return f"{name[:1]}•••@{domain}"
    return f"{destination[:6]}•••••{destination[-2:]}"


async def send_code(channel: str, destination: str, code: str) -> bool:
    """Envoie un code de confirmation.

    Args:
        channel: sms ou email.
        destination: numéro E.164 ou adresse e-mail.
        code: code à 6 chiffres.

    Returns:
        True si le code est simulé (et peut donc être renvoyé par l'API hors production).
    """
    if settings.SMS_PROVIDER == "simulation":
        logger.info("code_simule", channel=channel, destination=mask(channel, destination))
        return True
    raise NotImplementedError(f"Fournisseur {settings.SMS_PROVIDER} non branché")  # pragma: no cover
