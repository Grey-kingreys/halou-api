"""Ce fichier sert à reconnaître et enregistrer les fichiers reçus (voix des contributeurs, médias publics).

Le format est reconnu aux premiers octets du fichier, jamais à son nom ni au type annoncé par le téléphone :
un fichier qui n'est pas un son (ou une image) est refusé. Les téléphones d'entrée de gamme envoient souvent
de l'AMR ou du 3GP : ces formats sont acceptés tels quels, la conversion se fera dans le pipeline de données.
"""

import hashlib
import secrets
from dataclasses import dataclass
from pathlib import Path

from fastapi import UploadFile
from fastapi.responses import FileResponse

from app.core.config import settings
from app.core.exceptions import ValidationError


_CHUNK = 64 * 1024

# Explicit audio types for every extension sniff_audio can store (plus .opus): the platform mimetypes table
# misses some (served as text/plain or octet-stream) and maps .webm and .3gp to video types
AUDIO_MIME_BY_EXTENSION = {
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
    ".webm": "audio/webm",
    ".m4a": "audio/mp4",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".flac": "audio/flac",
    ".amr": "audio/amr",
    ".3gp": "audio/3gpp",  # the platform table says video/3gpp: every 3gp stored here is a voice
}

# A voice never changes once stored, but it is private: browsers may keep it for a day, shared caches may not
VOICE_CACHE_CONTROL = "private, max-age=86400"


def audio_response(path: str, mime_type: str) -> FileResponse:
    """Serve a stored voice with a private one-day cache (FileResponse already sets ETag and Last-Modified).

    Args:
        path: file on disk.
        mime_type: stored audio type.

    Returns:
        The file response.
    """
    return FileResponse(path, media_type=mime_type, headers={"Cache-Control": VOICE_CACHE_CONTROL})


@dataclass(frozen=True)
class StoredFile:
    """Fichier écrit sur disque."""

    relative_path: str
    mime_type: str
    size_bytes: int
    sha256: str


def sniff_audio(head: bytes) -> tuple[str, str] | None:  # noqa: PLR0911 (une signature par format)
    """Reconnaît un format audio à ses premiers octets.

    Args:
        head: au moins les 16 premiers octets du fichier.

    Returns:
        (type MIME, extension), ou None si ce n'est pas un format audio accepté.
    """
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio/wav", "wav"
    if head[:4] == b"OggS":
        return "audio/ogg", "ogg"
    if head[:4] == b"\x1aE\xdf\xa3":
        return "audio/webm", "webm"
    if head[:4] == b"fLaC":
        return "audio/flac", "flac"
    if head[:6] == b"#!AMR\n":
        return "audio/amr", "amr"
    if head[4:8] == b"ftyp":
        brand = head[8:11]
        return ("audio/3gpp", "3gp") if brand == b"3gp" else ("audio/mp4", "m4a")
    if head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        return "audio/mpeg", "mp3"
    return None


def sniff_image(head: bytes) -> tuple[str, str] | None:
    """Reconnaît une image à ses premiers octets (JPEG, PNG, WebP).

    Args:
        head: au moins les 12 premiers octets du fichier.

    Returns:
        (type MIME, extension), ou None.
    """
    if head[:3] == b"\xff\xd8\xff":
        return "image/jpeg", "jpg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png", "png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp", "webp"
    return None


async def _write(upload: UploadFile, root: Path, subdir: str, name: str, kind: str, max_mb: int) -> StoredFile:
    """Écrit un fichier reçu par morceaux, en vérifiant format, taille et empreinte.

    Args:
        upload: fichier reçu.
        root: dossier racine de stockage.
        subdir: sous-dossier relatif (ex. « fuf/2026/12 »).
        name: nom du fichier sans extension.
        kind: « audio » ou « image ».
        max_mb: taille maximale en mégaoctets.

    Returns:
        Le fichier écrit.

    Raises:
        ValidationError: fichier vide, format non reconnu ou trop volumineux.
    """
    head = await upload.read(16)
    sniffed = sniff_audio(head) if kind == "audio" else sniff_image(head)
    if sniffed is None:
        accepted = "WAV, OGG, WebM, MP3, M4A, 3GP, AMR, FLAC" if kind == "audio" else "JPEG, PNG, WebP"
        raise ValidationError(
            f"Format de fichier non reconnu. Formats acceptés : {accepted}.", details={"field": "file"}
        )
    mime, ext = sniffed
    folder = root / subdir
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{name}.{ext}"
    digest = hashlib.sha256(head)
    size = len(head)
    limit = max_mb * 1024 * 1024
    tmp = target.with_suffix(f".{ext}.part")
    try:
        with tmp.open("wb") as out:
            out.write(head)
            while chunk := await upload.read(_CHUNK):
                size += len(chunk)
                if size > limit:
                    raise ValidationError(f"Fichier trop volumineux ({max_mb} Mo maximum).", details={"field": "file"})
                digest.update(chunk)
                out.write(chunk)
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    return StoredFile(str(target.relative_to(root)).replace("\\", "/"), mime, size, digest.hexdigest())


async def save_recording(upload: UploadFile, language_code: str, recording_id: str, year_month: str) -> StoredFile:
    """Enregistre une voix dans le stockage privé (jamais servi directement par Nginx).

    Args:
        upload: fichier audio reçu.
        language_code: langue (premier niveau de dossier).
        recording_id: identifiant de l'enregistrement (nom du fichier).
        year_month: « AAAA/MM » de réception.

    Returns:
        Le fichier écrit, chemin relatif à RECORDINGS_ROOT.
    """
    return await _write(
        upload,
        settings.RECORDINGS_ROOT,
        f"{language_code}/{year_month}",
        recording_id,
        "audio",
        settings.AUDIO_MAX_UPLOAD_MB,
    )


async def save_public_media(upload: UploadFile, kind: str, subdir: str) -> str:
    """Enregistre un média public (guide vocal, consigne audio, image) et renvoie son URL.

    Args:
        upload: fichier reçu.
        kind: « audio » ou « image ».
        subdir: sous-dossier (ex. « guides/fuf », « prompts »).

    Returns:
        L'URL publique, ex. « /media/guides/fuf/bienvenue-3fa9c1.ogg ».
    """
    stem = Path(upload.filename or kind).stem[:40] or kind
    safe_stem = "".join(c if c.isalnum() or c in "-_" else "-" for c in stem)
    stored = await _write(
        upload, settings.MEDIA_ROOT, subdir, f"{safe_stem}-{secrets.token_hex(3)}", kind, settings.MEDIA_MAX_UPLOAD_MB
    )
    return f"{settings.MEDIA_URL}/{stored.relative_path}"


def recording_file(relative_path: str) -> Path:
    """Chemin absolu d'une voix stockée, sans possibilité de sortir du dossier de stockage.

    Args:
        relative_path: chemin enregistré en base.

    Returns:
        Le chemin du fichier.

    Raises:
        ValidationError: chemin hors du stockage (donnée corrompue).
    """
    root = settings.RECORDINGS_ROOT.resolve()
    path = (root / relative_path).resolve()
    if root not in path.parents:
        raise ValidationError("Chemin de fichier invalide.")
    return path


def delete_recording_file(relative_path: str | None) -> None:
    """Supprime une voix du disque (retrait du consentement) ; absente, rien ne se passe.

    Args:
        relative_path: chemin enregistré en base.
    """
    if relative_path:
        recording_file(relative_path).unlink(missing_ok=True)
