"""Agente 2 (Extractor): Lee imágenes y PDFs con Gemini multimodal y devuelve JSON estricto."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date
from typing import Optional

from google import genai
from google.genai import types

from condo_ai.adapters.storage.base import StorageItem
from condo_ai.models.document import (
    CategoriaDocumento,
    ExtractedDocument,
    TipoDocumento,
)

SYSTEM_PROMPT = """Eres un asistente experto en contabilidad y administración de condominios en México.
Analiza el documento adjunto (imagen o PDF) y extrae exactamente los datos solicitados en el esquema JSON.

Reglas estrictas:
1. Si el documento está borroso, cortado, vacío o ilegible, marca es_legible=false y explica el motivo en motivo_ilegibilidad.
2. Clasifica tipo_documento con precisión:
   - gasto_ticket: ticket de compra, nota de remisión o recibo simple de gasto ya pagado.
   - factura: factura fiscal (CFDI) o recibo oficial de servicio (CFE, agua, internet, póliza).
   - comprobante_pago: transferencia SPEI, depósito o comprobante de pago de cuota de un vecino.
   - aviso_circular: comunicado, circular, reglamento o aviso general para vecinos (monto debe ser 0.0).
   - cotizacion: presupuesto, cotización o propuesta económica de un proveedor (aún no pagada; extrae su monto pero NO la clasifiques como gasto_ticket ni factura).
   - desconocido: si no corresponde a ninguna categoría anterior.
