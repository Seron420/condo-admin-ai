"""Adaptador de registro auditable en CSV y Excel con pestañas mensuales (Fase 1)."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Optional

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from condo_ai.adapters.ledger.base import LedgerAdapter
from condo_ai.adapters.storage.local import slugify
from condo_ai.models.ledger import LEDGER_COLUMNS, LedgerRow

HEADER_FILL = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
HEADER_FONT = Font(color="FFFFFF", bold=True)


class ExcelCsvLedgerAdapter(LedgerAdapter):
    """Mantiene un archivo CSV consolidado y un Excel con pestañas por mes (YYYY-MM) por condominio."""

    def __init__(self, ledger_dir: Path) -> None:
        self.ledger_dir = Path(ledger_dir)
        self.ledger_dir.mkdir(parents=True, exist_ok=True)

    def _csv_path(self, condominio: str) -> Path:
        return self.ledger_dir / f"{slugify(condominio)}_registro.csv"

    def _xlsx_path(self, condominio: str) -> Path:
        return self.ledger_dir / f"{slugify(condominio)}_registro.xlsx"

    def _read_existing_rows(self, condominio: str) -> list[dict[str, str]]:
        csv_path = self._csv_path(condominio)
        if not csv_path.exists():
            return []
        with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            return list(csv.DictReader(fh))

    def find_by_hash(self, condominio: str, file_hash_sha256: str) -> Optional[str]:
        for row in self._read_existing_rows(condominio):
            if row.get("file_hash_sha256") == file_hash_sha256:
                return row.get("id_registro")
        return None

    def find_logical_duplicate(
        self,
        condominio: str,
        fecha_documento: str,
        monto: float,
        proveedor_o_depto: str,
    ) -> Optional[str]:
        if monto <= 0:
            return None
        target_entity = proveedor_o_depto.strip().lower()
        for row in self._read_existing_rows(condominio):
            if row.get("estado_validacion") in {"ilegible", "duplicado_exacto"}:
                continue
            try:
                existing_amount = float(row.get("monto", "0") or 0)
            except ValueError:
                continue
            existing_entity = (row.get("proveedor_o_depto") or "").strip().lower()
            if (
                row.get("fecha_documento") == fecha_documento
                and abs(existing_amount - monto) < 0.01
                and existing_entity == target_entity
            ):
                return row.get("id_registro")
        return None

    def next_record_id(self, condominio: str, periodo_mes: str) -> str:
        clean_period = periodo_mes.replace("-", "")
        prefix = f"REG-{clean_period}-"
        existing = self._read_existing_rows(condominio)
        count = sum(1 for row in existing if (row.get("id_registro") or "").startswith(prefix))
        return f"{prefix}{count + 1:03d}"

    def _append_csv(self, row: LedgerRow) -> Path:
        csv_path = self._csv_path(row.condominio)
        file_exists = csv_path.exists()
        ordered = row.to_ordered_dict()
        with csv_path.open("a", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=LEDGER_COLUMNS)
            if not file_exists:
                writer.writeheader()
            writer.writerow(ordered)
        return csv_path

    def _append_excel(self, row: LedgerRow) -> Path:
        xlsx_path = self._xlsx_path(row.condominio)
        sheet_name = row.periodo_mes[:31]  # Límite de Excel para nombres de pestaña

        is_new_sheet = False
        if xlsx_path.exists():
            wb = load_workbook(xlsx_path)
            if sheet_name not in wb.sheetnames:
                ws = wb.create_sheet(title=sheet_name)
                is_new_sheet = True
            else:
                ws = wb[sheet_name]
        else:
            wb = Workbook()
            # Renombramos la pestaña inicial por defecto al primer periodo
            ws = wb.active
            ws.title = sheet_name
            is_new_sheet = True

        if is_new_sheet:
            ws.append(LEDGER_COLUMNS)
            for col_idx in range(1, len(LEDGER_COLUMNS) + 1):
                cell = ws.cell(row=1, column=col_idx)
                cell.fill = HEADER_FILL
                cell.font = HEADER_FONT
                cell.alignment = Alignment(horizontal="center", vertical="center")
            ws.freeze_panes = "A2"

        ordered = row.to_ordered_dict()
        values = [ordered[col] for col in LEDGER_COLUMNS]
        ws.append(values)

        # Formato numérico para monto y confianza_ia
        current_row = ws.max_row
        monto_col = LEDGER_COLUMNS.index("monto") + 1
        confianza_col = LEDGER_COLUMNS.index("confianza_ia") + 1
        ws.cell(row=current_row, column=monto_col).number_format = "#,##0.00"
        ws.cell(row=current_row, column=confianza_col).number_format = "0.00"

        # Ajuste simple de ancho de columnas
        for col_idx, col_name in enumerate(LEDGER_COLUMNS, start=1):
            col_letter = get_column_letter(col_idx)
            val_len = len(str(ordered[col_name]))
            current_width = ws.column_dimensions[col_letter].width or len(col_name) + 4
            ws.column_dimensions[col_letter].width = min(max(current_width, val_len + 3), 45)

        wb.save(xlsx_path)
        return xlsx_path

    def append_row(self, row: LedgerRow) -> tuple[str, str]:
        csv_path = self._append_csv(row)
        xlsx_path = self._append_excel(row)
        return str(csv_path.resolve()), str(xlsx_path.resolve())
