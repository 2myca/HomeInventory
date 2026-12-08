"""Bounded image normalization; no original upload or metadata retained."""
import base64
import binascii
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 1024 * 1024
MAX_ENCODED = 4 * ((MAX_BYTES + 2) // 3)
MAX_PIXELS = 12_000_000


def normalize_custom_image(payload):
    if not isinstance(payload, dict) or set(payload) != {"image"}:
        raise ValueError("Expected image")
    encoded = payload["image"]
    if encoded is None:
        return None
    if not isinstance(encoded, str) or not 1 <= len(encoded) <= MAX_ENCODED:
        raise ValueError("Invalid image size")
    try:
        raw = base64.b64decode(encoded, validate=True)
        if not 1 <= len(raw) <= MAX_BYTES:
            raise ValueError("Invalid image size")
        with Image.open(BytesIO(raw), formats=["JPEG", "PNG"]) as image:
            if image.width * image.height > MAX_PIXELS or getattr(image, "n_frames", 1) != 1:
                raise ValueError("Invalid image dimensions")
            image.load()
            oriented = ImageOps.exif_transpose(image)
            oriented.thumbnail((1280, 1280))
            # Fresh RGB image deliberately discards EXIF, ICC, text, GPS
            # and other metadata; flatten transparency on a white surface.
            rgba = oriented.convert("RGBA")
            clean = Image.new("RGB", rgba.size, "white")
            clean.paste(rgba, mask=rgba.getchannel("A"))
            output = BytesIO()
            clean.save(output, format="JPEG", quality=82)
            result = output.getvalue()
            if len(result) > MAX_BYTES:
                raise ValueError("Normalized image too large")
            return result
    except (binascii.Error, OSError, UnidentifiedImageError, Image.DecompressionBombError, OverflowError, SyntaxError):
        raise ValueError("Invalid JPEG or PNG image") from None


def custom_image_state(row):
    return {"image": base64.b64encode(row.custom_image).decode("ascii") if row.custom_image else None,
            "version": row.version}


def media_thumbnail(image):
    """Small independently stored JPEG for scrolling library/attachment pages."""
    with Image.open(BytesIO(image), formats=["JPEG"]) as source:
        source.thumbnail((160, 160))
        output = BytesIO()
        source.convert("RGB").save(output, format="JPEG", quality=65)
        return output.getvalue()
