"""Ce fichier sert à normaliser et masquer les numéros de téléphone et les adresses email des comptes Challenger."""

import re

from email_validator import EmailNotValidError, validate_email

from app.core.config import settings
from app.core.exceptions import ValidationError


_PHONE_PATTERN = re.compile(r"^\+\d{8,15}$")


def normalize_phone(raw: str) -> str:
    """Met un numéro au format international (+224620000000), sans espaces ni tirets.

    Un numéro sans « + » ni « 00 » reçoit l'indicatif par défaut (Guinée) ; un « 0 » de tête est retiré.

    Args:
        raw: numéro saisi.

    Returns:
        Le numéro normalisé.

    Raises:
        ValidationError: le numéro n'a pas 8 à 15 chiffres.
    """
    digits = re.sub(r"[\s().-]", "", raw)
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    elif not digits.startswith("+"):
        digits = f"+{settings.DEFAULT_PHONE_COUNTRY_CODE}{digits.lstrip('0')}"
    if not _PHONE_PATTERN.fullmatch(digits):
        raise ValidationError("Numéro de téléphone invalide.", details={"field": "phone"})
    return digits


def normalize_email(raw: str) -> str:
    """Met une adresse email en minuscules après vérification de sa forme.

    Args:
        raw: adresse saisie.

    Returns:
        L'adresse normalisée.

    Raises:
        ValidationError: adresse invalide.
    """
    try:
        return validate_email(raw, check_deliverability=False).normalized.lower()
    except EmailNotValidError as exc:
        raise ValidationError("Adresse email invalide.", details={"field": "email"}) from exc


def mask_phone(phone: str) -> str:
    """Masque un numéro pour l'afficher sans l'exposer (+224*******12).

    Args:
        phone: numéro normalisé.

    Returns:
        Les 4 premiers caractères et les 2 derniers, le reste remplacé par des étoiles.
    """
    return phone[:4] + "*" * max(len(phone) - 6, 1) + phone[-2:]


def mask_email(email: str) -> str:
    """Masque une adresse email (j***@kumakaan.gn).

    Args:
        email: adresse normalisée.

    Returns:
        La première lettre, trois étoiles et le domaine.
    """
    local, _, domain = email.partition("@")
    return f"{local[:1]}***@{domain}"
