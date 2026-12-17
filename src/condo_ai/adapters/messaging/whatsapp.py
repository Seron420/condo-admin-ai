"""Adaptador de WhatsApp compatible con Evolution API y WAHA (Fase 3)."""

from __future__ import annotations

import json
import urllib.request
from typing import Any

from condo_ai.adapters.messaging.base import DeliveryReceipt, MessagingAdapter


class WhatsAppEvolutionAdapter(MessagingAdapter):
    """Envía mensajes de WhatsApp usando una instancia de Evolution API (o WAHA)."""

    channel_name = "whatsapp"

    def __init__(
        self,
        api_url: str,
        api_key: str,
        instance_name: str,
        admin_number: str,
        group_jid: str,
        provider: str = "evolution",
    ) -> None:
        if not api_url or not admin_number:
            raise ValueError(
                "Falta configurar WHATSAPP_API_URL y WHATSAPP_ADMIN_NUMBER en .env."
            )
        self.api_url = api_url.rstrip("/")
        self.api_key = api_key
        self.instance_name = instance_name or "default"
        self.admin_number = admin_number
        self.group_jid = group_jid or admin_number
        self.provider = provider.lower()

    def build_send_request(self, recipient: str, text: str) -> tuple[str, dict[str, str], dict[str, Any]]:
        """Construye URL, headers y body compatibles con Evolution API o WAHA."""
        if self.provider == "waha":
            url = f"{self.api_url}/api/sendText"
            headers = {"Content-Type": "application/json", "X-Api-Key": self.api_key}
            body = {"session": self.instance_name, "chatId": recipient, "text": text}
            return url, headers, body

        # Evolution API v2 por defecto
        url = f"{self.api_url}/message/sendText/{self.instance_name}"
        headers = {"Content-Type": "application/json", "apikey": self.api_key}
        body = {"number": recipient, "text": text}
        return url, headers, body

    def _send(self, recipient: str, text: str) -> dict[str, Any]:
        url, headers, body = self.build_send_request(recipient, text)
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def send_approval_request(
        self,
        record_id: str,
        admin_message: str,
        neighbor_preview: str,
        file_url: str,
    ) -> DeliveryReceipt:
        text = (
            f"*[Aprobación requerida - {record_id}]*\n"
            f"{admin_message}\n\n"
            f"*Borrador para vecinos:*\n{neighbor_preview}\n\n"
            f"Documento: {file_url}"
        )
        result = self._send(self.admin_number, text)
        return DeliveryReceipt(
            channel=self.channel_name,
            recipient=self.admin_number,
            sent=True,
            external_id=str(result.get("key", {}).get("id") or result.get("id", "")),
            detail=f"Solicitud enviada por WhatsApp ({self.provider}) a la administradora.",
        )

    def send_neighbor_notice(
        self,
        record_id: str,
        condominio: str,
        neighbor_message: str,
        file_url: str,
    ) -> DeliveryReceipt:
        text = f"{neighbor_message}\n\nEnlace al documento: {file_url}"
        result = self._send(self.group_jid, text)
        return DeliveryReceipt(
            channel=self.channel_name,
            recipient=self.group_jid,
            sent=True,
            external_id=str(result.get("key", {}).get("id") or result.get("id", "")),
            detail=f"Aviso enviado por WhatsApp ({self.provider}) al grupo de {condominio}.",
        )
