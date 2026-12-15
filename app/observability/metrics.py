"""Ce fichier sert à déclarer les métriques Prometheus exposées sur /metrics."""

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest


# --- HTTP -----------------------------------------------------------------
HTTP_REQUESTS_TOTAL = Counter("kumakaan_http_requests_total", "Requêtes HTTP", ["method", "path", "status"])
HTTP_REQUEST_DURATION = Histogram(
    "kumakaan_http_request_duration_seconds",
    "Durée des requêtes HTTP",
    ["method", "path"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.3, 0.5, 1, 2.5, 5),
)

# --- Collecte ---------------------------------------------------------------
RECORDINGS_TOTAL = Counter(
    "kumakaan_recordings_total", "Enregistrements reçus", ["language", "result"]
)  # result : accepte | deja_recu | refuse
VALIDATIONS_TOTAL = Counter("kumakaan_validations_total", "Écoutes de validation reçues", ["vote", "result"])


def render_metrics() -> tuple[bytes, str]:
    """Sérialise toutes les métriques au format texte Prometheus.

    Returns:
        (contenu, type MIME).
    """
    return generate_latest(), CONTENT_TYPE_LATEST
