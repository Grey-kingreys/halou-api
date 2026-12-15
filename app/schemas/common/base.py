"""Ce fichier sert à définir les modèles de base, la pagination et les réponses simples de l'API.

Convention : l'API parle camelCase au frontend (`startsAt`, `coverImageUrl`), le code Python reste en
snake_case. Les schémas d'entrée acceptent les deux et refusent les champs inconnus.
"""

from typing import Any, ClassVar, Generic, TypeVar

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel


T = TypeVar("T")


class ORMModel(BaseModel):
    """Base des schémas de sortie : lecture depuis les objets ORM, sérialisation en camelCase."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True, alias_generator=to_camel)


def _strip_nul(value: Any) -> Any:
    """Retire récursivement le caractère NUL (\\u0000), que PostgreSQL refuse de stocker (texte et JSONB)."""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, dict):
        return {key: _strip_nul(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_strip_nul(item) for item in value]
    return value


class InputModel(BaseModel):
    """Base des schémas d'entrée : accepte snake_case et camelCase, refuse les champs inconnus.

    Protections communes : espaces de début et de fin retirés, caractère NUL retiré, et, pour les schémas de
    modification, refus d'un `null` explicite sur un champ obligatoire (déclaré dans `not_nullable`).
    """

    model_config = ConfigDict(
        populate_by_name=True, alias_generator=to_camel, extra="forbid", str_strip_whitespace=True
    )

    not_nullable: ClassVar[frozenset[str]] = frozenset()
    """Champs qui peuvent être omis dans une modification, mais pas mis à null (colonne NOT NULL)."""

    @model_validator(mode="before")
    @classmethod
    def _clean_input(cls, data: Any) -> Any:
        """Retire le caractère NUL de toutes les chaînes reçues, y compris dans les listes et objets imbriqués."""
        return _strip_nul(data)

    @model_validator(mode="after")
    def _refuse_null_on_required(self) -> "InputModel":
        """Refuse `null` sur un champ obligatoire envoyé explicitement (sinon : erreur 500 de la base)."""
        emptied = sorted(
            name for name in self.not_nullable if name in self.model_fields_set and getattr(self, name) is None
        )
        if emptied:
            names = ", ".join(to_camel(name) for name in emptied)
            raise ValueError(f"Ces champs ne peuvent pas être vidés : {names}.")
        return self


class Page(ORMModel, Generic[T]):
    """Page de résultats : éléments, total, offset et limit."""

    items: list[T]
    total: int = Field(description="Nombre total d'éléments, toutes pages confondues.")
    offset: int = 0
    limit: int = 12


class PaginationParams:
    """Dépendance de pagination (offset et limit bornés, 12 éléments par défaut)."""

    def __init__(self, offset: int = Query(0, ge=0, le=1_000_000), limit: int = Query(12, ge=1, le=100)) -> None:
        """Lit les paramètres de pagination de la requête.

        Args:
            offset: rang du premier élément (borné : au-delà, PostgreSQL refuse la valeur).
            limit: nombre maximal d'éléments (borné à 100).
        """
        self.offset = offset
        self.limit = limit


class Message(BaseModel):
    """Réponse textuelle simple (confirmation affichable telle quelle)."""

    message: str
