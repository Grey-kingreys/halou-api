"""Ce fichier sert à désigner « la même personne » : un compte Challenger (tous ses téléphones) ou un seul téléphone."""

from typing import Any

from sqlalchemy import select

from app.database.models.collection.contributor import Contributor


def same_person(column: Any, contributor: Contributor) -> Any:
    """Condition SQL : `column` (an id of contributor) belongs to the same person as `contributor`.

    A Challenger is the account (all its devices, one subquery); without an account, the device alone.
    """
    if contributor.account_id:
        return column.in_(select(Contributor.id).where(Contributor.account_id == contributor.account_id))
    return column == contributor.id
