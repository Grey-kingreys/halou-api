"""Ce fichier sert à fabriquer les slugs d'URL à partir des titres (accents et apostrophes compris)."""

import re
import unicodedata


_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def slugify(value: str, max_length: int = 120) -> str:
    """Transforme un titre en identifiant d'URL lisible.

    Exemple : « Atelier : l'IA générative à N'Zérékoré » → « atelier-l-ia-generative-a-n-zerekore ».

    Args:
        value: texte source.
        max_length: longueur maximale du slug (coupé sur un tiret).

    Returns:
        Le slug, ou « contenu » si le texte ne contient aucun caractère utilisable.
    """
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii").lower()
    slug = _NON_ALNUM.sub("-", normalized).strip("-")
    if len(slug) > max_length:
        slug = slug[:max_length].rsplit("-", 1)[0]
    return slug or "contenu"
