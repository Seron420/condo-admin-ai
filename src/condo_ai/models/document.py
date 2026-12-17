"""Contratos de datos para la extracción multimodal con Gemini y estados del flujo."""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class TipoDocumento(str, Enum):
    GASTO_TICKET = "gasto_ticket"
    FACTURA = "factura"
    COMPROBANTE_PAGO = "comprobante_pago"
    AVISO_CIRCULAR = "aviso_circular"
    COTIZACION = "cotizacion"
    DESCONOCIDO = "desconocido"


class CategoriaDocumento(str, Enum):
    MANTENIMIENTO = "Mantenimiento"
    SERVICIOS_CFE_AGUA = "Servicios_CFE_Agua"
    LIMPIEZA = "Limpieza"
    SEGURIDAD = "Seguridad"
    CUOTA_ORDINARIA = "Cuota_Ordinaria"
    CUOTA_EXTRAORDINARIA = "Cuota_Extraordinaria"
    ADMINISTRATIVO = "Administrativo"
    AVISO = "Aviso"
    OTRO = "Otro"


class TipoMovimiento(str, Enum):
    EGRESO = "egreso"
    INGRESO = "ingreso"
    INFORMATIVO = "informativo"


class EstadoValidacion(str, Enum):
    APROBADO = "aprobado"
    REVISION_MANUAL = "revision_manual"
    DUPLICADO_EXACTO = "duplicado_exacto"
    DUPLICADO_POSIBLE = "duplicado_posible"
    ILEGIBLE = "ilegible"


class EstadoConciliacion(str, Enum):
    PENDIENTE = "pendiente"
    CONCILIADO = "conciliado"
    NO_APLICA = "no_aplica"


class EstadoNotificacion(str, Enum):
    PENDIENTE_APROBACION = "pendiente_aprobacion"
    APROBADO_ENVIO = "aprobado_envio"
    ENVIADO = "enviado"
    OMITIDO = "omitido"


class MedioPago(str, Enum):
    BANCO = "banco"
    EFECTIVO = "efectivo"
    NO_ESPECIFICADO = "no_especificado"


class ExtractedDocument(BaseModel):
    """Esquema JSON estricto que devuelve Gemini al analizar una imagen o PDF."""

    es_legible: bool = Field(
        description="True si el documento se puede leer con claridad; False si está borroso, cortado o corrupto."
    )
    motivo_ilegibilidad: Optional[str] = Field(
        default=None,
        description="Explicación breve solo si es_legible es False.",
    )
    tipo_documento: TipoDocumento = Field(
        description="Clasificación principal del documento."
    )
    confianza: float = Field(
        ge=0.0,
        le=1.0,
        description="Nivel de confianza global de la extracción entre 0.0 y 1.0.",
    )
    fecha_documento: Optional[str] = Field(
        default=None,
        description="Fecha impresa en el documento en formato estricto YYYY-MM-DD.",
    )
    condominio: Optional[str] = Field(
        default=None,
        description="Nombre del condominio si aparece explícitamente en el documento.",
    )
    unidad_o_depto: Optional[str] = Field(
        default=None,
        description="Número de casa, departamento o unidad (ej. 'Casa 05', 'Depto 302').",
    )
    emisor_o_proveedor: Optional[str] = Field(
        default=None,
        description="Nombre del proveedor, comercio, banco o entidad emisora.",
    )
    concepto_corto: str = Field(
        description="Descripción breve y clara (máximo 8 palabras) útil para renombrar el archivo."
    )
    categoria: CategoriaDocumento = Field(
        description="Categoría contable o administrativa correspondiente."
    )
    monto: float = Field(
        default=0.0,
        ge=0.0,
        description="Monto total numérico en moneda local. Usar 0.0 si es un aviso o circular sin monto.",
    )
    moneda: str = Field(
        default="MXN",
        description="Código de moneda ISO de 3 letras (ej. MXN, USD).",
    )
    medio_pago: MedioPago = Field(
        default=MedioPago.NO_ESPECIFICADO,
        description="Indica si el movimiento fue por 'banco' (SPEI, transferencia, tarjeta) o en 'efectivo' (caja chica/mano).",
    )
    referencia_bancaria: Optional[str] = Field(
        default=None,
        description="Clave de rastreo SPEI, número de autorización o referencia bancaria si existe.",
    )
    folio_o_uuid: Optional[str] = Field(
        default=None,
        description="Folio fiscal UUID de CFDI, número de factura o número de ticket si existe.",
    )
    resumen_para_vecinos: str = Field(
        description="Borrador breve, amable y profesional en español para informar a los vecinos."
    )
    alertas_extraccion: list[str] = Field(
        default_factory=list,
        description="Lista de advertencias detectadas al leer (ej. fecha ambigua, monto parcial, sello borroso).",
    )
