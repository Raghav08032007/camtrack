"""One-QR installer onboarding SVG generator (no Flask imports)."""

import io
import qrcode
import qrcode.image.svg


def generate_qr_svg(payload_url: str) -> str:
    """Generate a clean, scannable SVG QR code string for installer onboarding."""
    factory = qrcode.image.svg.SvgPathImage
    img = qrcode.make(payload_url, image_factory=factory, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue().decode("utf-8")
