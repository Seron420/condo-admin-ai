"""Servicio de Conciliación SPEI y Detección de Morosidad por departamento."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from condo_ai.adapters.storage.local import slugify

HEADER_FILL = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
HEADER_FONT = Font(color="FFFFFF", bold=True)
FILL_OK = PatternFill(start_color="D9EAD3", end_color="D9EAD3", fill_type="solid")
FILL_WARN = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")
FILL_BAD = PatternFill(start_color="F4CCCC", end_color="F4CCCC", fill_type="solid")
FILL_EXTRA = PatternFill(start_color="CFE2F3", end_color="CFE2F3", fill_type="solid")


def normalize_unit(raw: str, default_prefix: str = "Depto") -> str:
    """Normaliza variantes de unidad (ej. 'CASA 5' -> 'Casa 05', 'D405' -> 'Depto 405')."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return "Sin_Unidad"
    lower = cleaned.lower()
    if "casa" in lower or lower.startswith("c "):
        prefix = "Casa"
    elif "depto" in lower or "dpto" in lower or lower.startswith("d"):
        prefix = "Depto"
    else:
        prefix = default_prefix

    match = re.search(r"(\d+[A-Za-z]?)", cleaned)
    if match:
        num = match.group(1).upper()
        if prefix == "Casa" and num.isdigit() and len(num) == 1:
            num = num.zfill(2)
        return f"{prefix} {num}"
    return cleaned


@dataclass(frozen=True)
class BankDeposit:
    fecha: str
    concepto: str
    referencia: str
    abono: float


@dataclass(frozen=True)
class SpeiMatch:
    id_registro: str
    fecha_comprobante: str
    unidad: str
    monto: float
    referencia_comprobante: str
    conciliado: bool
    metodo_cruce: str
    fecha_banco: str = ""
    referencia_banco: str = ""


@dataclass(frozen=True)
class UnitBalance:
    unidad: str
    cuota_esperada: float
    total_reportado: float
    total_conciliado_banco: float
    saldo_pendiente: float
    saldo_a_favor: float
    estatus: str  # al_corriente | saldo_a_favor_o_extra | pago_parcial | moroso | sin_confirmar_banco
    comprobantes: int


@dataclass
class ReconciliationReport:
    condominio: str
    periodo_mes: str
    cuota_mensual: float
    spei_matches: list[SpeiMatch] = field(default_factory=list)
    unit_balances: list[UnitBalance] = field(default_factory=list)
    unidentified_deposits: list[BankDeposit] = field(default_factory=list)

    @property
    def total_esperado(self) -> float:
        return round(sum(u.cuota_esperada for u in self.unit_balances), 2)

    @property
    def total_conciliado(self) -> float:
        return round(sum(u.total_conciliado_banco for u in self.unit_balances), 2)

    @property
    def total_cartera_vencida(self) -> float:
        return round(sum(u.saldo_pendiente for u in self.unit_balances), 2)


