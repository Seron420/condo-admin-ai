"""Adaptador de correo electrónico (SMTP) para aprobaciones y comunicados a vecinos (Fase 3)."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage

from condo_ai.adapters.messaging.base import DeliveryReceipt, MessagingAdapter


class EmailSmtpAdapter(MessagingAdapter):
    """Envía correos vía SMTP (ej. Gmail con contraseña de aplicación o servidor propio)."""

    channel_name = "email"

    def __init__(
        self,
        smtp_host: str,
        smtp_port: int,
        smtp_user: str,
        smtp_password: str,
        admin_email: str,
        neighbors_emails: list[str],
    ) -> None:
        if not smtp_host or not smtp_user or not smtp_password or not admin_email:
            raise ValueError(
                "Faltan credenciales SMTP (SMTP_HOST, SMTP_USER, SMTP_PASSWORD, ADMIN_EMAIL) en .env."
            )
        self.smtp_host = smtp_host
        self.smtp_port = smtp_port
        self.smtp_user = smtp_user
        self.smtp_password = smtp_password
        self.admin_email = admin_email
        self.neighbors_emails = neighbors_emails or [admin_email]

    def _send_email(self, recipients: list[str], subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["From"] = self.smtp_user
        msg["To"] = ", ".join(recipients)
        msg["Subject"] = subject
        msg.set_content(body)

        with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=20) as server:
            server.starttls()
            server.login(self.smtp_user, self.smtp_password)
            server.send_message(msg)

    def send_approval_request(
        self,
        record_id: str,
        admin_message: str,
        neighbor_preview: str,
        file_url: str,
    ) -> DeliveryReceipt:
        subject = f"[Aprobación requerida] Documento {record_id}"
        body = (
            f"{admin_message}\n\n"
            f"--- Borrador para vecinos ---\n{neighbor_preview}\n\n"
            f"Documento: {file_url}\n"
        )
        self._send_email([self.admin_email], subject, body)
        return DeliveryReceipt(
            channel=self.channel_name,
            recipient=self.admin_email,
            sent=True,
            external_id=f"smtp-admin-{record_id}",
            detail="Correo de solicitud enviado a la administradora.",
        )

    def send_neighbor_notice(
        self,
        record_id: str,
        condominio: str,
        neighbor_message: str,
        file_url: str,
    ) -> DeliveryReceipt:
        subject = f"[{condominio}] Nuevo documento disponible ({record_id})"
        body = f"{neighbor_message}\n\nEnlace al documento:\n{file_url}\n"
        self._send_email(self.neighbors_emails, subject, body)
        return DeliveryReceipt(
            channel=self.channel_name,
            recipient=", ".join(self.neighbors_emails),
            sent=True,
            external_id=f"smtp-vecinos-{record_id}",
            detail=f"Correo enviado a {len(self.neighbors_emails)} destinatarios de {condominio}.",
        )
