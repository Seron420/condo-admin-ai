"""Esquema de fila del registro auditable (CSV / Excel / futuro Google Sheets)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from condo_ai.models.document import (
    EstadoConciliacion,
    EstadoNotificacion,
    EstadoValidacion,
    TipoDocumento,
    TipoMovimiento,
)

LEDGER_COLUMNS: list[str] = [
    "id_registro",
    "fecha_procesamiento",
    "periodo_mes",
    "condominio",
    "tipo_documento",
    "tipo_movimiento",
    "fecha_documento",
    "categoria",
    "proveedor_o_depto",
    "concepto",
    "monto",
    "moneda",
    "medio_pago",
    "referencia_o_folio",
    "estado_validacion",
    "estado_conciliacion",
    "estado_notificacion",
    "nombre_archivo_original",
    "nombre_archivo_final",
    "ruta_o_url_archivo",
    "file_hash_sha256",
    "confianza_ia",
    "observaciones",
]


class LedgerRow(BaseModel):
    """Fila estandarizada del libro de registro auditable."""

    id_registro: str
    fecha_procesamiento: str
    periodo_mes: str
    condominio: str
    tipo_documento: TipoDocumento
    tipo_movimiento: TipoMovimiento
    fecha_documento: str
    categoria: str
    proveedor_o_depto: str
    concepto: str
    monto: float = Field(ge=0.0)
    moneda: str = "MXN"
    medio_pago: str = "no_especificado"
    referencia_o_folio: str = ""
    estado_validacion: EstadoValidacion
    estado_conciliacion: EstadoConciliacion
    estado_notificacion: EstadoNotificacion
    nombre_archivo_original: str
    nombre_archivo_final: str
    ruta_o_url_archivo: str
    file_hash_sha256: str
    confianza_ia: float = Field(ge=0.0, le=1.0)
    observaciones: str = ""

    def to_ordered_dict(self) -> dict[str, Any]:
        """Devuelve la fila con las columnas en el orden exacto de LEDGER_COLUMNS."""
        raw = self.model_dump(mode="json")
        return {col: raw[col] for col in LEDGER_COLUMNS}
