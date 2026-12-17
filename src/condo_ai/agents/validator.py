"""Agente 3 (Validator): Verifica coherencia, duplicados, genera nombre estándar y fila contable."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from condo_ai.adapters.ledger.base import LedgerAdapter
from condo_ai.adapters.storage.base import StorageItem
from condo_ai.adapters.storage.local import slugify
from condo_ai.models.document import (
    EstadoConciliacion,
    EstadoNotificacion,
    EstadoValidacion,
    ExtractedDocument,
    TipoDocumento,
    TipoMovimiento,
)
from condo_ai.models.ledger import LedgerRow


@dataclass
class ValidationResult:
    """Resultado de la validación listo para mover el archivo y registrar en el libro."""

    approved: bool
    estado_validacion: EstadoValidacion
    condominio: str
    periodo_mes: str
    fecha_documento: str
    standard_filename: str
    review_prefix: str
    observaciones: str
    row: LedgerRow


class ValidatorAgent:
    """Valida reglas contables, coherencia y duplicados antes de mover o registrar."""

    def __init__(
        self,
        ledger: LedgerAdapter,
        condominio_default: str = "Residencial Demo",
        confianza_minima: float = 0.75,
        condominio_aliases: Optional[dict[str, str]] = None,
        strict_condominio: bool = False,
    ) -> None:
        self.ledger = ledger
        self.condominio_default = condominio_default
        self.confianza_minima = confianza_minima
        self.strict_condominio = strict_condominio
        self._alias_map: dict[str, str] = {}
        if condominio_aliases:
            for raw_alias, canonical in condominio_aliases.items():
                self._alias_map[slugify(raw_alias).lower()] = canonical

    def resolve_condominio(self, raw_name: Optional[str]) -> tuple[str, bool]:
        """Devuelve (nombre_canonico, es_reconocido). Si raw_name es None usa el default."""
        if not raw_name or not raw_name.strip():
            return self.condominio_default, True
        cleaned = raw_name.strip()
        if not self._alias_map:
            return cleaned, True
        key = slugify(cleaned).lower()
        if key in self._alias_map:
            return self._alias_map[key], True
        for alias_key, canonical in self._alias_map.items():
            if alias_key and (alias_key in key or key in alias_key):
                return canonical, True
        return cleaned, False

    def normalize_condominio(self, raw_name: Optional[str]) -> str:
        """Normaliza variantes (ej. 'CONDOMINIO PARQUE SUR A.C.') al nombre canónico del catálogo."""
        resolved, _ = self.resolve_condominio(raw_name)
        return resolved

    @staticmethod
    def _infer_movement_type(doc_type: TipoDocumento) -> TipoMovimiento:
        if doc_type in {TipoDocumento.GASTO_TICKET, TipoDocumento.FACTURA}:
            return TipoMovimiento.EGRESO
        if doc_type == TipoDocumento.COMPROBANTE_PAGO:
            return TipoMovimiento.INGRESO
        return TipoMovimiento.INFORMATIVO

    @staticmethod
    def _parse_date(raw_date: Optional[str]) -> tuple[str, bool]:
        if not raw_date:
            return datetime.now().strftime("%Y-%m-%d"), False
        try:
            parsed = datetime.strptime(raw_date.strip(), "%Y-%m-%d")
            return parsed.strftime("%Y-%m-%d"), True
        except ValueError:
            return datetime.now().strftime("%Y-%m-%d"), False

    @staticmethod
    def build_standard_filename(
        fecha_documento: str,
        concepto_corto: str,
        monto: float,
        moneda: str,
        extension: str,
        tipo_documento: TipoDocumento,
    ) -> str:
        """Genera un nombre estándar limpio SIN símbolo '$': YYYY-MM-DD_Concepto_MXN1850.50.pdf"""
        clean_concept = slugify(concepto_corto, max_len=45)
        clean_currency = slugify(moneda or "MXN", max_len=6).upper()
        if tipo_documento == TipoDocumento.AVISO_CIRCULAR or monto <= 0:
            return f"{fecha_documento}_{clean_concept}{extension}"
        return f"{fecha_documento}_{clean_concept}_{clean_currency}{monto:.2f}{extension}"

    def validate(
        self,
        item: StorageItem,
        extracted: ExtractedDocument,
        final_path_placeholder: str = "",
    ) -> ValidationResult:
        notes: list[str] = list(extracted.alertas_extraccion)
        condominio, condo_recognized = self.resolve_condominio(extracted.condominio)
        fecha_doc, date_ok = self._parse_date(extracted.fecha_documento)
        periodo_mes = fecha_doc[:7]

        # Determinar entidad principal (depto para pagos de vecinos, proveedor para gastos/facturas)
        if extracted.tipo_documento == TipoDocumento.COMPROBANTE_PAGO:
            entidad = extracted.unidad_o_depto or extracted.emisor_o_proveedor or "Sin_Depto"
        else:
            entidad = extracted.emisor_o_proveedor or extracted.unidad_o_depto or "Sin_Proveedor"

        referencia = extracted.referencia_bancaria or extracted.folio_o_uuid or ""
        tipo_movimiento = self._infer_movement_type(extracted.tipo_documento)
        estado_conciliacion = (
            EstadoConciliacion.PENDIENTE
            if extracted.tipo_documento == TipoDocumento.COMPROBANTE_PAGO
            else EstadoConciliacion.NO_APLICA
        )

        # 1. Revisión de duplicado exacto (SHA-256)
        exact_dup_id = self.ledger.find_by_hash(condominio, item.sha256)
        estado_validacion = EstadoValidacion.APROBADO
        review_prefix = "REV"

        if exact_dup_id:
            estado_validacion = EstadoValidacion.DUPLICADO_EXACTO
            review_prefix = "DUPLICADO"
            notes.append(f"Archivo idéntico ya registrado en {exact_dup_id}.")
        elif not extracted.es_legible:
            estado_validacion = EstadoValidacion.ILEGIBLE
            review_prefix = "ILEGIBLE"
            if extracted.motivo_ilegibilidad:
                notes.append(extracted.motivo_ilegibilidad)
        elif self.strict_condominio and not condo_recognized:
            estado_validacion = EstadoValidacion.REVISION_MANUAL
            review_prefix = "OTRO_CONDO"
            notes.append(
                f"Condominio o razón social no autorizada ('{extracted.condominio}'). "
                "No pertenece a los condominios configurados en config/condominios.yaml."
            )
        else:
            # 2. Reglas de coherencia y confianza
            needs_review = False
            if extracted.confianza < self.confianza_minima:
                needs_review = True
                notes.append(
                    f"Confianza IA ({extracted.confianza:.2f}) menor al umbral ({self.confianza_minima:.2f})."
                )
            if not date_ok:
                needs_review = True
                notes.append("Fecha no legible o inválida; se asignó la fecha actual provisional.")
            if extracted.tipo_documento == TipoDocumento.DESCONOCIDO:
                needs_review = True
                notes.append("Tipo de documento desconocido.")
            if extracted.tipo_documento in {
                TipoDocumento.GASTO_TICKET,
                TipoDocumento.FACTURA,
                TipoDocumento.COMPROBANTE_PAGO,
            } and extracted.monto <= 0:
                needs_review = True
                notes.append("Documento financiero con monto igual a 0.00.")

            # 3. Revisión de duplicado lógico
            logical_dup_id = self.ledger.find_logical_duplicate(
                condominio=condominio,
                fecha_documento=fecha_doc,
                monto=extracted.monto,
                proveedor_o_depto=entidad,
            )
            if logical_dup_id:
                estado_validacion = EstadoValidacion.DUPLICADO_POSIBLE
                review_prefix = "POSIBLE_DUP"
                notes.append(
                    f"Posible duplicado lógico de {logical_dup_id} (misma fecha, monto y proveedor/depto)."
                )
            elif needs_review:
                estado_validacion = EstadoValidacion.REVISION_MANUAL
                review_prefix = "REVISION"

        approved = estado_validacion == EstadoValidacion.APROBADO
        standard_filename = self.build_standard_filename(
            fecha_documento=fecha_doc,
            concepto_corto=extracted.concepto_corto,
            monto=extracted.monto,
            moneda=extracted.moneda,
            extension=item.extension,
            tipo_documento=extracted.tipo_documento,
        )

        record_id = self.ledger.next_record_id(condominio, periodo_mes)
        estado_notificacion = (
            EstadoNotificacion.PENDIENTE_APROBACION if approved else EstadoNotificacion.OMITIDO
        )
        observaciones = " | ".join(notes)

        row = LedgerRow(
            id_registro=record_id,
            fecha_procesamiento=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            periodo_mes=periodo_mes,
            condominio=condominio,
            tipo_documento=extracted.tipo_documento,
            tipo_movimiento=tipo_movimiento,
            fecha_documento=fecha_doc,
            categoria=extracted.categoria.value,
            proveedor_o_depto=entidad,
            concepto=extracted.concepto_corto,
            monto=round(extracted.monto, 2),
            moneda=(extracted.moneda or "MXN").upper(),
            medio_pago=extracted.medio_pago.value,
            referencia_o_folio=referencia,
            estado_validacion=estado_validacion,
            estado_conciliacion=estado_conciliacion,
            estado_notificacion=estado_notificacion,
            nombre_archivo_original=item.name,
            nombre_archivo_final=standard_filename if approved else item.name,
            ruta_o_url_archivo=final_path_placeholder,
            file_hash_sha256=item.sha256,
            confianza_ia=round(extracted.confianza, 2),
            observaciones=observaciones,
        )

        return ValidationResult(
            approved=approved,
            estado_validacion=estado_validacion,
            condominio=condominio,
            periodo_mes=periodo_mes,
            fecha_documento=fecha_doc,
            standard_filename=standard_filename,
            review_prefix=review_prefix,
            observaciones=observaciones,
            row=row,
        )
