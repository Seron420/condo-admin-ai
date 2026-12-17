"""Interfaz abstracta para almacenamiento de archivos (Local / Google Drive)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class StorageItem:
    """Representa un archivo pendiente de procesar, agnóstico al origen."""

    identifier: str  # Ruta local en Fase 1, file_id de Drive en Fase 2
    name: str
    extension: str
    size_bytes: int
    sha256: str
    mime_type: str


class StorageAdapter(ABC):
    """Contrato común que implementan LocalStorageAdapter y (en Fase 2) GoogleDriveStorageAdapter."""

    @abstractmethod
    def list_pending(self) -> list[StorageItem]:
        """Lista archivos nuevos listos para procesar en la carpeta de entrada."""

    @abstractmethod
    def read_bytes(self, item: StorageItem) -> bytes:
        """Lee el contenido binario del archivo."""

    @abstractmethod
    def move_to_processed(
        self,
        item: StorageItem,
        condominio: str,
        periodo_mes: str,
        tipo_documento: str,
        new_filename: str,
    ) -> str:
        """Renombra y mueve el archivo a su carpeta definitiva. Devuelve la ruta o URL final."""

    @abstractmethod
    def move_to_review(self, item: StorageItem, reason_prefix: str) -> str:
        """Mueve el archivo a cuarentena para revisión manual. Devuelve la ruta o URL final."""
