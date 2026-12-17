"""Servicio Comparador Automático de Cotizaciones de Proveedores con Gemini multimodal."""

from __future__ import annotations

import csv
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from google import genai
from google.genai import types
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, Field

from condo_ai.adapters.storage.gdrive import _run_gdrive
from condo_ai.adapters.storage.local import DEFAULT_MIME_MAP, slugify

HEADER_FILL = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
HEADER_FONT = Font(color="FFFFFF", bold=True)
WINNER_FILL = PatternFill(start_color="D9EAD3", end_color="D9EAD3", fill_type="solid")

DRIVE_ID_REGEX = re.compile(r"/d/([A-Za-z0-9_-]+)")

QUOTE_SYSTEM_PROMPT = """Eres un especialista en compras y administración de condominios en México.
Analiza la cotización adjunta (PDF o imagen) y extrae con precisión los campos clave para compararla contra otros proveedores.
Si un dato (como garantía, tiempo de ejecución o condiciones de pago) no aparece en el documento, escribe 'No especificada'."""

RECOMMENDATION_PROMPT = """Eres un asesor de compras para el Comité de Vigilancia de un condominio.
Recibirás una lista en JSON con cotizaciones ya extraídas de distintos proveedores.
Devuelve una recomendación ejecutiva breve, clara y objetiva en español indicando:
1. Qué proveedor conviene más (equilibrando precio total, garantía, alcance y condiciones de pago).
2. Diferencia exacta de precio entre la opción más económica y la más cara.
3. Qué preguntas o puntos debe confirmar la administradora antes de contratar (ej. garantías o exclusiones)."""


class QuoteDetail(BaseModel):
    """Datos estructurados extraídos de una cotización de proveedor."""

    proveedor: str = Field(description="Nombre o razón social del proveedor.")
    concepto_principal: str = Field(description="Servicio o trabajo cotizado en 4-8 palabras.")
    alcance_y_materiales: str = Field(description="Resumen claro de qué trabajos y materiales incluye.")
    superficie_o_cantidad: str = Field(default="No especificada", description="Área, unidades o volumen cotizado.")
    subtotal: float = Field(default=0.0, ge=0.0)
    iva: float = Field(default=0.0, ge=0.0)
    monto_total: float = Field(ge=0.0, description="Precio total con IVA incluido.")
    moneda: str = Field(default="MXN")
    garantia: str = Field(default="No especificada", description="Tiempo y cobertura de garantía.")
    tiempo_ejecucion: str = Field(default="No especificado", description="Plazo estimado de obra/entrega.")
    condiciones_pago: str = Field(default="No especificadas", description="Anticipo, parcialidades o crédito.")
    vigencia: str = Field(default="No especificada", description="Vigencia de la cotización.")
    exclusiones_o_riesgos: list[str] = Field(
        default_factory=list,
        description="Gastos no incluidos, letras chiquitas o datos faltantes relevantes.",
    )


class RecommendationOutput(BaseModel):
    """Recomendación estructurada generada al comparar múltiples cotizaciones."""

    proveedor_recomendado: str
    resumen_ejecutivo: str
    puntos_a_confirmar: list[str] = Field(default_factory=list)


@dataclass
class QuoteComparisonReport:
    condominio: str
    periodo_mes: str
    filtro: str
    quotes: list[QuoteDetail]
    file_urls: list[str]
    ahorro_maximo: float
    porcentaje_ahorro: float
    recommendation: RecommendationOutput


