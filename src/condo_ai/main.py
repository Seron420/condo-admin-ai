"""Orquestador principal y CLI de las Fases 1 (Local), 2 (Google Drive) y 3 (Human-in-the-loop)."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from condo_ai.adapters.ledger.base import LedgerAdapter
from condo_ai.adapters.ledger.excel_csv import ExcelCsvLedgerAdapter
from condo_ai.adapters.ledger.gdrive_excel import GoogleDriveExcelLedgerAdapter
from condo_ai.adapters.messaging import (
    ConsoleMessagingAdapter,
    DeliveryReceipt,
    EmailSmtpAdapter,
    MessagingAdapter,
    TelegramMessagingAdapter,
    WhatsAppEvolutionAdapter,
)
from condo_ai.adapters.storage.base import StorageAdapter, StorageItem
from condo_ai.adapters.storage.gdrive import GoogleDriveStorageAdapter
from condo_ai.adapters.storage.local import LocalStorageAdapter, slugify
from condo_ai.agents.approval_queue import ApprovalQueueStore, PendingNotification
from condo_ai.agents.extractor import BaseExtractorAgent, GeminiExtractorAgent, MockExtractorAgent
from condo_ai.agents.notifier import NotificationDraft, NotifierAgent
from condo_ai.agents.validator import ValidationResult, ValidatorAgent
from condo_ai.agents.watcher import WatcherAgent
from condo_ai.config import Settings

console = Console()


@dataclass
class ProcessingOutcome:
    """Resumen completo de un archivo procesado por el pipeline."""

    original_name: str
    validation: ValidationResult
    final_path: str
    csv_path: str
    xlsx_path: str
    draft: Optional[NotificationDraft] = None
    approval_receipt: Optional[DeliveryReceipt] = None


class CondoPipeline:
    """Coordina los 4 agentes sobre cualquier combinación de Storage, Ledger y Messaging."""

    def __init__(
        self,
        storage: StorageAdapter,
        ledger: LedgerAdapter,
        extractor: BaseExtractorAgent,
        validator: ValidatorAgent,
        notifier: NotifierAgent,
        approval_queue: Optional[ApprovalQueueStore] = None,
        messenger: Optional[MessagingAdapter] = None,
    ) -> None:
        self.storage = storage
        self.ledger = ledger
        self.watcher = WatcherAgent(storage)
        self.extractor = extractor
        self.validator = validator
        self.notifier = notifier
        self.approval_queue = approval_queue
        self.messenger = messenger

    def process_item(self, item: StorageItem) -> ProcessingOutcome:
        file_bytes = self.storage.read_bytes(item)
        extracted = self.extractor.extract(item, file_bytes)
        validation = self.validator.validate(item, extracted)
        approval_receipt: Optional[DeliveryReceipt] = None

        if validation.approved:
            final_path = self.storage.move_to_processed(
                item=item,
                condominio=validation.condominio,
                periodo_mes=validation.periodo_mes,
                tipo_documento=validation.row.tipo_documento.value,
                new_filename=validation.standard_filename,
            )
            validation.row.nombre_archivo_final = (
                validation.standard_filename
                if final_path.startswith("http")
                else Path(final_path).name
            )
            validation.row.ruta_o_url_archivo = final_path
            draft = self.notifier.build_draft(validation.row, extracted)

            # Fase 3: Encolar notificación pendiente de aprobación humana y avisar a la administradora
            if self.approval_queue is not None:
                pending = PendingNotification(
                    id_registro=validation.row.id_registro,
                    condominio=validation.row.condominio,
                    tipo_documento=validation.row.tipo_documento.value,
                    monto=validation.row.monto,
                    moneda=validation.row.moneda,
                    mensaje_administradora=draft.mensaje_administradora,
                    mensaje_vecinos=draft.mensaje_vecinos,
                    url_archivo=final_path,
                )
                self.approval_queue.enqueue(pending)

            if self.messenger is not None:
                approval_receipt = self.messenger.send_approval_request(
                    record_id=validation.row.id_registro,
                    admin_message=draft.mensaje_administradora,
                    neighbor_preview=draft.mensaje_vecinos,
                    file_url=final_path,
                )
        else:
            final_path = self.storage.move_to_review(item=item, reason_prefix=validation.review_prefix)
            if final_path.startswith("http"):
                safe_prefix = slugify(validation.review_prefix, max_len=25)
                stem = slugify(Path(item.name).stem, max_len=50)
                validation.row.nombre_archivo_final = f"{safe_prefix}_{stem}{item.extension}"
            else:
                validation.row.nombre_archivo_final = Path(final_path).name
            validation.row.ruta_o_url_archivo = final_path
            draft = None

        csv_path, xlsx_path = self.ledger.append_row(validation.row)
        return ProcessingOutcome(
            original_name=item.name,
            validation=validation,
            final_path=final_path,
            csv_path=csv_path,
            xlsx_path=xlsx_path,
            draft=draft,
            approval_receipt=approval_receipt,
        )

    def run_once(self) -> list[ProcessingOutcome]:
        items = self.watcher.scan_once()
        return [self.process_item(item) for item in items]


def build_messenger(settings: Settings, channel: str = "console") -> MessagingAdapter:
    """Construye el adaptador de mensajería para Fase 3 según el canal elegido."""
    if channel == "telegram":
        return TelegramMessagingAdapter(
            bot_token=settings.telegram_bot_token,
            admin_chat_id=settings.telegram_admin_chat_id,
            group_chat_id=settings.telegram_group_chat_id,
        )
    if channel == "whatsapp":
        return WhatsAppEvolutionAdapter(
            api_url=settings.whatsapp_api_url,
            api_key=settings.whatsapp_api_key,
            instance_name=settings.whatsapp_instance,
            admin_number=settings.whatsapp_admin_number,
            group_jid=settings.whatsapp_group_jid,
            provider=settings.whatsapp_provider,
        )
    if channel == "email":
        neighbors = [e.strip() for e in settings.neighbors_emails.split(",") if e.strip()]
        return EmailSmtpAdapter(
            smtp_host=settings.smtp_host,
            smtp_port=settings.smtp_port,
            smtp_user=settings.smtp_user,
            smtp_password=settings.smtp_password,
            admin_email=settings.admin_email,
            neighbors_emails=neighbors,
        )
    return ConsoleMessagingAdapter()


def build_pipeline(
    settings: Settings,
    storage_mode: str = "local",
    use_mock: bool = False,
    notify_channel: str = "console",
) -> CondoPipeline:
    """Construye el pipeline completo (Fase 1 Local, Fase 2 Drive, Fase 3 Human-in-the-loop)."""
    settings.ensure_directories()
    catalog = settings.load_catalog()

    condominio_default = catalog.get("condominio_default") or settings.condominio_default
    condominio_aliases = settings.load_condominio_aliases()
    rules = catalog.get("reglas_validacion", {})
    confianza_minima = float(rules.get("confianza_minima", settings.confianza_minima))
    strict_condominio = bool(rules.get("validar_condominio_estricto", False))
    allowed_ext = rules.get("extensiones_permitidas", [".pdf", ".jpg", ".jpeg", ".png", ".webp"])

    if storage_mode == "gdrive":
        storage: StorageAdapter = GoogleDriveStorageAdapter(
            inbox_folder_id=settings.gdrive_inbox_folder_id,
            processed_folder_id=settings.gdrive_processed_folder_id,
            review_folder_id=settings.gdrive_review_folder_id,
            allowed_extensions=allowed_ext,
        )
        ledger: LedgerAdapter = GoogleDriveExcelLedgerAdapter(
            ledger_dir=settings.ledger_dir,
            drive_registros_folder_id=settings.gdrive_registros_folder_id,
        )
    else:
        storage = LocalStorageAdapter(
            inbox_dir=settings.inbox_dir,
            processed_dir=settings.processed_dir,
            review_dir=settings.review_dir,
            allowed_extensions=allowed_ext,
        )
        ledger = ExcelCsvLedgerAdapter(ledger_dir=settings.ledger_dir)

    if use_mock:
        extractor: BaseExtractorAgent = MockExtractorAgent(condominio_default=condominio_default)
    else:
        extractor = GeminiExtractorAgent(
            api_key=settings.effective_gemini_api_key,
            model_name=settings.gemini_model,
            condominio_default=condominio_default,
        )

    validator = ValidatorAgent(
        ledger=ledger,
        condominio_default=condominio_default,
        confianza_minima=confianza_minima,
        condominio_aliases=condominio_aliases,
        strict_condominio=strict_condominio,
    )
    notifier = NotifierAgent()
    approval_queue = ApprovalQueueStore(settings.approval_queue_file)
    messenger = build_messenger(settings, channel=notify_channel)

    return CondoPipeline(
        storage=storage,
        ledger=ledger,
        extractor=extractor,
        validator=validator,
        notifier=notifier,
        approval_queue=approval_queue,
        messenger=messenger,
    )


def build_local_pipeline(settings: Settings, use_mock: bool = False) -> CondoPipeline:
    """Atajo compatible para construir el pipeline local de la Fase 1."""
    return build_pipeline(settings=settings, storage_mode="local", use_mock=use_mock)


def _render_outcomes(outcomes: list[ProcessingOutcome], storage_mode: str = "local") -> None:
    if not outcomes:
        source_label = "Google Drive (01_Por_Procesar)" if storage_mode == "gdrive" else "data/01_por_procesar/"
        console.print(f"[yellow]No se encontraron archivos nuevos en {source_label}[/yellow]")
        return

    table = Table(title=f"Resumen de procesamiento ({storage_mode.upper()})")
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("Condominio")
    table.add_column("Archivo original")
    table.add_column("Tipo")
    table.add_column("Monto", justify="right")
    table.add_column("Estado", style="bold")
    table.add_column("Archivo final")

    for outcome in outcomes:
        row = outcome.validation.row
        status_color = "green" if outcome.validation.approved else "red"
        table.add_row(
            row.id_registro,
            row.condominio,
            outcome.original_name,
            row.tipo_documento.value,
            f"{row.monto:,.2f} {row.moneda}",
            f"[{status_color}]{row.estado_validacion.value}[/{status_color}]",
            row.nombre_archivo_final,
        )

    console.print(table)

    for outcome in outcomes:
        if outcome.draft:
            receipt_note = (
                f"\n[dim]Canal de aprobación: {outcome.approval_receipt.channel} "
                f"({outcome.approval_receipt.detail})[/dim]"
                if outcome.approval_receipt
                else ""
            )
            console.print(
                Panel(
                    f"[bold]Para administradora:[/bold] {outcome.draft.mensaje_administradora}\n\n"
                    f"[bold]Borrador vecinos:[/bold]\n{outcome.draft.mensaje_vecinos}\n"
                    f"[bold]Enlace:[/bold] {outcome.final_path}{receipt_note}",
                    title=f"En cola de aprobación Fase 3 ({outcome.validation.row.id_registro})",
                    border_style="blue",
                )
            )
        elif outcome.validation.observaciones:
            console.print(
                f"[red]Cuarentena ({outcome.validation.row.id_registro}):[/red] "
                f"{outcome.validation.observaciones}"
            )


def _review_pending_interactive(settings: Settings, notify_channel: str) -> None:
    """Flujo interactivo Human-in-the-loop para aprobar, editar o rechazar envíos pendientes."""
    queue = ApprovalQueueStore(settings.approval_queue_file)
    pending_items = queue.list_pending()
    if not pending_items:
        console.print("[green]No hay notificaciones pendientes de aprobación.[/green]")
        return

    messenger = build_messenger(settings, channel=notify_channel)
    console.print(
        f"[bold cyan]Tienes {len(pending_items)} notificaciones pendientes de aprobación "
        f"(canal de envío: {notify_channel}).[/bold cyan]\n"
    )

    for item in pending_items:
        console.print(
            Panel(
                f"[bold]Condominio:[/bold] {item.condominio}\n"
                f"[bold]Solicitud:[/bold] {item.mensaje_administradora}\n\n"
                f"[bold]Mensaje para vecinos:[/bold]\n{item.mensaje_vecinos}\n"
                f"[bold]Enlace:[/bold] {item.url_archivo}",
                title=f"Pendiente: {item.id_registro}",
                border_style="yellow",
            )
        )
        decision = input("¿Acción? [a]probar y enviar / [e]ditar y enviar / [r]echazar / [s]altar: ").strip().lower()
        if decision == "a":
            receipt = queue.approve_and_send(item.id_registro, item.condominio, messenger)
            console.print(f"[green]Enviado ({receipt.channel}):[/green] {receipt.detail}\n")
        elif decision == "e":
            new_text = input("Escribe el nuevo mensaje para vecinos: ").strip()
            receipt = queue.approve_and_send(
                item.id_registro, item.condominio, messenger, edited_message=new_text or None
            )
            console.print(f"[green]Editado y enviado ({receipt.channel}):[/green] {receipt.detail}\n")
        elif decision == "r":
            queue.reject(item.id_registro, item.condominio)
            console.print("[red]Rechazado: no se enviará a vecinos.[/red]\n")
        else:
            console.print("[yellow]Saltado (permanece pendiente).[/yellow]\n")


def cli() -> None:
    parser = argparse.ArgumentParser(
        description="Condo Admin AI - Fases 1 (Local), 2 (Google Drive) y 3 (Human-in-the-loop)"
    )
    parser.add_argument(
        "--storage",
        choices=["local", "gdrive"],
        default="local",
        help="Origen de archivos: 'local' (Fase 1) o 'gdrive' (Fase 2)",
    )
    parser.add_argument(
        "--notify-channel",
        choices=["console", "telegram", "whatsapp", "email"],
        default="console",
        help="Canal de notificación para Fase 3 (por defecto: console)",
    )
    parser.add_argument(
        "--review-pending",
        action="store_true",
        help="Abre el flujo interactivo de aprobación humana para mensajes pendientes (Fase 3)",
    )
    parser.add_argument(
        "--telegram-discover",
        action="store_true",
        help="Descubre automáticamente tus chat_id de Telegram (privado y grupo) usando TELEGRAM_BOT_TOKEN",
    )
    parser.add_argument(
        "--telegram-listen",
        action="store_true",
        help="Escucha en vivo los botones 'Aprobar y enviar' / 'Rechazar' en Telegram",
    )
    parser.add_argument(
        "--reconcile",
        action="store_true",
        help="Ejecuta conciliación automática de cuotas SPEI y detección de morosidad",
    )
    parser.add_argument(
        "--condominio",
        type=str,
        default=None,
        help="Nombre del condominio para conciliación (por defecto toma condominio_default)",
    )
    parser.add_argument(
        "--periodo",
        type=str,
        default=None,
        help="Periodo mensual YYYY-MM para conciliación (ej. 2026-12)",
    )
    parser.add_argument(
        "--bank-csv",
        type=Path,
        default=None,
        help="Ruta al CSV del estado de cuenta bancario para cruzar contra SPEI",
    )
    parser.add_argument(
        "--compare-quotes",
        action="store_true",
        help="Compara automáticamente las cotizaciones de proveedores con Gemini y genera Excel + recomendación",
    )
    parser.add_argument(
        "--filter",
        type=str,
        default="",
        help="Palabra clave opcional para filtrar cotizaciones (ej. 'impermeabilizacion')",
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Mantiene el detector corriendo continuamente",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=None,
        help="Segundos entre escaneos en modo --watch (por defecto toma WATCH_INTERVAL_SECONDS)",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Usa el extractor simulado (sin consumir llamadas a la API de Gemini)",
    )
    args = parser.parse_args()

    settings = Settings()

    if args.compare_quotes:
        from datetime import datetime
        from condo_ai.services.quote_comparator import QuoteComparatorService

        catalog = settings.load_catalog()
        condo_name = args.condominio or catalog.get("condominio_default") or settings.condominio_default
        periodo = args.periodo or datetime.now().strftime("%Y-%m")
        ledger_csv = settings.ledger_dir / f"{slugify(condo_name)}_registro.csv"

        svc = QuoteComparatorService(
            api_key=settings.effective_gemini_api_key,
            model_name=settings.gemini_model,
        )
        report = svc.compare_from_ledger(
            condominio=condo_name,
            periodo_mes=periodo,
            ledger_csv_path=ledger_csv,
            keyword_filter=args.filter,
        )
        if not report.quotes:
            console.print("[yellow]No se encontraron cotizaciones para comparar con ese filtro.[/yellow]")
            return

        table = Table(title=f"Comparativo de Cotizaciones — {condo_name} ({periodo})")
        table.add_column("Proveedor", style="cyan")
        table.add_column("Total", justify="right", style="bold")
        table.add_column("Superficie/Cant.")
        table.add_column("Garantía")
        table.add_column("Tiempo")
        table.add_column("Pago")
        for q in report.quotes:
            table.add_row(
                q.proveedor,
                f"{q.monto_total:,.2f} {q.moneda}",
                q.superficie_o_cantidad,
                q.garantia,
                q.tiempo_ejecucion,
                q.condiciones_pago,
            )
        console.print(table)
        console.print(
            Panel(
                f"[bold green]Proveedor recomendado:[/bold green] {report.recommendation.proveedor_recomendado}\n"
                f"[bold]Diferencia de precio:[/bold] {report.ahorro_maximo:,.2f} MXN ({report.porcentaje_ahorro:.1f}%)\n\n"
                f"{report.recommendation.resumen_ejecutivo}\n\n"
                + (
                    "[bold]Puntos a confirmar antes de contratar:[/bold]\n"
                    + "\n".join(f"• {p}" for p in report.recommendation.puntos_a_confirmar)
                    if report.recommendation.puntos_a_confirmar
                    else ""
                ),
                title="Recomendación para el Comité de Vigilancia",
                border_style="green",
            )
        )
        xlsx_out = svc.export_excel(report, settings.ledger_dir)
        console.print(f"[green]Excel comparativo generado:[/green] {xlsx_out.resolve()}")
        if args.storage == "gdrive" and settings.gdrive_registros_folder_id:
            gdrive_ledger = GoogleDriveExcelLedgerAdapter(
                ledger_dir=settings.ledger_dir,
                drive_registros_folder_id=settings.gdrive_registros_folder_id,
            )
            drive_url = gdrive_ledger._upload_or_update(xlsx_out)
            console.print(f"[cyan]Subido a Google Drive (Registros):[/cyan] {drive_url}")
        return

    if args.reconcile:
        from datetime import datetime
        from condo_ai.services.reconciler import ReconciliationService

        catalog = settings.load_catalog()
        condo_name = args.condominio or catalog.get("condominio_default") or settings.condominio_default
        periodo = args.periodo or datetime.now().strftime("%Y-%m")

        condo_cfg = next(
            (c for c in catalog.get("condominios", []) if c.get("nombre") == condo_name),
            {},
        )
        departamentos = list(condo_cfg.get("departamentos", []))
        cuota_mensual = float(condo_cfg.get("cuota_mensual", 2500.0))

        ledger_csv = settings.ledger_dir / f"{slugify(condo_name)}_registro.csv"
        svc = ReconciliationService()
        report = svc.reconcile(
            condominio=condo_name,
            periodo_mes=periodo,
            ledger_csv_path=ledger_csv,
            departamentos=departamentos,
            cuota_mensual=cuota_mensual,
            bank_csv_path=args.bank_csv,
        )
        xlsx_out = svc.export_excel(report, settings.ledger_dir)

        table = Table(title=f"Conciliación SPEI y Morosidad — {condo_name} ({periodo})")
        table.add_column("Unidad", style="cyan")
        table.add_column("Cuota", justify="right")
        table.add_column("SPEI Reportado", justify="right")
        table.add_column("Conciliado Banco", justify="right")
        table.add_column("Pendiente", justify="right")
        table.add_column("A Favor / Extra", justify="right")
        table.add_column("Estatus", style="bold")

        color_map = {
            "al_corriente": "green",
            "saldo_a_favor_o_extra": "blue",
            "pago_parcial": "yellow",
            "sin_confirmar_banco": "yellow",
            "moroso": "red",
        }
        for u in report.unit_balances:
            c = color_map.get(u.estatus, "white")
            table.add_row(
                u.unidad,
                f"{u.cuota_esperada:,.2f}",
                f"{u.total_reportado:,.2f}",
                f"{u.total_conciliado_banco:,.2f}",
                f"{u.saldo_pendiente:,.2f}",
                f"{u.saldo_a_favor:,.2f}",
                f"[{c}]{u.estatus}[/{c}]",
            )
        console.print(table)
        console.print(
            f"[bold]Esperado:[/bold] {report.total_esperado:,.2f} MXN  |  "
            f"[bold green]Conciliado banco:[/bold green] {report.total_conciliado:,.2f} MXN  |  "
            f"[bold red]Cartera vencida:[/bold red] {report.total_cartera_vencida:,.2f} MXN"
        )
        if report.unidentified_deposits:
            console.print("\n[bold magenta]Depósitos en banco SIN comprobante de vecino:[/bold magenta]")
            for dep in report.unidentified_deposits:
                console.print(f"  • {dep.fecha} | {dep.abono:,.2f} MXN | {dep.concepto} (Ref: {dep.referencia})")

        console.print(f"\n[green]Excel generado:[/green] {xlsx_out.resolve()}")
        if args.storage == "gdrive" and settings.gdrive_registros_folder_id:
            gdrive_ledger = GoogleDriveExcelLedgerAdapter(
                ledger_dir=settings.ledger_dir,
                drive_registros_folder_id=settings.gdrive_registros_folder_id,
            )
            drive_url = gdrive_ledger._upload_or_update(xlsx_out)
            console.print(f"[cyan]Subido a Google Drive (Registros):[/cyan] {drive_url}")
        return

    if args.telegram_discover:
        chats = TelegramMessagingAdapter.discover_chats(settings.telegram_bot_token)
        if not chats:
            console.print(
                "[yellow]No se encontraron chats recientes. Envíale un 'hola' a tu bot en Telegram "
                "y/o agrégalo a tu grupo, luego vuelve a correr este comando.[/yellow]"
            )
            return
        table = Table(title="Chats de Telegram detectados")
        table.add_column("chat_id", style="cyan")
        table.add_column("Tipo")
        table.add_column("Nombre")
        for c in chats:
            table.add_row(c["chat_id"], c["type"], c["name"])
        console.print(table)
        return

    if args.telegram_listen:
        tg = TelegramMessagingAdapter(
            bot_token=settings.telegram_bot_token,
            admin_chat_id=settings.telegram_admin_chat_id,
            group_chat_id=settings.telegram_group_chat_id,
        )
        queue = ApprovalQueueStore(settings.approval_queue_file)
        console.print(
            "[bold green]Escuchando botones de aprobación en Telegram[/bold green] "
            "(Ctrl+C para detener)..."
        )
        try:
            tg.listen_for_approvals(queue)
        except KeyboardInterrupt:
            console.print("\n[yellow]Escucha de Telegram detenida.[/yellow]")
        return

    if args.review_pending:
        _review_pending_interactive(settings=settings, notify_channel=args.notify_channel)
        return

    pipeline = build_pipeline(
        settings=settings,
        storage_mode=args.storage,
        use_mock=args.mock,
        notify_channel=args.notify_channel,
    )

    if args.watch:
        interval = args.interval or settings.watch_interval_seconds
        target_label = (
            f"Google Drive ({settings.gdrive_inbox_folder_id})"
            if args.storage == "gdrive"
            else str(settings.inbox_dir.resolve())
        )
        console.print(
            f"[bold green]Monitoreando[/bold green] {target_label} "
            f"cada {interval}s (canal: {args.notify_channel}, Ctrl+C para detener)..."
        )
        try:
            pipeline.watcher.watch(
                on_batch=lambda items: _render_outcomes(
                    [pipeline.process_item(i) for i in items], storage_mode=args.storage
                ),
                interval_seconds=interval,
            )
        except KeyboardInterrupt:
            console.print("\n[yellow]Monitoreo detenido por el usuario.[/yellow]")
    else:
        outcomes = pipeline.run_once()
        _render_outcomes(outcomes, storage_mode=args.storage)


if __name__ == "__main__":
    cli()
