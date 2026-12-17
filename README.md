# Condo Admin AI — Fases 1, 2 y 3

Sistema modular multi-agente con **Gemini multimodal** para automatizar la lectura, clasificación, validación, archivo en Google Drive, registro auditable en Excel/CSV y notificaciones *Human-in-the-loop* para administración de condominios.

## Arquitectura por fases (todas implementadas)
- **Fase 1 (MVP Local):** Carpeta local (`data/01_por_procesar/`), lector con `google-genai` (`gemini-3.5-flash-lite`), validador anti-duplicados (`SHA-256` + duplicado lógico), renombrado sin `$` y registro en Excel mensual + CSV.
- **Fase 2 (Google Drive + Alias):** Adaptadores `GoogleDriveStorageAdapter` y `GoogleDriveExcelLedgerAdapter` + normalización de alias de condominios en `config/condominios.yaml`.
- **Fase 3 (Human-in-the-loop y Mensajería):** Cola persistente de aprobaciones (`data/notificaciones_pendientes.json`) y adaptadores listos para **Consola**, **Telegram Bot**, **WhatsApp (Evolution API / WAHA)** y **Correo SMTP**.

## Instalación rápida

```bash
cd condo-admin-ai
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

## Comandos principales

```bash
# Fase 1: Procesar carpeta local con Gemini
condo-ai

# Fase 2: Procesar tu carpeta 01_Por_Procesar en Google Drive con Gemini
condo-ai --storage gdrive

# Fase 2 + 3: Monitoreo continuo de Drive enviando alertas de aprobación por Telegram / WhatsApp / Email
condo-ai --storage gdrive --watch --interval 15 --notify-channel telegram

# Fase 3: Revisar, editar, aprobar o rechazar notificaciones pendientes (Human-in-the-loop)
condo-ai --review-pending --notify-channel console
# (cambia 'console' por 'telegram', 'whatsapp' o 'email' cuando configures tus credenciales en .env)
```

## Pruebas automatizadas

```bash
pytest -v
```