class QuoteComparatorService:
    """Lee múltiples cotizaciones con Gemini, las compara y genera un Excel + recomendación."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model_name: str = "gemini-3.5-flash-lite",
    ) -> None:
        self.api_key = api_key
        self.model_name = model_name
        self._client = genai.Client(api_key=api_key) if api_key else None

    def _call_with_retry(self, contents: list, config: types.GenerateContentConfig) -> str:
        if not self._client:
            raise ValueError("Falta configurar GOOGLE_API_KEY / GEMINI_API_KEY para analizar cotizaciones.")
        last_error: Optional[Exception] = None
        for attempt in range(1, 4):
            try:
                resp = self._client.models.generate_content(
                    model=self.model_name,
                    contents=contents,
                    config=config,
                )
                return resp.text or ""
            except Exception as exc:
                last_error = exc
                msg = str(exc)
                if ("503" in msg or "429" in msg or "UNAVAILABLE" in msg) and attempt < 3:
                    time.sleep(3 * attempt)
                    continue
                raise
        raise last_error or RuntimeError("No se obtuvo respuesta de Gemini.")

    def extract_quote(self, file_bytes: bytes, mime_type: str, filename: str) -> QuoteDetail:
        text = self._call_with_retry(
            contents=[
                types.Part.from_bytes(data=file_bytes, mime_type=mime_type),
                f"Archivo de cotización: {filename}",
            ],
            config=types.GenerateContentConfig(
                system_instruction=QUOTE_SYSTEM_PROMPT,
                response_mime_type="application/json",
                response_schema=QuoteDetail,
                temperature=0.1,
            ),
        )
        return QuoteDetail.model_validate_json(text)

    def build_recommendation(self, quotes: list[QuoteDetail]) -> RecommendationOutput:
        if not quotes:
            return RecommendationOutput(
                proveedor_recomendado="Ninguno",
                resumen_ejecutivo="No se encontraron cotizaciones para comparar.",
            )
        if len(quotes) == 1:
            q = quotes[0]
            return RecommendationOutput(
                proveedor_recomendado=q.proveedor,
                resumen_ejecutivo=(
                    f"Solo se encontró una cotización ({q.proveedor} por {q.monto_total:,.2f} {q.moneda}). "
                    "Se recomienda recabar al menos 2 cotizaciones adicionales antes de adjudicar."
                ),
            )
        if not self._client:
            cheapest = min(quotes, key=lambda q: q.monto_total)
            return RecommendationOutput(
                proveedor_recomendado=cheapest.proveedor,
                resumen_ejecutivo=(
                    f"La opción más económica es {cheapest.proveedor} con {cheapest.monto_total:,.2f} {cheapest.moneda}."
                ),
            )

        serialized = "\n".join(q.model_dump_json() for q in quotes)
        text = self._call_with_retry(
            contents=[f"Cotizaciones a comparar:\n{serialized}"],
            config=types.GenerateContentConfig(
                system_instruction=RECOMMENDATION_PROMPT,
                response_mime_type="application/json",
                response_schema=RecommendationOutput,
                temperature=0.2,
            ),
        )
        return RecommendationOutput.model_validate_json(text)

    def compare_details(
        self,
        condominio: str,
        periodo_mes: str,
        quotes: list[QuoteDetail],
        file_urls: Optional[list[str]] = None,
        filtro: str = "",
    ) -> QuoteComparisonReport:
        urls = file_urls or [""] * len(quotes)
        totals = [q.monto_total for q in quotes if q.monto_total > 0]
        if len(totals) >= 2:
            max_p, min_p = max(totals), min(totals)
            ahorro = round(max_p - min_p, 2)
            pct = round((ahorro / max_p) * 100, 1) if max_p > 0 else 0.0
        else:
            ahorro, pct = 0.0, 0.0

        recommendation = self.build_recommendation(quotes)
        return QuoteComparisonReport(
            condominio=condominio,
            periodo_mes=periodo_mes,
            filtro=filtro,
            quotes=quotes,
            file_urls=urls,
            ahorro_maximo=ahorro,
            porcentaje_ahorro=pct,
            recommendation=recommendation,
        )

    def find_quote_rows(
        self,
        ledger_csv_path: Path,
        periodo_mes: Optional[str] = None,
        keyword_filter: str = "",
    ) -> list[dict[str, str]]:
        """Encuentra filas de cotizaciones en el CSV auditable filtrando opcionalmente por palabra clave."""
        if not Path(ledger_csv_path).exists():
            return []
        kw = keyword_filter.strip().lower()
        matches: list[dict[str, str]] = []
        with Path(ledger_csv_path).open("r", encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                if row.get("estado_validacion") != "aprobado":
                    continue
                if periodo_mes and row.get("periodo_mes") != periodo_mes:
                    continue
                is_quote = (
                    row.get("tipo_documento") == "cotizacion"
                    or "cotizac" in (row.get("concepto") or "").lower()
                    or "cotizac" in (row.get("nombre_archivo_original") or "").lower()
                )
                if not is_quote:
                    continue
                if kw:
                    haystack = (
                        f"{row.get('concepto', '')} {row.get('proveedor_o_depto', '')} "
                        f"{row.get('nombre_archivo_final', '')}"
                    ).lower()
                    if kw not in haystack:
                        continue
                matches.append(row)
        return matches

    def compare_from_ledger(
        self,
        condominio: str,
        periodo_mes: str,
        ledger_csv_path: Path,
        keyword_filter: str = "",
    ) -> QuoteComparisonReport:
        """Descarga/lee las cotizaciones encontradas en el libro y ejecuta la comparación con Gemini."""
        import tempfile

        rows = self.find_quote_rows(ledger_csv_path, periodo_mes=periodo_mes, keyword_filter=keyword_filter)
        quotes: list[QuoteDetail] = []
        urls: list[str] = []

        with tempfile.TemporaryDirectory() as tmpdir:
            for row in rows:
                loc = row.get("ruta_o_url_archivo", "")
                filename = row.get("nombre_archivo_final") or row.get("nombre_archivo_original") or "cotizacion.pdf"
                ext = Path(filename).suffix.lower()
                mime_type = DEFAULT_MIME_MAP.get(ext, "application/pdf")

                if loc.startswith("http"):
                    m = DRIVE_ID_REGEX.search(loc)
                    if not m:
                        continue
                    file_id = m.group(1)
                    tmp_file = Path(tmpdir) / f"{file_id}{ext or '.pdf'}"
                    _run_gdrive(["readonly", "download", file_id, "--out", str(tmp_file)])
                    file_bytes = tmp_file.read_bytes()
                else:
                    local_path = Path(loc)
                    if not local_path.exists():
                        continue
                    file_bytes = local_path.read_bytes()

                detail = self.extract_quote(file_bytes, mime_type, filename)
                quotes.append(detail)
                urls.append(loc)

        return self.compare_details(
            condominio=condominio,
            periodo_mes=periodo_mes,
            quotes=quotes,
            file_urls=urls,
            filtro=keyword_filter,
        )

    def export_excel(self, report: QuoteComparisonReport, output_dir: Path) -> Path:
        """Exporta el cuadro comparativo de cotizaciones y la recomendación ejecutiva a Excel."""
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        suffix = f"_{slugify(report.filtro, max_len=20)}" if report.filtro else ""
        out_path = output_dir / f"Comparativo_Cotizaciones_{slugify(report.condominio)}_{report.periodo_mes}{suffix}.xlsx"

        wb = Workbook()
        ws = wb.active
        ws.title = "Comparativo"

        headers = [
            "Proveedor",
            "Concepto",
            "Alcance y Materiales",
            "Superficie / Cant.",
            "Subtotal",
            "IVA",
            "Total",
            "Moneda",
            "Garantía",
            "Tiempo Ejecución",
            "Condiciones Pago",
            "Vigencia",
            "Exclusiones / Riesgos",
            "Enlace Documento",
        ]
        ws.append(headers)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = HEADER_FILL
            cell.font = HEADER_FONT
            cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.freeze_panes = "A2"

        recommended_key = slugify(report.recommendation.proveedor_recomendado).lower()
        for quote, url in zip(report.quotes, report.file_urls):
            ws.append([
                quote.proveedor,
                quote.concepto_principal,
                quote.alcance_y_materiales,
                quote.superficie_o_cantidad,
                quote.subtotal,
                quote.iva,
                quote.monto_total,
                quote.moneda,
                quote.garantia,
                quote.tiempo_ejecucion,
                quote.condiciones_pago,
                quote.vigencia,
                " | ".join(quote.exclusiones_o_riesgos),
                url,
            ])
            r_idx = ws.max_row
            for c in (5, 6, 7):
                ws.cell(row=r_idx, column=c).number_format = "#,##0.00"
            if recommended_key and recommended_key in slugify(quote.proveedor).lower():
                for c in range(1, len(headers) + 1):
                    ws.cell(row=r_idx, column=c).fill = WINNER_FILL

        # Pestaña 2: Recomendación Ejecutiva
        ws2 = wb.create_sheet("Recomendacion")
        ws2.append(["Campo", "Detalle"])
        for col_idx in (1, 2):
            cell = ws2.cell(row=1, column=col_idx)
            cell.fill = HEADER_FILL
            cell.font = HEADER_FONT
        ws2.append(["Condominio", report.condominio])
        ws2.append(["Periodo", report.periodo_mes])
        ws2.append(["Cotizaciones comparadas", len(report.quotes)])
        ws2.append(["Ahorro potencial máximo", f"{report.ahorro_maximo:,.2f} MXN ({report.porcentaje_ahorro:.1f}%)"])
        ws2.append(["Proveedor recomendado", report.recommendation.proveedor_recomendado])
        ws2.append(["Resumen ejecutivo", report.recommendation.resumen_ejecutivo])
        ws2.append(["Puntos a confirmar", " | ".join(report.recommendation.puntos_a_confirmar)])

        for sheet in (ws, ws2):
            for col_idx in range(1, sheet.max_column + 1):
                col_letter = get_column_letter(col_idx)
                max_len = max(
                    len(str(sheet.cell(row=r, column=col_idx).value or ""))
                    for r in range(1, sheet.max_row + 1)
                )
                sheet.column_dimensions[col_letter].width = min(max_len + 4, 48)

        wb.save(out_path)
        return out_path
