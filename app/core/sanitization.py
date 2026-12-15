"""Ce fichier sert à nettoyer le contenu riche (HTML) saisi dans le back-office avant de l'enregistrer.

Seules les balises de mise en forme éditoriale sont conservées : aucun script, style, iframe ni attribut
d'événement (`onclick`…) ne peut atteindre le site public.
"""

import html

import nh3


ALLOWED_TAGS = {
    "p", "br", "strong", "em", "u", "s", "blockquote", "code", "pre",
    "h2", "h3", "h4", "ul", "ol", "li", "a", "img", "figure", "figcaption", "hr",
    "table", "thead", "tbody", "tr", "th", "td",
}  # fmt: skip

ALLOWED_ATTRIBUTES = {
    "a": {"href", "title"},
    "img": {"src", "alt", "title", "width", "height"},
    "th": {"colspan", "rowspan"},
    "td": {"colspan", "rowspan"},
}


def sanitize_html(content: str | None) -> str | None:
    """Nettoie un fragment HTML (balises et attributs autorisés uniquement, liens en rel=noopener).

    Args:
        content: HTML saisi (None accepté).

    Returns:
        Le HTML nettoyé, ou None.
    """
    if content is None:
        return None
    return nh3.clean(
        content,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer",
    )


def plain_text(value: str | None) -> str | None:
    """Retire toute balise d'un texte court (titre, résumé, nom).

    Args:
        value: texte saisi.

    Returns:
        Le texte sans balise, espaces de bord retirés.
    """
    if value is None:
        return None
    # nh3 échappe le texte (& → &amp;) : on le restitue tel quel, sans balise
    return html.unescape(nh3.clean(value, tags=set())).strip()
