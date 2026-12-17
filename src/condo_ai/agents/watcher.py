"""Agente 1 (Watcher): Detecta archivos nuevos en el almacenamiento configurado."""

from __future__ import annotations

import time
from typing import Callable

from condo_ai.adapters.storage.base import StorageAdapter, StorageItem


class WatcherAgent:
    """Monitorea la carpeta de entrada (local en Fase 1, Google Drive en Fase 2)."""

    def __init__(self, storage: StorageAdapter) -> None:
        self.storage = storage

    def scan_once(self) -> list[StorageItem]:
        """Devuelve todos los archivos pendientes en una sola pasada."""
        return self.storage.list_pending()

    def watch(
        self,
        on_batch: Callable[[list[StorageItem]], None],
        interval_seconds: int = 10,
    ) -> None:
        """Bucle continuo de monitoreo que ejecuta on_batch cuando aparecen archivos."""
        while True:
            items = self.scan_once()
            if items:
                on_batch(items)
            time.sleep(interval_seconds)
