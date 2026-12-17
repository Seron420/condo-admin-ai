"""Interfaz común para los canales de notificación (Consola, Telegram, WhatsApp, Correo)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class DeliveryReceipt:
    """Confirmación auditable de un envío o solicitud de aprobación."""

    channel: str
    recipient: str
    sent: bool
    external_id: Optional[str] = None
    detail: str = ""


class MessagingAdapter(ABC):
    """Contrato común que implementan todos los canales de Fase 3."""

    channel_name: str = "base"

    @abstractmethod
    def send_approval_request(
        self,
        record_id: str,
        admin_message: str,
        neighbor_preview: str,
        file_url: str,
    ) -> DeliveryReceipt:
        """Envía a la administradora la solicitud de confirmación Human-in-the-loop."""

    @abstractmethod
    def send_neighbor_notice(
        self,
        record_id: str,
        condominio: str,
        neighbor_message: str,
        file_url: str,
    ) -> DeliveryReceipt:
        """Envía el mensaje final a los vecinos SOLO después de la aprobación humana."""
