"""Adaptador de almacenamiento en Google Drive usando el CLI oficial `gdrive` (Fase 2)."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Iterable, Optional

from condo_ai.adapters.storage.base import StorageAdapter, StorageItem
from condo_ai.adapters.storage.local import DEFAULT_MIME_MAP, slugify

FOLDER_MIME = "application/vnd.google-apps.folder"
ID_REGEX = re.compile(r"\(ID:\s*([A-Za-z0-9_-]+)\)")


def _run_gdrive(args: list[str]) -> str:
    """Ejecuta un comando `gdrive` y devuelve stdout o lanza un error descriptivo."""
    result = subprocess.run(
        ["gdrive", *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Error ejecutando 'gdrive {' '.join(args)}': {result.stderr.strip() or result.stdout.strip()}"
        )
    return result.stdout.strip()


def _parse_created_id(output: str) -> str:
    match = ID_REGEX.search(output)
    if not match:
        raise RuntimeError(f"No se pudo extraer el ID de Google Drive de la salida: {output}")
    return match.group(1)


class GoogleDriveStorageAdapter(StorageAdapter):
    """Implementa StorageAdapter sobre carpetas reales de Google Drive."""

    def __init__(
        self,
        inbox_folder_id: str,
        processed_folder_id: str,
        review_folder_id: str,
        allowed_extensions: Iterable[str] = (".pdf", ".jpg", ".jpeg", ".png", ".webp"),
    ) -> None:
        if not inbox_folder_id or not processed_folder_id or not review_folder_id:
            raise ValueError(
                "Faltan IDs de carpetas de Google Drive (GDRIVE_INBOX_FOLDER_ID, "
                "GDRIVE_PROCESSED_FOLDER_ID, GDRIVE_REVIEW_FOLDER_ID)."
            )
        self.inbox_folder_id = inbox_folder_id
        self.processed_folder_id = processed_folder_id
        self.review_folder_id = review_folder_id
        self.allowed_extensions = {ext.lower() for ext in allowed_extensions}
        self._bytes_cache: dict[str, bytes] = {}
        self._folder_cache: dict[tuple[str, str], str] = {}

    def _download_bytes(self, file_id: str) -> bytes:
        if file_id in self._bytes_cache:
            return self._bytes_cache[file_id]
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_file = Path(tmpdir) / f"{file_id}.bin"
            _run_gdrive(["readonly", "download", file_id, "--out", str(tmp_file)])
            data = tmp_file.read_bytes()
        self._bytes_cache[file_id] = data
        return data

    def _ensure_subfolder(self, parent_id: str, folder_name: str) -> str:
        cache_key = (parent_id, folder_name)
        if cache_key in self._folder_cache:
            return self._folder_cache[cache_key]

        raw = _run_gdrive(["readonly", "ls", parent_id, "--json"])
        entries = json.loads(raw) if raw else []
        for entry in entries:
            if entry.get("mimeType") == FOLDER_MIME and entry.get("name") == folder_name:
                folder_id = entry["id"]
                self._folder_cache[cache_key] = folder_id
                return folder_id

        output = _run_gdrive(["mutate", "mkdir", folder_name, "--parent", parent_id])
        folder_id = _parse_created_id(output)
        self._folder_cache[cache_key] = folder_id
        return folder_id

    @staticmethod
    def _file_url(file_id: str) -> str:
        return f"https://drive.google.com/file/d/{file_id}/view"

    def list_pending(self) -> list[StorageItem]:
        raw = _run_gdrive(["readonly", "ls", self.inbox_folder_id, "--json"])
        entries = json.loads(raw) if raw else []
        items: list[StorageItem] = []

        for entry in sorted(entries, key=lambda e: e.get("name", "")):
            if entry.get("mimeType") == FOLDER_MIME:
                continue
            name: str = entry.get("name", "")
            ext = Path(name).suffix.lower()
            if ext not in self.allowed_extensions:
                continue

            file_id = entry["id"]
            file_bytes = self._download_bytes(file_id)
            sha256 = hashlib.sha256(file_bytes).hexdigest()
            mime_type = entry.get("mimeType") or DEFAULT_MIME_MAP.get(ext, "application/octet-stream")

            items.append(
                StorageItem(
                    identifier=file_id,
                    name=name,
                    extension=ext,
                    size_bytes=len(file_bytes),
                    sha256=sha256,
                    mime_type=mime_type,
                )
            )
        return items

    def read_bytes(self, item: StorageItem) -> bytes:
        return self._download_bytes(item.identifier)

    def move_to_processed(
        self,
        item: StorageItem,
        condominio: str,
        periodo_mes: str,
        tipo_documento: str,
        new_filename: str,
    ) -> str:
        condo_folder = self._ensure_subfolder(self.processed_folder_id, slugify(condominio))
        month_folder = self._ensure_subfolder(condo_folder, periodo_mes)
        type_folder = self._ensure_subfolder(month_folder, slugify(tipo_documento))

        _run_gdrive(["mutate", "rename", item.identifier, new_filename])
        _run_gdrive(["mutate", "mv", item.identifier, type_folder])
        self._bytes_cache.pop(item.identifier, None)
        return self._file_url(item.identifier)

    def move_to_review(self, item: StorageItem, reason_prefix: str) -> str:
        safe_prefix = slugify(reason_prefix, max_len=25)
        stem = slugify(Path(item.name).stem, max_len=50)
        dest_filename = f"{safe_prefix}_{stem}{item.extension}"

        _run_gdrive(["mutate", "rename", item.identifier, dest_filename])
        _run_gdrive(["mutate", "mv", item.identifier, self.review_folder_id])
        self._bytes_cache.pop(item.identifier, None)
        return self._file_url(item.identifier)
