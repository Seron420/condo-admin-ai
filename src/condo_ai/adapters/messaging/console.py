"""Adaptador de consola para pruebas locales del flujo Human-in-the-loop sin servicios externos."""

from __future__ import annotations

from condo_ai.adapters.messaging.base import DeliveryReceipt, MessagingAdapter


class ConsoleMessagingAdapter(MessagingAdapter):
    """Registra solicitudes y envíos en memoria/consola para pruebas seguras."""

    channel_name = "console"

    def __init__(self) -> None:
        self.sent_admin: list[dict[str, str]] = []
        self.sent_neighbors: list[dict[str, str]] = []

    def send_approval_request(
        self,
        record_id: str,
        admin_message: str,
        neighbor_preview: str,
        file_url: str,
    ) -> DeliveryReceipt:
        self.sent_admin.append(
            {
                "record_id": record_id,
                "admin_message": admin_message,
                "neighbor_preview": neighbor_preview,
                "file_url": file_url,
            }
        )
        return DeliveryReceipt(
            channel=self.channel_name,
            recipient="administradora_consola",
            sent=True,
            external_id=f"console-admin-{record_id}",
            detail="Solicitud de aprobación registrada en cola local.",
        )

    def send_neighbor_notice(
        self,
        record_id: str,
        condominio: str,
        neighbor_message: str,
        file_url: str,
    ) -> DeliveryReceipt:
        self.sent_neighbors.append(
            {
                "record_id": record_id,
                "condominio": condominio,
                "neighbor_message": neighbor_message,
                "file_url": file_url,
            }
        )
        return DeliveryReceipt(
            channel=self.channel_name,
            recipient=f"grupo_{condominio}",
            sent=True,
            external_id=f"console-vecinos-{record_id}",
            detail="Envío simulado en consola (aprobado por administradora).",
        )
