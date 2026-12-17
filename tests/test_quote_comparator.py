"""Pruebas unitarias para el Comparador Automático de Cotizaciones."""

from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook

from condo_ai.services.quote_comparator import QuoteComparatorService, QuoteDetail


def test_quote_comparator_calculates_savings_and_exports_excel(tmp_path: Path) -> None:
    svc = QuoteComparatorService(api_key=None)
    q1 = QuoteDetail(
        proveedor="Impermeabilizaciones Pro-Techo CDMX",
        concepto_principal="Impermeabilización azotea 240 m2",
        alcance_y_materiales="Prefabricado 4.5 mm termofusionado y limpieza previa",
        superficie_o_cantidad="240 m2",
        subtotal=18500.0,
        iva=2960.0,
        monto_total=21460.0,
        garantia="5 años por escrito",
        tiempo_ejecucion="3 días hábiles",
        condiciones_pago="50% anticipo / 50% al terminar",
        vigencia="15 días",
        exclusiones_o_riesgos=["No incluye retiro de tinacos"],
    )
    q2 = QuoteDetail(
        proveedor="Techos Seguros del Valle S.A.",
        concepto_principal="Impermeabilización azotea 240 m2",
        alcance_y_materiales="Sistema acrílico elastomérico 2 capas y malla",
        superficie_o_cantidad="240 m2",
        subtotal=17000.0,
        iva=2720.0,
        monto_total=19720.0,
        garantia="3 años",
        tiempo_ejecucion="2 días hábiles",
        condiciones_pago="60% anticipo / 40% entrega",
        vigencia="10 días",
    )

    report = svc.compare_details(
        condominio="Condominio Parque Sur",
        periodo_mes="2026-12",
        quotes=[q1, q2],
        file_urls=["https://drive.google.com/file/d/1/view", "https://drive.google.com/file/d/2/view"],
        filtro="impermeabilizacion",
    )

    assert report.ahorro_maximo == 1740.0
    assert report.porcentaje_ahorro == 8.1
    assert report.recommendation.proveedor_recomendado == "Techos Seguros del Valle S.A."

    xlsx = svc.export_excel(report, tmp_path)
    assert xlsx.exists()
    wb = load_workbook(xlsx)
    assert wb.sheetnames == ["Comparativo", "Recomendacion"]
    assert wb["Comparativo"].max_row == 3
