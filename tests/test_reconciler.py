"""Pruebas unitarias para Conciliación SPEI y detección de morosidad."""

from __future__ import annotations

import csv
from pathlib import Path

from openpyxl import load_workbook

from condo_ai.models.ledger import LEDGER_COLUMNS
from condo_ai.services.reconciler import ReconciliationService, normalize_unit


def test_normalize_unit_variants() -> None:
    assert normalize_unit("D405") == "Depto 405"
    assert normalize_unit("depto 104") == "Depto 104"
    assert normalize_unit("201") == "Depto 201"
    assert normalize_unit("CASA 5") == "Casa 05"
    assert normalize_unit("Casa 12") == "Casa 12"


def test_reconcile_full_partial_extra_moroso_and_unidentified(tmp_path: Path) -> None:
    ledger_csv = tmp_path / "ledger.csv"
    with ledger_csv.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=LEDGER_COLUMNS)
        writer.writeheader()
        base = {c: "" for c in LEDGER_COLUMNS}
        writer.writerow({
            **base,
            "id_registro": "REG-202612-001",
            "periodo_mes": "2026-12",
            "condominio": "Condominio Parque Sur",
            "tipo_documento": "comprobante_pago",
            "estado_validacion": "aprobado",
            "fecha_documento": "2026-12-04",
            "proveedor_o_depto": "Depto 104",
            "monto": "2500.0",
            "referencia_o_folio": "REF-104",
        })
        writer.writerow({
            **base,
            "id_registro": "REG-202612-002",
            "periodo_mes": "2026-12",
            "condominio": "Condominio Parque Sur",
            "tipo_documento": "comprobante_pago",
            "estado_validacion": "aprobado",
            "fecha_documento": "2026-12-07",
            "proveedor_o_depto": "Depto 201",
            "monto": "1250.0",
            "referencia_o_folio": "REF-201",
        })
        writer.writerow({
            **base,
            "id_registro": "REG-202612-003",
            "periodo_mes": "2026-12",
            "condominio": "Condominio Parque Sur",
            "tipo_documento": "comprobante_pago",
            "estado_validacion": "aprobado",
            "fecha_documento": "2026-12-08",
            "proveedor_o_depto": "D405",
            "monto": "3500.0",
            "referencia_o_folio": "REF-405",
        })

    bank_csv = tmp_path / "banco.csv"
    bank_csv.write_text(
        "fecha,concepto,referencia,abono,cargo\n"
        "2026-12-04,SPEI DEPTO 104,REF-104,2500.00,0\n"
        "2026-12-07,SPEI PARCIAL,REF-201,1250.00,0\n"
        "2026-12-08,SPEI D405,REF-405,3500.00,0\n"
        "2026-12-08,DEPOSITO MISTERIOSO,REF-999,2500.00,0\n",
        encoding="utf-8",
    )

    svc = ReconciliationService()
    report = svc.reconcile(
        condominio="Condominio Parque Sur",
        periodo_mes="2026-12",
        ledger_csv_path=ledger_csv,
        departamentos=["Depto 101", "Depto 104", "Depto 201", "Depto 405"],
        cuota_mensual=2500.0,
        bank_csv_path=bank_csv,
    )

    by_unit = {u.unidad: u for u in report.unit_balances}
    assert by_unit["Depto 104"].estatus == "al_corriente"
    assert by_unit["Depto 201"].estatus == "pago_parcial"
    assert by_unit["Depto 201"].saldo_pendiente == 1250.0
    assert by_unit["Depto 405"].estatus == "saldo_a_favor_o_extra"
    assert by_unit["Depto 405"].saldo_a_favor == 1000.0
    assert by_unit["Depto 101"].estatus == "moroso"
    assert by_unit["Depto 101"].saldo_pendiente == 2500.0

    assert len(report.unidentified_deposits) == 1
    assert report.unidentified_deposits[0].referencia == "REF-999"

    xlsx = svc.export_excel(report, tmp_path / "out")
    wb = load_workbook(xlsx)
    assert wb.sheetnames == ["Resumen_Morosidad", "Cruce_SPEI_Banco", "Depositos_Sin_Identificar"]
