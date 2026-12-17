"""Agente 4 (Notifier): Prepara borradores Human-in-the-Loop (vista previa en Fase 1, envío real en Fase 3)."""

from __future__ import annotations

from dataclasses import dataclass

from condo_ai.models.document import ExtractedDocument, TipoDocumento
from condo_ai.models.ledger import LedgerRow


@dataclass(frozen=True)
class NotificationDraft:
    """Contiene la solicitud de aprobación para la administradora y el mensaje sugerido para vecinos."""

    mensaje_administradora: str
    mensaje_vecinos: str


class NotifierAgent:
    """Genera mensajes claros para aprobación humana antes de enviar a vecinos."""

    def build_draft(self, row: LedgerRow, extracted: ExtractedDocument) -> NotificationDraft:
        monto_txt = f"{row.monto:,.2f} {row.moneda}"
        if row.tipo_documento == TipoDocumento.AVISO_CIRCULAR:
            admin_msg = (
                f"[Aprobación requerida] Nuevo aviso detectado para {row.condominio}: "
                f"'{row.concepto}' ({row.fecha_documento}). ¿Aprobamos el envío al grupo?"
            )
            neighbor_msg = (
                f"Hola vecinos de {row.condominio}.\n"
                f"{extracted.resumen_para_vecinos}\n"
                f"Documento disponible: {row.nombre_archivo_final}"
            )
        elif row.tipo_documento == TipoDocumento.COTIZACION:
            admin_msg = (
                f"[Aprobación requerida] Nueva cotización de proveedor ({row.proveedor_o_depto}) "
                f"en {row.condominio} por {monto_txt} - '{row.concepto}' (no suma como gasto). "
                f"¿Aprobamos compartirla con el comité/vecinos?"
            )
            neighbor_msg = (
                f"Hola vecinos de {row.condominio}.\n"
                f"{extracted.resumen_para_vecinos}\n"
                f"Cotización disponible: {row.nombre_archivo_final}"
            )
        elif row.tipo_documento == TipoDocumento.COMPROBANTE_PAGO:
            admin_msg = (
                f"[Aprobación requerida] Comprobante de pago de {row.proveedor_o_depto} "
                f"por {monto_txt} ({row.fecha_documento}). ¿Confirmamos acuse de recibido?"
            )
            neighbor_msg = (
                f"Hola {row.proveedor_o_depto}, confirmamos la recepción de tu comprobante por {monto_txt}. "
                f"Queda registrado con folio {row.id_registro}."
            )
        else:
            admin_msg = (
                f"[Aprobación requerida] Detecté este gasto ({row.categoria}) en {row.condominio} "
                f"por {monto_txt} - '{row.concepto}'. ¿Aprobamos el envío al grupo de vecinos?"
            )
            neighbor_msg = (
                f"Hola vecinos de {row.condominio}.\n"
                f"{extracted.resumen_para_vecinos}\n"
                f"Comprobante disponible: {row.nombre_archivo_final}"
            )

        return NotificationDraft(
            mensaje_administradora=admin_msg,
            mensaje_vecinos=neighbor_msg,
        )