class ReconciliationService:
    """Cruza comprobantes SPEI del registro contra un estado de cuenta bancario CSV y detecta morosidad."""

    @staticmethod
    def _parse_date(date_str: str) -> Optional[datetime]:
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue
        return None

    def load_bank_deposits(self, bank_csv_path: Path) -> list[BankDeposit]:
        deposits: list[BankDeposit] = []
        with Path(bank_csv_path).open("r", encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                raw_abono = (row.get("abono") or row.get("deposito") or row.get("credito") or "0").replace(",", "").replace("$", "").strip()
                try:
                    abono = float(raw_abono or 0.0)
                except ValueError:
                    continue
                if abono <= 0:
                    continue
                deposits.append(
                    BankDeposit(
                        fecha=(row.get("fecha") or "").strip(),
                        concepto=(row.get("concepto") or row.get("descripcion") or "").strip(),
                        referencia=(row.get("referencia") or row.get("clave_rastreo") or "").strip(),
                        abono=round(abono, 2),
                    )
                )
        return deposits

    def reconcile(
        self,
        condominio: str,
        periodo_mes: str,
        ledger_csv_path: Path,
        departamentos: list[str],
        cuota_mensual: float = 2500.0,
        bank_csv_path: Optional[Path] = None,
    ) -> ReconciliationReport:
        # 1. Cargar comprobantes SPEI aprobados del periodo
        spei_rows: list[dict[str, str]] = []
        if Path(ledger_csv_path).exists():
            with Path(ledger_csv_path).open("r", encoding="utf-8-sig", newline="") as fh:
                for row in csv.DictReader(fh):
                    if (
                        row.get("periodo_mes") == periodo_mes
                        and row.get("tipo_documento") == "comprobante_pago"
                        and row.get("estado_validacion") == "aprobado"
                    ):
                        spei_rows.append(row)

        # 2. Cargar depósitos del banco (si se proporcionó estado de cuenta)
        bank_deposits = self.load_bank_deposits(bank_csv_path) if bank_csv_path else []
        used_bank_indices: set[int] = set()
        spei_matches: list[SpeiMatch] = []

        for row in spei_rows:
            rec_id = row.get("id_registro", "")
            fecha = row.get("fecha_documento", "")
            unidad = normalize_unit(row.get("proveedor_o_depto", ""))
            monto = round(float(row.get("monto") or 0.0), 2)
            ref = (row.get("referencia_o_folio") or "").strip()

            matched_idx: Optional[int] = None
            metodo = "sin_estado_de_cuenta" if not bank_csv_path else "no_encontrado_en_banco"

            if bank_csv_path:
                # Nivel 1: coincidencia exacta por clave de rastreo / referencia
                if ref:
                    for idx, dep in enumerate(bank_deposits):
                        if idx in used_bank_indices:
                            continue
                        if dep.referencia and dep.referencia.lower() == ref.lower() and abs(dep.abono - monto) < 0.01:
                            matched_idx = idx
                            metodo = "referencia_exacta"
                            break

                # Nivel 2: mismo monto exacto dentro de ±3 días
                if matched_idx is None:
                    dt_spei = self._parse_date(fecha)
                    for idx, dep in enumerate(bank_deposits):
                        if idx in used_bank_indices:
                            continue
                        if abs(dep.abono - monto) >= 0.01:
                            continue
                        dt_bank = self._parse_date(dep.fecha)
                        if dt_spei and dt_bank and abs((dt_bank - dt_spei).days) <= 3:
                            matched_idx = idx
                            metodo = "monto_y_fecha"
                            break

            if matched_idx is not None:
                used_bank_indices.add(matched_idx)
                dep = bank_deposits[matched_idx]
                spei_matches.append(
                    SpeiMatch(
                        id_registro=rec_id,
                        fecha_comprobante=fecha,
                        unidad=unidad,
                        monto=monto,
                        referencia_comprobante=ref,
                        conciliado=True,
                        metodo_cruce=metodo,
                        fecha_banco=dep.fecha,
                        referencia_banco=dep.referencia,
                    )
                )
            else:
                spei_matches.append(
                    SpeiMatch(
                        id_registro=rec_id,
                        fecha_comprobante=fecha,
                        unidad=unidad,
                        monto=monto,
                        referencia_comprobante=ref,
                        conciliado=False,
                        metodo_cruce=metodo,
                    )
                )

        unidentified = [dep for idx, dep in enumerate(bank_deposits) if idx not in used_bank_indices]

        # 3. Calcular balance y morosidad por departamento
        canonical_units = [normalize_unit(u) for u in departamentos]
        for m in spei_matches:
            if m.unidad not in canonical_units:
                canonical_units.append(m.unidad)

        unit_balances: list[UnitBalance] = []
        for unit in canonical_units:
            unit_matches = [m for m in spei_matches if m.unidad == unit]
            reported = round(sum(m.monto for m in unit_matches), 2)
            verified = round(sum(m.monto for m in unit_matches if m.conciliado), 2)
            effective_paid = verified if bank_csv_path else reported

            pendiente = round(max(cuota_mensual - effective_paid, 0.0), 2)
            a_favor = round(max(effective_paid - cuota_mensual, 0.0), 2)

            if reported > 0 and bank_csv_path and verified == 0:
                estatus = "sin_confirmar_banco"
            elif effective_paid == 0:
                estatus = "moroso"
            elif effective_paid < cuota_mensual:
                estatus = "pago_parcial"
            elif effective_paid > cuota_mensual:
                estatus = "saldo_a_favor_o_extra"
            else:
                estatus = "al_corriente"

            unit_balances.append(
                UnitBalance(
                    unidad=unit,
                    cuota_esperada=cuota_mensual,
                    total_reportado=reported,
                    total_conciliado_banco=verified,
                    saldo_pendiente=pendiente,
                    saldo_a_favor=a_favor,
                    estatus=estatus,
                    comprobantes=len(unit_matches),
                )
            )

        return ReconciliationReport(
            condominio=condominio,
            periodo_mes=periodo_mes,
            cuota_mensual=cuota_mensual,
            spei_matches=spei_matches,
            unit_balances=unit_balances,
            unidentified_deposits=unidentified,
        )

    def export_excel(self, report: ReconciliationReport, output_dir: Path) -> Path:
        """Exporta el reporte auditable de conciliación y morosidad a Excel con 3 pestañas."""
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        out_path = output_dir / f"Conciliacion_{slugify(report.condominio)}_{report.periodo_mes}.xlsx"

        wb = Workbook()

        # Pestaña 1: Resumen_Morosidad
        ws1 = wb.active
        ws1.title = "Resumen_Morosidad"
        headers1 = [
            "Unidad",
            "Cuota Esperada",
            "SPEI Reportado",
            "Conciliado Banco",
            "Saldo Pendiente",
            "Saldo a Favor / Extra",
            "Comprobantes",
            "Estatus",
        ]
        ws1.append(headers1)
        self._style_header(ws1, len(headers1))

        status_fills = {
            "al_corriente": FILL_OK,
            "saldo_a_favor_o_extra": FILL_EXTRA,
            "pago_parcial": FILL_WARN,
            "sin_confirmar_banco": FILL_WARN,
            "moroso": FILL_BAD,
        }
        for u in report.unit_balances:
            ws1.append([
                u.unidad,
                u.cuota_esperada,
                u.total_reportado,
                u.total_conciliado_banco,
                u.saldo_pendiente,
                u.saldo_a_favor,
                u.comprobantes,
                u.estatus,
            ])
            r_idx = ws1.max_row
            for c in range(2, 7):
                ws1.cell(row=r_idx, column=c).number_format = "#,##0.00"
            ws1.cell(row=r_idx, column=8).fill = status_fills.get(u.estatus, FILL_WARN)
        self._autofit(ws1)

        # Pestaña 2: Cruce_SPEI_Banco
        ws2 = wb.create_sheet("Cruce_SPEI_Banco")
        headers2 = [
            "ID Registro",
            "Fecha SPEI",
            "Unidad",
            "Monto",
            "Ref. Comprobante",
            "Conciliado",
            "Método Cruce",
            "Fecha Banco",
            "Ref. Banco",
        ]
        ws2.append(headers2)
        self._style_header(ws2, len(headers2))
        for m in report.spei_matches:
            ws2.append([
                m.id_registro,
                m.fecha_comprobante,
                m.unidad,
                m.monto,
                m.referencia_comprobante,
                "SI" if m.conciliado else "NO",
                m.metodo_cruce,
                m.fecha_banco,
                m.referencia_banco,
            ])
            ws2.cell(row=ws2.max_row, column=4).number_format = "#,##0.00"
        self._autofit(ws2)

        # Pestaña 3: Depositos_Sin_Identificar
        ws3 = wb.create_sheet("Depositos_Sin_Identificar")
        headers3 = ["Fecha Banco", "Concepto Bancario", "Referencia", "Abono"]
        ws3.append(headers3)
        self._style_header(ws3, len(headers3))
        for dep in report.unidentified_deposits:
            ws3.append([dep.fecha, dep.concepto, dep.referencia, dep.abono])
            ws3.cell(row=ws3.max_row, column=4).number_format = "#,##0.00"
        self._autofit(ws3)

        wb.save(out_path)
        return out_path

    @staticmethod
    def _style_header(ws, num_cols: int) -> None:
        for col_idx in range(1, num_cols + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = HEADER_FILL
            cell.font = HEADER_FONT
            cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.freeze_panes = "A2"

    @staticmethod
    def _autofit(ws) -> None:
        for col_idx in range(1, ws.max_column + 1):
            col_letter = get_column_letter(col_idx)
            max_len = max(len(str(ws.cell(row=r, column=col_idx).value or "")) for r in range(1, ws.max_row + 1))
            ws.column_dimensions[col_letter].width = min(max_len + 4, 42)
