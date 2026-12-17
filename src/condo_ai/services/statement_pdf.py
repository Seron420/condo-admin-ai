"""Generador de Estado de Cuenta PDF en formato exacto MENSUAL (Bancos + Efectivo + Morosidad)."""

from __future__ import annotations

from dataclasses import dataclass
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


def generate_bahamas_format_pdf(
    condominio: str,
    subtitle: str,
    lines: list[StatementLine],
    output_path: Path,
) -> Path:
    """Genera un PDF horizontal limpio que replica el formato exacto de MENSUAL MAYTE."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    pdf = FPDF(orientation="L", unit="mm", format="Letter")
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.add_page()

    # Encabezado principal
    pdf.set_fill_color(24, 58, 102)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 8, condominio.upper(), align="C", fill=True, new_x="LMARGIN", new_y="NEXT")

    pdf.set_fill_color(38, 82, 138)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 6.5, "ESTADO DE CUENTA DE MOVIMIENTOS", align="C", fill=True, new_x="LMARGIN", new_y="NEXT")

    pdf.set_text_color(40, 50, 65)
    pdf.set_font("Helvetica", "", 8.5)
    pdf.cell(0, 6, subtitle, align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    # Anchos de columna (total = 255 mm en hoja Letter horizontal con márgenes de 12 mm)
    col_w = [20, 89, 22, 20, 20, 22, 20, 20, 22]

    # Fila de encabezados agrupados (BANCOS / EFECTIVO)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_fill_color(226, 232, 240)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(col_w[0] + col_w[1] + col_w[2], 6, "", border=1, fill=True)
    pdf.set_fill_color(219, 234, 254)
    pdf.cell(col_w[3] + col_w[4] + col_w[5], 6, "B A N C O S", border=1, align="C", fill=True)
    pdf.set_fill_color(220, 252, 231)
    pdf.cell(col_w[6] + col_w[7] + col_w[8], 6, "E F E C T I V O", border=1, align="C", fill=True, new_x="LMARGIN", new_y="NEXT")

    # Fila de encabezados exactos
    headers = ["FECHA", "CONCEPTO", "MOROSIDAD", "DEBE", "HABER", "SALDO", "DEPOSITOS", "PAGOS", "TOTAL"]
    pdf.set_fill_color(31, 78, 120)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 7.5)
    for w, h in zip(col_w, headers):
        pdf.cell(w, 6.5, h, border=1, align="C", fill=True)
    pdf.ln()

    # Filas de datos
    for idx, line in enumerate(lines):
        if line.is_summary:
            pdf.set_fill_color(219, 234, 254)
            pdf.set_font("Helvetica", "B", 7.5)
            pdf.set_text_color(15, 23, 42)
        else:
            fill_rgb = (248, 250, 252) if idx % 2 == 1 else (255, 255, 255)
            pdf.set_fill_color(*fill_rgb)
            pdf.set_font("Helvetica", "", 7.2)
            pdf.set_text_color(30, 41, 59)

        concepto_clean = line.concepto.encode("latin-1", "replace").decode("latin-1")
        if len(concepto_clean) > 58:
            concepto_clean = concepto_clean[:55] + "..."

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
            # Resaltar morosidad en rojo suave
            if i == 2 and line.morosidad and not line.is_summary:
                pdf.set_text_color(185, 28, 28)
            elif i == 4 and line.haber:
                pdf.set_text_color(185, 28, 28)
            elif i in (3, 6) and (line.debe or line.ef_depositos):
                pdf.set_text_color(21, 128, 61)
            else:
                pdf.set_text_color(15, 23, 42)
            pdf.cell(w, 5.8, v, border=1, align=a, fill=True)
        pdf.ln()

    pdf.ln(3)
    pdf.set_font("Helvetica", "I", 7.5)
    pdf.set_text_color(100, 116, 139)
    pdf.cell(0, 5, "Generado automaticamente por MG Habita - Condo Admin AI (sincronizado con Google Drive).", align="R")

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
        StatementLine("", "MANTENIMIENTO CASA 10, NOVIEMBRE (SIN PAGO DESDE MAY 2024)", saldo_banco=8278.64, saldo_efectivo=10210.12),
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
