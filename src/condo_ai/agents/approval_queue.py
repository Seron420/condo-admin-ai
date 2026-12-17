"""Cola persistente de aprobaciones Human-in-the-loop (Fase 3)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from condo_ai.adapters.messaging.base import DeliveryReceipt, MessagingAdapter
from condo_ai.models.document import EstadoNotificacion


class PendingNotification(BaseModel):
    """Notificación en espera de aprobación de la administradora antes de enviarse a vecinos."""

    id_registro: str
    condominio: str
    tipo_documento: str
    monto: float
    moneda: str = "MXN"
    mensaje_administradora: str
    mensaje_vecinos: str
    url_archivo: str
    estado: EstadoNotificacion = EstadoNotificacion.PENDIENTE_APROBACION
    canal_envio: Optional[str] = None
    creado_en: str = Field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    decidido_en: Optional[str] = None
    detalle_envio: str = ""


class ApprovalQueueStore:
    """Persiste las notificaciones pendientes/aprobadas en un archivo JSON auditable."""

    def __init__(self, queue_file: Path) -> None:
        self.queue_file = Path(queue_file)
        self.queue_file.parent.mkdir(parents=True, exist_ok=True)

    def load_all(self) -> list[PendingNotification]:
        if not self.queue_file.exists():
            return []
        raw = json.loads(self.queue_file.read_text(encoding="utf-8"))
        return [PendingNotification.model_validate(item) for item in raw]

    def _save_all(self, items: list[PendingNotification]) -> None:
        payload = [item.model_dump(mode="json") for item in items]
        self.queue_file.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def enqueue(self, notification: PendingNotification) -> PendingNotification:
        items = self.load_all()
        # Evitar duplicar el mismo id_registro + condominio en la cola
        for existing in items:
            if existing.id_registro == notification.id_registro and existing.condominio == notification.condominio:
                return existing
        items.append(notification)
        self._save_all(items)
        return notification

    def list_pending(self) -> list[PendingNotification]:
        return [
            item
            for item in self.load_all()
            if item.estado == EstadoNotificacion.PENDIENTE_APROBACION
        ]

    def find_pending_by_id(self, id_registro: str) -> Optional[PendingNotification]:
        for item in self.list_pending():
            if item.id_registro == id_registro:
                return item
        return None

    def approve_and_send(
        self,
        id_registro: str,
        condominio: str,
        messenger: MessagingAdapter,
        edited_message: Optional[str] = None,
    ) -> DeliveryReceipt:
        items = self.load_all()
        for item in items:
            if item.id_registro == id_registro and item.condominio == condominio:
                if edited_message:
                    item.mensaje_vecinos = edited_message.strip()
                item.estado = EstadoNotificacion.APROBADO_ENVIO
                receipt = messenger.send_neighbor_notice(
                    record_id=item.id_registro,
                    condominio=item.condominio,
                    neighbor_message=item.mensaje_vecinos,
                    file_url=item.url_archivo,
                )
                item.estado = EstadoNotificacion.ENVIADO if receipt.sent else EstadoNotificacion.APROBADO_ENVIO
                item.canal_envio = receipt.channel
                item.decidido_en = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                item.detalle_envio = receipt.detail
                self._save_all(items)
                return receipt
        raise KeyError(f"No se encontró la notificación {id_registro} ({condominio}) en la cola.")

    def reject(self, id_registro: str, condominio: str, reason: str = "Rechazado por administradora") -> None:
        items = self.load_all()
        for item in items:
            if item.id_registro == id_registro and item.condominio == condominio:
                item.estado = EstadoNotificacion.OMITIDO
                item.decidido_en = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                item.detalle_envio = reason
                self._save_all(items)
                return
        raise KeyError(f"No se encontró la notificación {id_registro} ({condominio}) en la cola.")
