"""Genera 5 archivos ficticios realistas (imágenes y PDFs) en data/01_por_procesar/ para probar la Fase 1."""

from __future__ import annotations

from pathlib import Path

from fpdf import FPDF
from PIL import Image, ImageDraw, ImageFilter, ImageFont

INBOX_DIR = Path(__file__).resolve().parent.parent / "data" / "01_por_procesar"


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def _load_bold_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return _load_font(size)


def create_ticket_image(path: Path) -> None:
    """1. Ticket de gasto en PNG (Ferretería)."""
    img = Image.new("RGB", (540, 720), color=(252, 250, 242))
    draw = ImageDraw.Draw(img)
    font_title = _load_bold_font(26)
    font_bold = _load_bold_font(20)
    font_body = _load_font(18)

    y = 35
    lines = [
        ("FERRETERIA EL CLAVO S.A. DE C.V.", font_title),
        ("RFC: FEC980412AB3", font_body),
        ("Av. Reforma 410, Col. Centro, CDMX", font_body),
        ("-" * 42, font_body),
        ("TICKET DE COMPRA  |  FOLIO: TKT-4421", font_bold),
        ("Fecha: 2026-12-05   Hora: 11:42", font_body),
        ("Cliente: Residencial Demo", font_body),
        ("-" * 42, font_body),
        ("1x Sello mecanico bomba 1HP      $620.00", font_body),
        ("1x Valvula check bronce 1\"       $480.50", font_body),
        ("1x Mano de obra reparacion       $750.00", font_body),
        ("-" * 42, font_body),
        ("SUBTOTAL:                     $1,595.26", font_body),
        ("IVA (16%):                      $255.24", font_body),
        ("TOTAL PAGADO:              $1,850.50 MXN", font_bold),
        ("-" * 42, font_body),
        ("Forma de pago: Tarjeta debito", font_body),
        ("Concepto: Reparacion bomba de agua", font_body),
        ("Gracias por su compra", font_body),
    ]
    for text, font in lines:
        draw.text((35, y), text, fill=(25, 25, 25), font=font)
        y += 34

    img.save(path, format="PNG")


def create_spei_image(path: Path) -> None:
    """2. Comprobante de pago SPEI de vecino en PNG."""
    img = Image.new("RGB", (560, 740), color=(244, 247, 252))
    draw = ImageDraw.Draw(img)
    font_header = _load_bold_font(24)
    font_amount = _load_bold_font(34)
    font_bold = _load_bold_font(19)
    font_body = _load_font(18)

    # Encabezado bancario simulado
    draw.rectangle([(0, 0), (560, 110)], fill=(15, 58, 122))
    draw.text((35, 38), "COMPROBANTE SPEI - TRANSFERENCIA EXITOSA", fill=(255, 255, 255), font=font_bold)

    # Tarjeta blanca
    draw.rectangle([(25, 130), (535, 705)], fill=(255, 255, 255), outline=(210, 220, 235), width=2)

    draw.text((45, 155), "Importe transferido:", fill=(100, 110, 125), font=font_body)
    draw.text((45, 185), "$2,500.00 MXN", fill=(15, 120, 60), font=font_amount)

    details = [
        ("Fecha de operacion:", "2026-12-06"),
        ("Condominio:", "Residencial Demo"),
        ("Unidad / Depto:", "Depto 302"),
        ("Concepto:", "Cuota mantenimiento diciembre Depto 302"),
        ("Banco ordenante:", "BBVA Mexico"),
        ("Cuenta beneficiaria:", "Administracion Residencial Demo"),
        ("Clave de rastreo SPEI:", "2026120640014B2C998877"),
        ("Numero de autorizacion:", "AUT-884210"),
        ("Estatus:", "LIQUIDADA"),
    ]
    y = 255
    for label, value in details:
        draw.text((45, y), label, fill=(95, 105, 120), font=font_body)
        draw.text((45, y + 22), value, fill=(20, 25, 35), font=font_bold)
        y += 50

    img.save(path, format="PNG")


def create_blurry_image(path: Path) -> None:
    """3. Imagen intencionalmente borrosa para probar la cuarentena (03_revision_manual)."""
    img = Image.new("RGB", (480, 360), color=(230, 230, 225))
    draw = ImageDraw.Draw(img)
    font = _load_font(16)
    draw.text((40, 80), "Ticket ilegible ??? $???", fill=(130, 130, 130), font=font)
    draw.text((40, 130), "Fecha: ??/??/????", fill=(145, 145, 145), font=font)
    draw.text((40, 180), "Total: ######", fill=(140, 140, 140), font=font)
    img = img.filter(ImageFilter.GaussianBlur(radius=7))
    img.save(path, format="JPEG", quality=35)


def create_cfe_invoice_pdf(path: Path) -> None:
    """4. Factura PDF ficticia de CFE (Servicios_CFE_Agua)."""
    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)

    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "CFE SUMINISTRADOR DE SERVICIOS BASICOS", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 7, "FACTURA ELECTRONICA CFDI 4.0 (DOCUMENTO FICTICIO DE PRUEBA)", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(5)

    rows = [
        "Fecha de emision: 2026-12-03",
        "Folio Fiscal (UUID): 9F8E7D6C-5B4A-3210-ABCD-1234567890EF",
        "Receptor: Condominio Residencial Demo A.C.",
        "Servicio: Energia electrica areas comunes y elevadores",
        "Periodo facturado: 01 Oct 2026 - 30 Nov 2026",
        "Subtotal: $3,724.14 MXN",
        "IVA (16%): $595.86 MXN",
        "TOTAL A PAGAR: $4,320.00 MXN",
        "Fecha limite de pago: 2026-12-18",
    ]
    for line in rows:
        pdf.cell(0, 8, line, new_x="LMARGIN", new_y="NEXT")

    pdf.output(str(path))


def create_notice_pdf(path: Path) -> None:
    """5. Aviso / circular PDF para vecinos (monto 0.00)."""
    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)

    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "AVISO IMPORTANTE PARA RESIDENTES", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Condominio: Residencial Demo  |  Fecha: 2026-12-07", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(6)

    pdf.set_font("Helvetica", "", 11)
    body = (
        "Estimados vecinos,\n\n"
        "Les informamos que el proximo sabado 12 de diciembre de 2026, en un horario de "
        "09:00 a 12:00 horas, se llevara a cabo la fumigacion preventiva trimestral en "
        "areas comunes, pasillos, cuarto de basura y estacionamiento.\n\n"
        "Les pedimos mantener a sus mascotas dentro de sus departamentos durante dicho horario "
        "y evitar transitar por las zonas recien aplicadas.\n\n"
        "Este comunicado es unicamente informativo y no representa ningun cargo adicional.\n\n"
        "Atentamente,\n"
        "Administracion - Residencial Demo"
    )
    pdf.multi_cell(0, 7, body)
    pdf.output(str(path))


def main() -> None:
    INBOX_DIR.mkdir(parents=True, exist_ok=True)
    targets = [
        (INBOX_DIR / "ticket_ferreteria_bomba.png", create_ticket_image),
        (INBOX_DIR / "comprobante_spei_depto302.png", create_spei_image),
        (INBOX_DIR / "factura_cfe_diciembre.pdf", create_cfe_invoice_pdf),
        (INBOX_DIR / "aviso_fumigacion_diciembre.pdf", create_notice_pdf),
        (INBOX_DIR / "ticket_borroso_prueba.jpg", create_blurry_image),
    ]
    for target, builder in targets:
        builder(target)
        print(f"Creado: {target}")


if __name__ == "__main__":
    main()
