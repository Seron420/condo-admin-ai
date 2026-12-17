"""Adaptadores de almacenamiento de documentos (Local en Fase 1, Google Drive en Fase 2)."""

from condo_ai.adapters.storage.base import StorageAdapter, StorageItem
from condo_ai.adapters.storage.local import LocalStorageAdapter, slugify

__all__ = ["LocalStorageAdapter", "StorageAdapter", "StorageItem", "slugify"]
