"""Pruebas automatizadas de Fase 2 (normalización de alias) y Fase 3 (Human-in-the-loop y canales)."""

from __future__ import annotations

from pathlib import Path

from condo_ai.adapters.ledger.excel_csv import ExcelCsvLedgerAdapter
from condo_ai.adapters.messaging import (
    ConsoleMessagingAdapter,
    TelegramMessagingAdapter,
    WhatsAppEvolutionAdapter,
)
from condo_ai.agents.approval_queue import ApprovalQueueStore, PendingNotification
from condo_ai.agents.validator import ValidatorAgent
from condo_ai.models.document import EstadoNotificacion


def test_condominio_alias_normalization(tmp_path: Path) -> None:
    ledger = ExcelCsvLedgerAdapter(tmp_path / "registros")
    validator = ValidatorAgent(
        ledger=ledger,
        condominio_default="Condominio Parque Sur",
        condominio_aliases={
            "Condominio Parque Sur": "Condominio Parque Sur",
            "CONDOMINIO PARQUE SUR A.C.": "Condominio Parque Sur",
            "Parque Sur": "Condominio Parque Sur",
        },
    )

    assert validator.normalize_condominio("CONDOMINIO PARQUE SUR A.C.") == "Condominio Parque Sur"
    assert validator.normalize_condominio("  parque sur ") == "Condominio Parque Sur"
    assert validator.normalize_condominio(None) == "Condominio Parque Sur"
    assert validator.normalize_condominio("Torre Reforma") == "Torre Reforma"


def test_strict_condominio_quarantines_unrecognized_razon_social(tmp_path: Path) -> None:
    from condo_ai.adapters.storage.base import StorageItem
    from condo_ai.models.document import (
        CategoriaDocumento,
        EstadoValidacion,
        ExtractedDocument,
        TipoDocumento,
    )

    ledger = ExcelCsvLedgerAdapter(tmp_path / "registros")
    validator = ValidatorAgent(
        ledger=ledger,
        condominio_default="Condominio Parque Sur",
        condominio_aliases={
            "Condominio Parque Sur": "Condominio Parque Sur",
            "CONDOMINIO PARQUE SUR A.C.": "Condominio Parque Sur",
        },
        strict_condominio=True,
    )
    item = StorageItem(
        identifier="id-999",
        name="factura_ajena.pdf",
        extension=".pdf",
        size_bytes=123,
        sha256="abc999",
        mime_type="application/pdf",
    )
    extracted = ExtractedDocument(
        es_legible=True,
        tipo_documento=TipoDocumento.FACTURA,
        confianza=0.96,
        fecha_documento="2026-12-08",
        condominio="TORRE AJENA S.A. DE C.V.",
        emisor_o_proveedor="Proveedor X",
        concepto_corto="Servicio externo",
        categoria=CategoriaDocumento.MANTENIMIENTO,
        monto=1500.0,
        resumen_para_vecinos="Factura de otro condominio.",
    )
    result = validator.validate(item, extracted)
    assert result.approved is False
    assert result.estado_validacion == EstadoValidacion.REVISION_MANUAL
    assert result.review_prefix == "OTRO_CONDO"
    assert "no autorizada" in result.observaciones.lower()


def test_human_in_the_loop_approval_and_rejection_flow(tmp_path: Path) -> None:
    queue = ApprovalQueueStore(tmp_path / "notificaciones_pendientes.json")
    messenger = ConsoleMessagingAdapter()

    notif_1 = PendingNotification(
        id_registro="REG-202612-001",
        condominio="Condominio Parque Sur",
        tipo_documento="factura",
        monto=5220.00,
        mensaje_administradora="Detecté gasto de elevador por 5,220.00 MXN. ¿Aprobamos?",
        mensaje_vecinos="Se realizó el mantenimiento preventivo del elevador.",
        url_archivo="https://drive.google.com/file/d/abc/view",
    )
    notif_2 = PendingNotification(
        id_registro="REG-202612-002",
        condominio="Condominio Parque Sur",
        tipo_documento="gasto_ticket",
        monto=620.00,
        mensaje_administradora="Detecté compra de limpieza por 620.00 MXN. ¿Aprobamos?",
        mensaje_vecinos="Compra de insumos de limpieza.",
        url_archivo="https://drive.google.com/file/d/xyz/view",
    )

    queue.enqueue(notif_1)
    queue.enqueue(notif_2)
    assert len(queue.list_pending()) == 2

    # 1. Administradora aprueba la primera con texto editado -> se envía a vecinos
    receipt = queue.approve_and_send(
        id_registro="REG-202612-001",
        condominio="Condominio Parque Sur",
        messenger=messenger,
        edited_message="Hola vecinos, ya quedó listo el mantenimiento del elevador.",
    )
    assert receipt.sent is True
    assert len(messenger.sent_neighbors) == 1
    assert "ya quedó listo" in messenger.sent_neighbors[0]["neighbor_message"]

    # 2. Administradora rechaza la segunda -> NO se envía a vecinos
    queue.reject(id_registro="REG-202612-002", condominio="Condominio Parque Sur")
    assert len(messenger.sent_neighbors) == 1
    assert len(queue.list_pending()) == 0

    all_items = {item.id_registro: item for item in queue.load_all()}
    assert all_items["REG-202612-001"].estado == EstadoNotificacion.ENVIADO
    assert all_items["REG-202612-002"].estado == EstadoNotificacion.OMITIDO


