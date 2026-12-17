"""Pruebas automatizadas de la Fase 1 (MVP Local)."""

from __future__ import annotations

import csv
from pathlib import Path

from openpyxl import load_workbook

from condo_ai.config import Settings
from condo_ai.main import build_local_pipeline
from condo_ai.models.document import EstadoConciliacion, EstadoValidacion, TipoDocumento, TipoMovimiento


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        gemini_api_key="test-key",
        data_dir=tmp_path / "data",
        config_file=tmp_path / "no_config.yaml",
        condominio_default="Residencial Las Palmas",
        confianza_minima=0.75,
    )


def test_full_pipeline_happy_path_and_clean_filename(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    pipeline = build_local_pipeline(settings, use_mock=True)

    ticket = settings.inbox_dir / "ticket_bomba.pdf"
    ticket.write_bytes(b"%PDF-1.4 ticket de prueba bomba")

    spei = settings.inbox_dir / "pago_spei_302.jpg"
    spei.write_bytes(b"\xff\xd8\xff\xe0 spei de prueba")

    aviso = settings.inbox_dir / "aviso_fumigacion.pdf"
    aviso.write_bytes(b"%PDF-1.4 aviso de fumigacion")

    outcomes = pipeline.run_once()
    assert len(outcomes) == 3

    by_original = {o.original_name: o for o in outcomes}

    # 1. Gasto ticket: aprobado, sin símbolo '$', movido a 02_procesados
    t_out = by_original["ticket_bomba.pdf"]
    assert t_out.validation.approved is True
    assert "$" not in t_out.validation.row.nombre_archivo_final
    assert "MXN1850.50.pdf" in t_out.validation.row.nombre_archivo_final
    assert t_out.validation.row.tipo_movimiento == TipoMovimiento.EGRESO
    assert Path(t_out.final_path).exists()
    assert not ticket.exists()
    assert t_out.draft is not None

    # 2. Comprobante SPEI: ingreso y pendiente de conciliación futura
    s_out = by_original["pago_spei_302.jpg"]
    assert s_out.validation.approved is True
    assert s_out.validation.row.tipo_documento == TipoDocumento.COMPROBANTE_PAGO
    assert s_out.validation.row.tipo_movimiento == TipoMovimiento.INGRESO
    assert s_out.validation.row.estado_conciliacion == EstadoConciliacion.PENDIENTE
    assert s_out.validation.row.proveedor_o_depto == "Depto 302"

    # 3. Aviso circular: informativo, monto 0, sin monto en el nombre de archivo
    a_out = by_original["aviso_fumigacion.pdf"]
    assert a_out.validation.approved is True
    assert a_out.validation.row.tipo_movimiento == TipoMovimiento.INFORMATIVO
    assert a_out.validation.row.monto == 0.0
    assert "MXN" not in a_out.validation.row.nombre_archivo_final

    # Verificar que CSV y Excel fueron generados correctamente
    csv_path = Path(t_out.csv_path)
    xlsx_path = Path(t_out.xlsx_path)
    assert csv_path.exists()
    assert xlsx_path.exists()

    with csv_path.open("r", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 3

    wb = load_workbook(xlsx_path)
    sheet = wb[t_out.validation.periodo_mes]
    assert sheet.max_row == 4  # 1 encabezado + 3 registros


def test_exact_and_logical_duplicate_detection(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    pipeline = build_local_pipeline(settings, use_mock=True)

    # Primer envío válido
    first = settings.inbox_dir / "ticket_1.pdf"
    first.write_bytes(b"contenido exacto ticket bomba")
    out1 = pipeline.run_once()[0]
    assert out1.validation.estado_validacion == EstadoValidacion.APROBADO

    # Segundo envío: exactamente el mismo archivo (mismo SHA-256)
    exact_dup = settings.inbox_dir / "ticket_1_copia.pdf"
    exact_dup.write_bytes(b"contenido exacto ticket bomba")
    out2 = pipeline.run_once()[0]
    assert out2.validation.approved is False
    assert out2.validation.estado_validacion == EstadoValidacion.DUPLICADO_EXACTO
    assert Path(out2.final_path).parent == settings.review_dir.resolve()

    # Tercer envío: archivo distinto pero misma fecha + monto + proveedor (duplicado lógico)
    logical_dup = settings.inbox_dir / "ticket_otra_foto.jpg"
    logical_dup.write_bytes(b"otra foto distinta del mismo ticket")
    out3 = pipeline.run_once()[0]
    assert out3.validation.approved is False
    assert out3.validation.estado_validacion == EstadoValidacion.DUPLICADO_POSIBLE
    assert Path(out3.final_path).parent == settings.review_dir.resolve()


def test_unreadable_document_goes_to_quarantine(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    pipeline = build_local_pipeline(settings, use_mock=True)

    blurry = settings.inbox_dir / "ticket_borroso.jpg"
    blurry.write_bytes(b"imagen borrosa")

    out = pipeline.run_once()[0]
    assert out.validation.approved is False
    assert out.validation.estado_validacion == EstadoValidacion.ILEGIBLE
    assert out.draft is None
    assert Path(out.final_path).parent == settings.review_dir.resolve()
