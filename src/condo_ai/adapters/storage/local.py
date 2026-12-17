"""Adaptador de almacenamiento en sistema de archivos local (Fase 1 - MVP)."""

from __future__ import annotations

import hashlib
import mimetypes
import re
import shutil
import unicodedata
from pathlib import Path
from typing import Iterable

from condo_ai.adapters.storage.base import StorageAdapter, StorageItem

DEFAULT_MIME_MAP = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


def slugify(text: str, max_len: int = 60) -> str:
    """Normaliza un texto para nombres de archivo y carpetas seguros (sin acentos ni símbolos)."""
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", ascii_text).strip("_")
    if not cleaned:
        return "sin_nombre"
    return cleaned[:max_len].rstrip("_")


def compute_sha256(path: Path) -> str:
    """Calcula la huella SHA-256 de un archivo local por bloques."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


class LocalStorageAdapter(StorageAdapter):
    """Gestiona carpetas locales simulando el comportamiento de Google Drive."""

    def __init__(
        self,
        inbox_dir: Path,
        processed_dir: Path,
        review_dir: Path,
        allowed_extensions: Iterable[str] = (".pdf", ".jpg", ".jpeg", ".png", ".webp"),
    ) -> None:
        self.inbox_dir = Path(inbox_dir)
        self.processed_dir = Path(processed_dir)
        self.review_dir = Path(review_dir)
        self.allowed_extensions = {ext.lower() for ext in allowed_extensions}

        for directory in (self.inbox_dir, self.processed_dir, self.review_dir):
            directory.mkdir(parents=True, exist_ok=True)

    def list_pending(self) -> list[StorageItem]:
        items: list[StorageItem] = []
        for path in sorted(self.inbox_dir.iterdir()):
            if not path.is_file() or path.name.startswith("."):
                continue
            ext = path.suffix.lower()
            if ext not in self.allowed_extensions:
                continue
            mime_type = DEFAULT_MIME_MAP.get(ext) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            items.append(
                StorageItem(
                    identifier=str(path.resolve()),
                    name=path.name,
                    extension=ext,
                    size_bytes=path.stat().st_size,
                    sha256=compute_sha256(path),
                    mime_type=mime_type,
                )
            )
        return items

    def read_bytes(self, item: StorageItem) -> bytes:
        return Path(item.identifier).read_bytes()

    def _resolve_unique_path(self, target_dir: Path, filename: str) -> Path:
        target_dir.mkdir(parents=True, exist_ok=True)
        candidate = target_dir / filename
        if not candidate.exists():
            return candidate
        stem = candidate.stem
        suffix = candidate.suffix
        counter = 2
        while True:
            numbered = target_dir / f"{stem}_{counter}{suffix}"
            if not numbered.exists():
                return numbered
            counter += 1

    def move_to_processed(
        self,
        item: StorageItem,
        condominio: str,
        periodo_mes: str,
        tipo_documento: str,
        new_filename: str,
    ) -> str:
        dest_dir = self.processed_dir / slugify(condominio) / periodo_mes / slugify(tipo_documento)
        dest_path = self._resolve_unique_path(dest_dir, new_filename)
        shutil.move(item.identifier, str(dest_path))
        return str(dest_path.resolve())

    def move_to_review(self, item: StorageItem, reason_prefix: str) -> str:
        safe_prefix = slugify(reason_prefix, max_len=25)
        stem = slugify(Path(item.name).stem, max_len=50)
        dest_filename = f"{safe_prefix}_{stem}{item.extension}"
        dest_path = self._resolve_unique_path(self.review_dir, dest_filename)
        shutil.move(item.identifier, str(dest_path))
        return str(dest_path.resolve())
