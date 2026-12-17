"""Generador de Estado de Cuenta PDF ejecutivo en formato MENSUAL (Bancos + Efectivo + Morosidad)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from fpdf import FPDF


@dataclass(frozen=True)
class StatementLine:
    fecha: str
    concepto: str
    morosidad: Optional[float] = None
    debe: Optional[float] = None
    haber: Optional[float] = None
    saldo_banco: float = 0.0
    ef_depositos: Optional[float] = None
    ef_pagos: Optional[float] = None
    saldo_efectivo: float = 0.0
    is_summary: bool = False


def _fmt(val: Optional[float]) -> str:
    if val is None or abs(val) < 0.001:
        return ""
    return f"${val:,.2f}"


class ExecutiveStatementPDF(FPDF):
    """Plantilla PDF horizontal con pie de página y numeración automática."""

    def footer(self) -> None:
        self.set_y(-11)
        self.set_draw_color(203, 213, 225)
        self.line(12, self.get_y(), 267, self.get_y())
        self.set_font("Helvetica", "", 7.5)
        self.set_text_color(100, 116, 139)
        self.cell(
            180,
            6,
            f"MG Habita - Administracion de Condominios  |  Emitido: {datetime.now().strftime('%d/%m/%Y')}",
            align="L",
        )
        self.cell(0, 6, f"Pagina {self.page_no()} de {{nb}}", align="R")


def generate_bahamas_format_pdf(
    condominio: str,
    subtitle: str,
    lines: list[StatementLine],
    output_path: Path,
    periodo_label: str = "NOVIEMBRE 2026",
) -> Path:
    """Genera un PDF horizontal ejecutivo replicando las columnas exactas de MENSUAL MAYTE."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    pdf = ExecutiveStatementPDF(orientation="L", unit="mm", format="Letter")
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_margins(12, 12, 12)
    pdf.add_page()

    # 1. Encabezado ejecutivo con monograma MH
    top_y = 12
    pdf.set_fill_color(11, 37, 69)  # Navy profundo
    pdf.rect(12, top_y, 255, 22, style="F")

    # Cuadro monograma MH
    pdf.set_fill_color(29, 95, 167)
    pdf.rect(16, top_y + 4, 14, 14, style="F")
    pdf.set_xy(16, top_y + 7.5)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(14, 7, "MH", align="C")

    # Títulos principales
    pdf.set_xy(34, top_y + 3.5)
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(155, 6.5, condominio.upper(), align="L")
    pdf.set_xy(34, top_y + 10)
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_text_color(203, 213, 225)
    pdf.cell(155, 5, "ESTADO DE CUENTA DE MOVIMIENTOS  |  " + subtitle[:62], align="L")

    # Bloque derecho: periodo
    pdf.set_xy(195, top_y + 4)
    pdf.set_text_color(147, 197, 253)
    pdf.set_font("Helvetica", "B", 7.5)
    pdf.cell(68, 4.5, "PERIODO DE CORTE", align="R")
    pdf.set_xy(195, top_y + 9.5)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(68, 6, periodo_label.upper(), align="R")

    # 2. Tarjetas KPI ejecutivas (4 cajas horizontales)
    summary_rows = [ln for ln in lines if ln.is_summary]
    final_row = summary_rows[-1] if summary_rows else lines[-1]
    initial_row = summary_rows[0] if len(summary_rows) >= 2 else None

    saldo_inicial = initial_row.morosidad if (initial_row and initial_row.morosidad) else 0.0
    total_morosidad = sum((ln.morosidad or 0.0) for ln in lines if not ln.is_summary)
    total_disponible = final_row.saldo_banco + final_row.saldo_efectivo

    kpi_y = top_y + 25.5
    kpis = [
        ("TOTAL DISPONIBLE", f"${total_disponible:,.2f} MXN", (220, 252, 231), (21, 128, 61)),
        ("SALDO EN BANCOS", f"${final_row.saldo_banco:,.2f} MXN", (219, 234, 254), (15, 76, 129)),
        ("SALDO EN EFECTIVO", f"${final_row.saldo_efectivo:,.2f} MXN", (241, 245, 249), (30, 41, 59)),
        ("MOROSIDAD REGISTRADA", f"${total_morosidad:,.2f} MXN", (254, 226, 226), (185, 28, 28)),
    ]
    box_w = 61.5
    gap = 3.0
    for idx, (label, value, bg_rgb, fg_rgb) in enumerate(kpis):
        x = 12 + idx * (box_w + gap)
        pdf.set_fill_color(*bg_rgb)
        pdf.set_draw_color(203, 213, 225)
        pdf.rect(x, kpi_y, box_w, 14, style="DF")
        pdf.set_xy(x + 3, kpi_y + 2.2)
        pdf.set_text_color(71, 85, 105)
        pdf.set_font("Helvetica", "B", 6.8)
        pdf.cell(box_w - 6, 4, label, align="L")
        pdf.set_xy(x + 3, kpi_y + 6.8)
        pdf.set_text_color(*fg_rgb)
        pdf.set_font("Helvetica", "B", 10.5)
        pdf.cell(box_w - 6, 5.5, value, align="L")

    pdf.set_xy(12, kpi_y + 17)

    # 3. Tabla exacta MENSUAL MAYTE (ancho total = 255 mm)
    col_w = [19, 90, 22, 20, 20, 22, 20, 20, 22]

    # Encabezados agrupados
    pdf.set_draw_color(180, 195, 212)
    pdf.set_font("Helvetica", "B", 7.8)
    pdf.set_fill_color(241, 245, 249)
    pdf.set_text_color(71, 85, 105)
    pdf.cell(col_w[0] + col_w[1] + col_w[2], 5.8, f"SALDO INICIAL: ${saldo_inicial:,.2f} MXN", border=1, align="L", fill=True)
    pdf.set_fill_color(219, 234, 254)
    pdf.set_text_color(15, 76, 129)
    pdf.cell(col_w[3] + col_w[4] + col_w[5], 5.8, "B A N C O S", border=1, align="C", fill=True)
    pdf.set_fill_color(220, 252, 231)
    pdf.set_text_color(21, 128, 61)
    pdf.cell(col_w[6] + col_w[7] + col_w[8], 5.8, "E F E C T I V O", border=1, align="C", fill=True, new_x="LMARGIN", new_y="NEXT")

    # Fila de columnas
    headers = ["FECHA", "CONCEPTO", "MOROSIDAD", "DEBE", "HABER", "SALDO", "DEPOSITOS", "PAGOS", "TOTAL"]
    pdf.set_fill_color(15, 61, 115)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 7.3)
    for w, h in zip(col_w, headers):
        pdf.cell(w, 6.2, h, border=1, align="C", fill=True)
    pdf.ln()

    # Filas de datos
    pdf.set_draw_color(226, 232, 240)
    for idx, line in enumerate(lines):
        if line.is_summary:
            pdf.set_fill_color(219, 234, 254)
            pdf.set_font("Helvetica", "B", 7.3)
        else:
            fill_rgb = (248, 250, 252) if idx % 2 == 1 else (255, 255, 255)
            pdf.set_fill_color(*fill_rgb)
            pdf.set_font("Helvetica", "", 7.0)

        concepto_clean = line.concepto.encode("latin-1", "replace").decode("latin-1")
        if len(concepto_clean) > 60:
            concepto_clean = concepto_clean[:57] + "..."

        vals = [
            line.fecha,
            concepto_clean,
            _fmt(line.morosidad),
            _fmt(line.debe),
            _fmt(line.haber),
            f"${line.saldo_banco:,.2f}",
            _fmt(line.ef_depositos),
            _fmt(line.ef_pagos),
            f"${line.saldo_efectivo:,.2f}",
        ]
        aligns = ["C", "L", "R", "R", "R", "R", "R", "R", "R"]
        for i, (w, v, a) in enumerate(zip(col_w, vals, aligns)):
            if i == 2 and line.morosidad and not line.is_summary:
                pdf.set_text_color(185, 28, 28)
            elif i == 4 and line.haber:
                pdf.set_text_color(185, 28, 28)
            elif i in (3, 6) and (line.debe or line.ef_depositos):
                pdf.set_text_color(21, 128, 61)
            else:
                pdf.set_text_color(15, 23, 42)
            pdf.cell(w, 5.2, v, border=1, align=a, fill=True)
        pdf.ln()

    # 4. Bloque de firmas al final (si hay espacio suficiente)
    if pdf.get_y() < 178:
        pdf.ln(7)
        y_sig = pdf.get_y()
        pdf.set_draw_color(148, 163, 184)
        pdf.line(35, y_sig + 7, 115, y_sig + 7)
        pdf.line(160, y_sig + 7, 240, y_sig + 7)
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.set_text_color(51, 65, 85)
        pdf.set_xy(35, y_sig + 8.5)
        pdf.cell(80, 4.5, "Elaboro: Administracion MG Habita", align="C")
        pdf.set_xy(160, y_sig + 8.5)
        pdf.cell(80, 4.5, "Reviso: Comite de Vigilancia", align="C")

    pdf.output(str(output_path))
    return output_path


