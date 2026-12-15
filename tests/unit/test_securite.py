"""Tests unitaires du hachage des mots de passe (sans base, sans HTTP)."""

import re

from app.core import security
from tests.conftest import PRODUCTION_HASHER


def test_production_hashing_cost_is_not_weakened() -> None:
    """Le réglage réel d'Argon2 reste fort (recommandation OWASP : au moins 19 Mio et 2 passes).

    Les tests tournent avec un Argon2 allégé (voir conftest.py) : ce test garantit que l'allègement ne touche
    jamais le code de l'application.
    """
    encoded = PRODUCTION_HASHER.hash("Un-Mot-De-Passe-2026")
    params = dict(re.findall(r"([mtp])=(\d+)", encoded))
    assert encoded.startswith("$argon2id$")
    assert int(params["m"]) >= 19 * 1024 and int(params["t"]) >= 2


def test_hash_is_salted_and_verifiable() -> None:
    """Deux hachages du même mot de passe diffèrent (sel aléatoire) et se vérifient tous les deux."""
    first, second = security.hash_password("Secret-2026"), security.hash_password("Secret-2026")
    assert first != second
    assert security.verify_password("Secret-2026", first) and security.verify_password("Secret-2026", second)
    assert not security.verify_password("secret-2026", first)


def test_corrupted_hash_is_refused_without_crashing() -> None:
    """Un hachage illisible en base refuse la connexion au lieu de provoquer une erreur 500."""
    assert security.verify_password("Secret-2026", "pas-un-hachage") is False
