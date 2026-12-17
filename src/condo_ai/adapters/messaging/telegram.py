"""Adaptador de Telegram Bot API con botones interactivos Human-in-the-loop (Fase 3)."""

from __future__ import annotations

import json
import time
import urllib.request
from typing import TYPE_CHECKING, Any, Optional

from condo_ai.adapters.messaging.base import DeliveryReceipt, MessagingAdapter

if TYPE_CHECKING:
    from condo_ai.agents.approval_queue import ApprovalQueueStore


class TelegramMessagingAdapter(MessagingAdapter):
    """Envía solicitudes con botones táctiles (Aprobar / Rechazar) y avisos al grupo de vecinos."""

    channel_name = "telegram"

    def __init__(
        self,
        bot_token: str,
        admin_chat_id: str,
        group_chat_id: str,
    ) -> None:
        if not bot_token or not admin_chat_id:
            raise ValueError(
                "Falta configurar TELEGRAM_BOT_TOKEN y TELEGRAM_ADMIN_CHAT_ID en .env."
            )
        self.bot_token = bot_token
        self.admin_chat_id = str(admin_chat_id)
        self.group_chat_id = str(group_chat_id or admin_chat_id)

    def _post(self, method: str, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"https://api.telegram.org/bot{self.bot_token}/{method}"
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))

    @staticmethod
    def discover_chats(bot_token: str) -> list[dict[str, str]]:
        """Consulta getUpdates para descubrir automáticamente los chat_id privados y de grupo."""
        if not bot_token:
            raise ValueError("Falta configurar TELEGRAM_BOT_TOKEN.")
        url = (
            f"https://api.telegram.org/bot{bot_token}/getUpdates"
            "?allowed_updates=%5B%22message%22%2C%22my_chat_member%22%2C%22callback_query%22%5D"
        )
        with urllib.request.urlopen(url, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        seen: dict[str, dict[str, str]] = {}
        for update in data.get("result", []):
            msg = update.get("message") or update.get("my_chat_member") or {}
            chat = msg.get("chat") or {}
            chat_id = str(chat.get("id", ""))
            if not chat_id:
                continue
            title = chat.get("title") or chat.get("username") or chat.get("first_name") or "Sin nombre"
            seen[chat_id] = {
                "chat_id": chat_id,
                "type": str(chat.get("type", "")),
                "name": str(title),
            }
        return list(seen.values())

    def build_approval_payload(
        self,
        record_id: str,
        admin_message: str,
        neighbor_preview: str,
        file_url: str,
    ) -> dict[str, Any]:
        text = (
            f"🔔 Aprobación requerida ({record_id})\n\n"
            f"{admin_message}\n\n"
            f"📝 Mensaje propuesto para vecinos:\n{neighbor_preview}\n\n"
            f"📎 Documento: {file_url}"
        )
        return {
            "chat_id": self.admin_chat_id,
            "text": text,
            "reply_markup": {
                "inline_keyboard": [
                    [
                        {"text": "✅ Aprobar y enviar", "callback_data": f"approve:{record_id}"},
                        {"text": "❌ Rechazar", "callback_data": f"reject:{record_id}"},
                    ]
                ]
            },
        }

    def send_approval_request(
        self,
        record_id: str,
        admin_message: str,
        neighbor_preview: str,
        file_url: str,
    ) -> DeliveryReceipt:
        payload = self.build_approval_payload(record_id, admin_message, neighbor_preview, file_url)
        result = self._post("sendMessage", payload)
        msg_id = str(result.get("result", {}).get("message_id", ""))
        return DeliveryReceipt(
            channel=self.channel_name,
            recipient=self.admin_chat_id,
            sent=bool(result.get("ok")),
            external_id=msg_id,
            detail="Solicitud con botones táctiles enviada a la administradora por Telegram.",
        )

    def send_neighbor_notice(
        self,
        record_id: str,
        condominio: str,
        neighbor_message: str,
        file_url: str,
    ) -> DeliveryReceipt:
        text = f"{neighbor_message}\n\n📎 Enlace al documento: {file_url}"
        result = self._post(
            "sendMessage",
            {
                "chat_id": self.group_chat_id,
                "text": text,
            },
        )
        msg_id = str(result.get("result", {}).get("message_id", ""))
        return DeliveryReceipt(
            channel=self.channel_name,
            recipient=self.group_chat_id,
            sent=bool(result.get("ok")),
            external_id=msg_id,
            detail=f"Aviso enviado al grupo de Telegram de {condominio}.",
        )

    def _handle_callback(
        self,
        callback: dict[str, Any],
        approval_queue: "ApprovalQueueStore",
    ) -> Optional[str]:
        callback_id = callback.get("id", "")
        data = str(callback.get("data", ""))
        message = callback.get("message") or {}
        chat_id = str((message.get("chat") or {}).get("id", ""))
        message_id = message.get("message_id")
        original_text = str(message.get("text", ""))

        # Seguridad: solo aceptar clics del chat autorizado de la administradora
        if chat_id != self.admin_chat_id:
            self._post(
                "answerCallbackQuery",
                {"callback_query_id": callback_id, "text": "No autorizado.", "show_alert": True},
            )
            return None

        if ":" not in data:
            return None
        action, record_id = data.split(":", 1)
        pending = approval_queue.find_pending_by_id(record_id)
        if not pending:
            self._post(
                "answerCallbackQuery",
                {"callback_query_id": callback_id, "text": f"{record_id} ya fue procesado."},
            )
            return None

        if action == "approve":
            approval_queue.approve_and_send(pending.id_registro, pending.condominio, self)
            status_line = f"✅ APROBADO Y ENVIADO ({record_id})"
            toast = f"Enviado a vecinos ({record_id})"
        elif action == "reject":
            approval_queue.reject(pending.id_registro, pending.condominio)
            status_line = f"❌ RECHAZADO — no enviado ({record_id})"
            toast = f"Rechazado ({record_id})"
        else:
            return None

        self._post("answerCallbackQuery", {"callback_query_id": callback_id, "text": toast})
        if message_id is not None:
            self._post(
                "editMessageText",
                {
                    "chat_id": chat_id,
                    "message_id": message_id,
                    "text": f"{original_text}\n\n{status_line}",
                },
            )
        return status_line

    def listen_for_approvals(
        self,
        approval_queue: "ApprovalQueueStore",
        poll_interval: int = 3,
    ) -> None:
        """Escucha clics en los botones Aprobar/Rechazar de Telegram en tiempo real."""
        offset: Optional[int] = None
        while True:
            payload: dict[str, Any] = {"timeout": 10, "allowed_updates": ["callback_query"]}
            if offset is not None:
                payload["offset"] = offset
            response = self._post("getUpdates", payload)
            for update in response.get("result", []):
                offset = int(update["update_id"]) + 1
                callback = update.get("callback_query")
                if callback:
                    result = self._handle_callback(callback, approval_queue)
                    if result:
                        print(result, flush=True)
            time.sleep(poll_interval)