def build_bahamas_nov_2026_lines() -> list[StatementLine]:
    """Devuelve las filas exactas de MENSUAL MAYTE (4).xlsx (CONDOMINIO BAHAMAS 205 - Nov 2026)."""
    return [
        StatementLine("", "TOTAL DISPONIBLE AL 31 DE OCTUBRE 2026 EFECTIVO Y BANCOS", morosidad=11087.67, saldo_banco=1977.55, saldo_efectivo=9110.12, is_summary=True),
        StatementLine("", "INTERNET", haber=349.00, saldo_banco=1628.55, saldo_efectivo=9110.12),
        StatementLine("", "LIMPIEZA AREA COMUN (DON LALO)", haber=500.00, saldo_banco=1128.55, saldo_efectivo=9110.12),
        StatementLine("2026-11-10", "MANTENIMIENTO CASA 03, MES DE NOVIEMBRE", saldo_banco=1128.55, ef_depositos=1100.00, saldo_efectivo=10210.12),
        StatementLine("2026-11-10", "MANTENIMIENTO CASA 04, MES DE NOVIEMBRE", debe=1100.00, saldo_banco=2228.55, saldo_efectivo=10210.12),
        StatementLine("2026-11-10", "MANTENIMIENTO CASA 05, MES DE NOVIEMBRE", debe=1100.00, saldo_banco=3328.55, saldo_efectivo=10210.12),
        StatementLine("", "CUOTA EXTRAORDINARIA CASA 05 ARREGLO DRENAJE OCTUBRE", morosidad=650.00, saldo_banco=3328.55, saldo_efectivo=10210.12),
        StatementLine("2026-11-10", "MANTENIMIENTO CASA 06, MES DE NOVIEMBRE", debe=2400.00, saldo_banco=5728.55, saldo_efectivo=10210.12),
        StatementLine("", "CUOTA EXTRAORDINARIA CASA 06 ARREGLO DRENAJE OCTUBRE", morosidad=650.00, saldo_banco=5728.55, saldo_efectivo=10210.12),
        StatementLine("", "CUOTA EXTRAORDINARIA CASA 06 ARREGLO DRENAJE JUNIO", debe=350.00, saldo_banco=6078.55, saldo_efectivo=10210.12),
        StatementLine("", "MANTENIMIENTO CASA 07, MES DE NOVIEMBRE (SIN PAGO)", saldo_banco=6078.55, saldo_efectivo=10210.12),
        StatementLine("2026-11-10", "MANTENIMIENTO CASA 08, MES DE NOVIEMBRE", debe=1100.00, saldo_banco=7178.55, saldo_efectivo=10210.12),
        StatementLine("", "MANTENIMIENTO CASA 09, MES DE NOVIEMBRE", debe=1100.09, saldo_banco=8278.64, saldo_efectivo=10210.12),
        StatementLine("", "MANTENIMIENTO CASA 10, NOVIEMBRE (SIN PAGO DESDE MAYO 2024)", saldo_banco=8278.64, saldo_efectivo=10210.12),
        StatementLine("", "CUOTAS EXTS CASA 10 ARREGLO DRENAJE JUN Y OCT 2026", morosidad=1000.00, saldo_banco=8278.64, saldo_efectivo=10210.12),
        StatementLine("", "MANTENIMIENTO CASA 11, MES DE NOVIEMBRE", debe=1100.11, saldo_banco=9378.75, saldo_efectivo=10210.12),
        StatementLine("2026-11-10", "MANTENIMIENTO CASA 12, MES DE NOVIEMBRE", debe=1100.00, saldo_banco=10478.75, saldo_efectivo=10210.12),
        StatementLine("", "MANTENIMIENTO TERRENO, NOVIEMBRE (SIN PAGO DESDE MAY 2026)", morosidad=7200.00, saldo_banco=10478.75, saldo_efectivo=10210.12),
        StatementLine("", "CUOTA EXTRAORDINARIA TERRENO ARREGLO DRENAJE JUNIO", morosidad=350.00, saldo_banco=10478.75, saldo_efectivo=10210.12),
        StatementLine("2026-11-15", "1a QNA MAYO MAYTE", haber=1750.00, saldo_banco=8728.75, saldo_efectivo=10210.12),
        StatementLine("2026-11-18", "JARDINERO", haber=3700.00, saldo_banco=5028.75, saldo_efectivo=10210.12),
        StatementLine("2026-11-18", "FUMIGANTE", haber=750.00, saldo_banco=4278.75, saldo_efectivo=10210.12),
        StatementLine("2026-11-30", "2a QNA MAYO MAYTE", haber=1750.00, saldo_banco=2528.75, saldo_efectivo=10210.12),
        StatementLine("", "TOTAL DISPONIBLE AL 30 DE NOVIEMBRE 2026 EFECTIVO Y BANCOS", morosidad=12738.87, saldo_banco=2528.75, saldo_efectivo=10210.12, is_summary=True),
    ]
