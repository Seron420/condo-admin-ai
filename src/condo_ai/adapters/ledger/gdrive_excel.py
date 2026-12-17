"""Adaptador de registro que sincroniza el Excel y CSV locales con la carpeta Registros de Google Drive."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from condo_ai.adapters.ledger.excel_csv import ExcelCsvLedgerAdapter
from condo_ai.adapters.storage.gdrive import _parse_created_id, _run_gdrive
from condo_ai.models.ledger import LedgerRow


class GoogleDriveExcelLedgerAdapter(ExcelCsvLedgerAdapter):
    """Mantiene CSV/Excel sincronizados en Google Drive (carpeta Registros) preservando el mismo ID y URL."""

    def __init__(self, ledger_dir: Path, drive_registros_folder_id: str) -> None:
        super().__init__(ledger_dir=ledger_dir)
        if not drive_registros_folder_id:
            raise ValueError("Falta configurar GDRIVE_REGISTROS_FOLDER_ID.")
        self.drive_registros_folder_id = drive_registros_folder_id
        self._remote_files: dict[str, str] = {}
        self._sync_down_existing()

    def _refresh_remote_index(self) -> dict[str, str]:
        raw = _run_gdrive(["readonly", "ls", self.drive_registros_folder_id, "--json"])
        entries = json.loads(raw) if raw else []
        self._remote_files = {e["name"]: e["id"] for e in entries if e.get("name") and e.get("id")}
        return self._remote_files

    def _sync_down_existing(self) -> None:
        """Descarga los registros existentes en Drive para mantener el historial anti-duplicados."""
        remote = self._refresh_remote_index()
        for name, file_id in remote.items():
            if name.endswith((".csv", ".xlsx")):
                local_target = self.ledger_dir / name
                if not local_target.exists():
                    _run_gdrive(["readonly", "download", file_id, "--out", str(local_target)])

    def _upload_or_update(self, local_path: Path) -> str:
        name = local_path.name
        existing_id: Optional[str] = self._remote_files.get(name)
        if existing_id:
            _run_gdrive(["mutate", "update", existing_id, str(local_path)])
            return f"https://drive.google.com/file/d/{existing_id}/view"

        output = _run_gdrive(
            ["mutate", "upload", str(local_path), "--parent", self.drive_registros_folder_id]
        )
        new_id = _parse_created_id(output)
        self._remote_files[name] = new_id
        return f"https://drive.google.com/file/d/{new_id}/view"

    def append_row(self, row: LedgerRow) -> tuple[str, str]:
        csv_local, xlsx_local = super().append_row(row)
        csv_url = self._upload_or_update(Path(csv_local))
        xlsx_url = self._upload_or_update(Path(xlsx_local))
        return csv_url, xlsx_url
