"""Adaptadores de mensajería para Fase 3 (Consola, Telegram, WhatsApp Evolution/WAHA, Correo SMTP)."""

from condo_ai.adapters.messaging.base import DeliveryReceipt, MessagingAdapter
from condo_ai.adapters.messaging.console import ConsoleMessagingAdapter
from condo_ai.adapters.messaging.email_smtp import EmailSmtpAdapter
from condo_ai.adapters.messaging.telegram import TelegramMessagingAdapter
from condo_ai.adapters.messaging.whatsapp import WhatsAppEvolutionAdapter

__all__ = [
    "ConsoleMessagingAdapter",
    "DeliveryReceipt",
    "EmailSmtpAdapter",
    "MessagingAdapter",
    "TelegramMessagingAdapter",
    "WhatsAppEvolutionAdapter",
]