def test_telegram_and_whatsapp_payload_formatting() -> None:
    tg = TelegramMessagingAdapter(
        bot_token="123456:FAKE",
        admin_chat_id="99999",
        group_chat_id="-10088888",
    )
    tg_payload = tg.build_approval_payload(
        record_id="REG-202612-010",
        admin_message="Detecté gasto de 845.50 MXN",
        neighbor_preview="Compra de focos LED",
        file_url="https://drive.google.com/file/d/test/view",
    )
    assert tg_payload["chat_id"] == "99999"
    assert "REG-202612-010" in tg_payload["text"]
    buttons = tg_payload["reply_markup"]["inline_keyboard"][0]
    assert buttons[0]["callback_data"] == "approve:REG-202612-010"
    assert buttons[1]["callback_data"] == "reject:REG-202612-010"

    wa_evo = WhatsAppEvolutionAdapter(
        api_url="https://evo.mi-servidor.com",
        api_key="secret",
        instance_name="condo-bot",
        admin_number="5215512345678",
        group_jid="120363000000@g.us",
        provider="evolution",
    )
    url, headers, body = wa_evo.build_send_request("120363000000@g.us", "Hola vecinos")
    assert url == "https://evo.mi-servidor.com/message/sendText/condo-bot"
    assert headers["apikey"] == "secret"
    assert body == {"number": "120363000000@g.us", "text": "Hola vecinos"}

    wa_waha = WhatsAppEvolutionAdapter(
        api_url="https://waha.mi-servidor.com",
        api_key="waha-key",
        instance_name="default",
        admin_number="5215512345678@c.us",
        group_jid="120363000000@g.us",
        provider="waha",
    )
    w_url, w_headers, w_body = wa_waha.build_send_request("120363000000@g.us", "Hola vecinos")
    assert w_url == "https://waha.mi-servidor.com/api/sendText"
    assert w_headers["X-Api-Key"] == "waha-key"
    assert w_body["session"] == "default"


def test_cotizacion_is_informative_and_keeps_amount_in_filename(tmp_path: Path) -> None:
    from condo_ai.adapters.storage.base import StorageItem
    from condo_ai.models.document import (
        CategoriaDocumento,
        ExtractedDocument,
        TipoDocumento,
        TipoMovimiento,
    )

    ledger = ExcelCsvLedgerAdapter(tmp_path / "registros")
    validator = ValidatorAgent(ledger=ledger, condominio_default="Condominio Parque Sur")
    item = StorageItem(
        identifier="id-cot",
        name="cotizacion_azotea.pdf",
        extension=".pdf",
        size_bytes=500,
        sha256="cot123",
        mime_type="application/pdf",
    )
    extracted = ExtractedDocument(
        es_legible=True,
        tipo_documento=TipoDocumento.COTIZACION,
        confianza=0.95,
        fecha_documento="2026-12-07",
        condominio="Condominio Parque Sur",
        emisor_o_proveedor="Pro-Techo CDMX",
        concepto_corto="Cotizacion impermeabilizacion azotea",
        categoria=CategoriaDocumento.MANTENIMIENTO,
        monto=21460.0,
        resumen_para_vecinos="Cotización de impermeabilización por $21,460.00 MXN.",
    )
    result = validator.validate(item, extracted)
    assert result.approved is True
    assert result.row.tipo_documento == TipoDocumento.COTIZACION
    assert result.row.tipo_movimiento == TipoMovimiento.INFORMATIVO
    assert result.row.monto == 21460.0
    assert "MXN21460.00.pdf" in result.standard_filename
