"""Adaptadores de registro contable (CSV/Excel en Fase 1, Google Sheets en Fase 2)."""

from condo_ai.adapters.ledger.base import LedgerAdapter
from condo_ai.adapters.ledger.excel_csv import ExcelCsvLedgerAdapter

__all__ = ["ExcelCsvLedgerAdapter", "LedgerAdapter"]