3. Fecha: conviértela siempre a formato YYYY-MM-DD. Si no aparece fecha legible, devuelve null y agrega una alerta en alertas_extraccion.
4. Monto: extrae el importe total pagado o facturado como número decimal sin símbolos de moneda. En avisos usa 0.0.
5. Para comprobante_pago, prioriza identificar unidad_o_depto (ej. "Casa 05" o "Depto 302") y referencia_bancaria (clave de rastreo SPEI).
6. Para factura, extrae el folio_o_uuid (UUID fiscal si es CFDI) y emisor_o_proveedor.
7. Identifica medio_pago: usa "banco" si menciona SPEI, transferencia, depósito bancario, tarjeta o cheque; usa "efectivo" si menciona efectivo, caja chica o pago en mano; si no es posible saberlo, usa "no_especificado".
8. concepto_corto debe ser claro y conciso (3 a 7 palabras) porque se usará para renombrar el archivo.
9. resumen_para_vecinos debe ser un mensaje corto, claro y profesional en español listo para compartirse con el condominio.
10. Sé honesto con confianza (0.0 a 1.0): si hay dudas en monto, fecha o legibilidad, baja la confianza por debajo de 0.70.
"""


class BaseExtractorAgent(ABC):
    """Interfaz común para el extractor real (Gemini) y el extractor simulado (pruebas)."""

    @abstractmethod
    def extract(self, item: StorageItem, file_bytes: bytes) -> ExtractedDocument:
        """Analiza el contenido binario del archivo y devuelve un ExtractedDocument validado."""


class GeminiExtractorAgent(BaseExtractorAgent):
    """Implementación real usando el SDK oficial google-genai con Structured Outputs."""

    def __init__(
        self,
        api_key: str,
        model_name: str = "gemini-3.5-flash-lite",
        condominio_default: Optional[str] = None,
    ) -> None:
        if not api_key or api_key == "tu_api_key_de_gemini_aqui":
            raise ValueError(
                "Falta configurar GEMINI_API_KEY en el archivo .env. "
                "Copia .env.example a .env y coloca tu clave de Google AI Studio."
            )
        self.client = genai.Client(api_key=api_key)
        self.model_name = model_name
        self.condominio_default = condominio_default

    def extract(self, item: StorageItem, file_bytes: bytes) -> ExtractedDocument:
        import time

        user_hint = (
            f"Nombre original del archivo: {item.name}. "
            f"Condominio por defecto si no aparece en el documento: {self.condominio_default or 'No especificado'}."
        )
        last_error: Optional[Exception] = None
        response = None
        for attempt in range(1, 4):
            try:
                response = self.client.models.generate_content(
                    model=self.model_name,
                    contents=[
                        types.Part.from_bytes(data=file_bytes, mime_type=item.mime_type),
                        user_hint,
                    ],
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_PROMPT,
                        response_mime_type="application/json",
                        response_schema=ExtractedDocument,
                        temperature=0.1,
                    ),
                )
                break
            except Exception as exc:
                last_error = exc
                msg = str(exc)
                if ("503" in msg or "429" in msg or "UNAVAILABLE" in msg) and attempt < 3:
                    time.sleep(3 * attempt)
                    continue
                raise

        if response is None and last_error is not None:
            raise last_error
        if not response.text:
            return ExtractedDocument(
                es_legible=False,
                motivo_ilegibilidad="Gemini no devolvió contenido para este archivo.",
                tipo_documento=TipoDocumento.DESCONOCIDO,
                confianza=0.0,
                concepto_corto="Documento sin respuesta",
                categoria=CategoriaDocumento.OTRO,
                monto=0.0,
                resumen_para_vecinos="No fue posible leer el documento automáticamente.",
                alertas_extraccion=["Respuesta vacía del modelo"],
            )
        return ExtractedDocument.model_validate_json(response.text)


class MockExtractorAgent(BaseExtractorAgent):
    """Extractor simulado para probar el flujo completo sin consumir cuota de API."""

    def __init__(self, condominio_default: str = "Residencial Demo") -> None:
        self.condominio_default = condominio_default

    def extract(self, item: StorageItem, file_bytes: bytes) -> ExtractedDocument:
        lower_name = item.name.lower()
        today = date.today().isoformat()

        if "borroso" in lower_name or "ilegible" in lower_name:
            return ExtractedDocument(
                es_legible=False,
                motivo_ilegibilidad="Imagen borrosa detectada (modo simulación).",
                tipo_documento=TipoDocumento.DESCONOCIDO,
                confianza=0.2,
                fecha_documento=None,
                condominio=self.condominio_default,
                concepto_corto="Documento ilegible",
                categoria=CategoriaDocumento.OTRO,
                monto=0.0,
                resumen_para_vecinos="Documento enviado a revisión manual por baja legibilidad.",
                alertas_extraccion=["Imagen borrosa"],
            )

        if "spei" in lower_name or "pago" in lower_name:
            return ExtractedDocument(
                es_legible=True,
                tipo_documento=TipoDocumento.COMPROBANTE_PAGO,
                confianza=0.96,
                fecha_documento=today,
                condominio=self.condominio_default,
                unidad_o_depto="Depto 302",
                emisor_o_proveedor="BBVA SPEI",
                concepto_corto="Cuota mantenimiento diciembre",
                categoria=CategoriaDocumento.CUOTA_ORDINARIA,
                monto=2500.00,
                moneda="MXN",
                referencia_bancaria="SPEI-MOCK-998877",
                resumen_para_vecinos="Se recibió el comprobante de pago de cuota de Depto 302 por $2,500.00 MXN.",
            )

        if "aviso" in lower_name or "circular" in lower_name:
            return ExtractedDocument(
                es_legible=True,
                tipo_documento=TipoDocumento.AVISO_CIRCULAR,
                confianza=0.94,
                fecha_documento=today,
                condominio=self.condominio_default,
                emisor_o_proveedor="Administración",
                concepto_corto="Aviso fumigacion areas comunes",
                categoria=CategoriaDocumento.AVISO,
                monto=0.0,
                moneda="MXN",
                resumen_para_vecinos="Estimados vecinos, ya está disponible el aviso sobre fumigación de áreas comunes.",
            )

        if "factura" in lower_name or "cfe" in lower_name:
            return ExtractedDocument(
                es_legible=True,
                tipo_documento=TipoDocumento.FACTURA,
                confianza=0.97,
                fecha_documento="2026-12-03",
                condominio=self.condominio_default,
                emisor_o_proveedor="CFE Suministrador de Servicios Básicos",
                concepto_corto="Energia electrica areas comunes",
                categoria=CategoriaDocumento.SERVICIOS_CFE_AGUA,
                monto=4320.00,
                moneda="MXN",
                folio_o_uuid="9F8E7D6C-5B4A-3210-ABCD-1234567890EF",
                resumen_para_vecinos="Se registró la factura de CFE de áreas comunes por $4,320.00 MXN.",
            )

        return ExtractedDocument(
            es_legible=True,
            tipo_documento=TipoDocumento.GASTO_TICKET,
            confianza=0.93,
            fecha_documento=today,
            condominio=self.condominio_default,
            emisor_o_proveedor="Ferretería El Clavo",
            concepto_corto="Reparacion bomba de agua",
            categoria=CategoriaDocumento.MANTENIMIENTO,
            monto=1850.50,
            moneda="MXN",
            folio_o_uuid="TICKET-4421",
            resumen_para_vecinos="Se registró el gasto de reparación de bomba de agua por $1,850.50 MXN.",
        )
