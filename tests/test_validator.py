"""Pruebas unitarias de renombrado y reglas del validador."""

from condo_ai.agents.validator import ValidatorAgent
from condo_ai.models.document import TipoDocumento


def test_build_standard_filename_removes_dollar_and_accents() -> None:
    name = ValidatorAgent.build_standard_filename(
        fecha_documento="2026-12-08",
        concepto_corto="Reparación bomba hidráulica $1,850",
        monto=1850.5,
        moneda="MXN",
        extension=".pdf",
        tipo_documento=TipoDocumento.GASTO_TICKET,
    )
    assert "$" not in name
    assert "ó" not in name
    assert "á" not in name
    assert name == "2026-12-08_Reparacion_bomba_hidraulica_1_850_MXN1850.50.pdf"


def test_build_standard_filename_for_notice_omits_amount() -> None:
    name = ValidatorAgent.build_standard_filename(
        fecha_documento="2026-12-08",
        concepto_corto="Circular: Corte de agua programado",
        monto=0.0,
        moneda="MXN",
        extension=".pdf",
        tipo_documento=TipoDocumento.AVISO_CIRCULAR,
    )
    assert name == "2026-12-08_Circular_Corte_de_agua_programado.pdf"
