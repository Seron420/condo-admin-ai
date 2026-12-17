"""Interfaz abstracta para el registro auditable (Excel/CSV o Google Sheets)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from condo_ai.models.ledger import LedgerRow


class LedgerAdapter(ABC):
    """Contrato común para consultar duplicados y guardar registros contables."""

    @abstractmethod
    def find_by_hash(self, condominio: str, file_hash_sha256: str) -> Optional[str]:
        """Devuelve el id_registro existente si el mismo hash ya fue procesado; None si es nuevo."""

    @abstractmethod
    def find_logical_duplicate(
        self,
        condominio: str,
        fecha_documento: str,
        monto: float,
        proveedor_o_depto: str,
    ) -> Optional[str]:
        """Detecta posibles duplicados lógicos (misma fecha, monto y proveedor/depto)."""

    @abstractmethod
    def next_record_id(self, condominio: str, periodo_mes: str) -> str:
        """Genera el siguiente ID consecutivo auditable (ej. REG-202612-001)."""

    @abstractmethod
    def append_row(self, row: LedgerRow) -> tuple[str, str]:
        """Guarda la fila en el libro auditable. Devuelve rutas/identificadores actualizados."""
