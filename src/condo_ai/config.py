"""Carga centralizada de configuración desde .env y config/condominios.yaml."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuración del sistema cargada desde variables de entorno y .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = Field(default="", description="API Key de Google Gemini")
    google_api_key: str = Field(default="", description="API Key directa de Google Gemini (GOOGLE_API_KEY)")
    gemini_model: str = Field(default="gemini-3.5-flash-lite", description="Modelo multimodal de Gemini")

    @property
    def effective_gemini_api_key(self) -> str:
        return (self.google_api_key or self.gemini_api_key).strip()

    condominio_default: str = Field(default="Residencial Demo")
    confianza_minima: float = Field(default=0.75, ge=0.0, le=1.0)
    watch_interval_seconds: int = Field(default=10, ge=2)

    data_dir: Path = Field(default=Path("./data"))
    config_file: Path = Field(default=Path("./config/condominios.yaml"))

    # Fase 2: IDs de carpetas en Google Drive
    gdrive_root_folder_id: str = Field(default="")
    gdrive_inbox_folder_id: str = Field(default="")
    gdrive_processed_folder_id: str = Field(default="")
    gdrive_review_folder_id: str = Field(default="")
    gdrive_registros_folder_id: str = Field(default="")

    # Fase 3: Canales de notificación (Human-in-the-loop)
    telegram_bot_token: str = Field(default="")
    telegram_admin_chat_id: str = Field(default="")
    telegram_group_chat_id: str = Field(default="")

    whatsapp_provider: str = Field(default="evolution")  # evolution | waha
    whatsapp_api_url: str = Field(default="")
    whatsapp_api_key: str = Field(default="")
    whatsapp_instance: str = Field(default="default")
    whatsapp_admin_number: str = Field(default="")
    whatsapp_group_jid: str = Field(default="")

    smtp_host: str = Field(default="")
    smtp_port: int = Field(default=587)
    smtp_user: str = Field(default="")
    smtp_password: str = Field(default="")
    admin_email: str = Field(default="")
    neighbors_emails: str = Field(default="")  # correos separados por coma

    @property
    def inbox_dir(self) -> Path:
        return self.data_dir / "01_por_procesar"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "02_procesados"

    @property
    def review_dir(self) -> Path:
        return self.data_dir / "03_revision_manual"

    @property
    def ledger_dir(self) -> Path:
        return self.data_dir / "registros"

    @property
    def approval_queue_file(self) -> Path:
        return self.data_dir / "notificaciones_pendientes.json"

    def ensure_directories(self) -> None:
        """Crea las carpetas locales necesarias si aún no existen."""
        for directory in (self.inbox_dir, self.processed_dir, self.review_dir, self.ledger_dir):
            directory.mkdir(parents=True, exist_ok=True)

    def load_catalog(self) -> dict[str, Any]:
        """Carga el catálogo de condominios y reglas desde YAML."""
        if not self.config_file.exists():
            return {
                "condominio_default": self.condominio_default,
                "condominios": [],
                "categorias_validas": [],
                "reglas_validacion": {
                    "confianza_minima": self.confianza_minima,
                    "extensiones_permitidas": [".pdf", ".jpg", ".jpeg", ".png", ".webp"],
                },
            }
        with self.config_file.open("r", encoding="utf-8") as fh:
            return yaml.safe_load(fh) or {}

    def load_condominio_aliases(self) -> dict[str, str]:
        """Construye un diccionario {alias_o_razon_social: nombre_canonico} desde config/condominios.yaml."""
        catalog = self.load_catalog()
        aliases: dict[str, str] = {}
        for condo in catalog.get("condominios", []):
            canonical = (condo.get("nombre") or "").strip()
            if not canonical:
                continue
            aliases[canonical] = canonical
            if condo.get("slug"):
                aliases[str(condo["slug"])] = canonical
            for alias in [*condo.get("aliases", []), *condo.get("razones_sociales", [])]:
                if alias:
                    aliases[str(alias)] = canonical
        return aliases
