"""Product image uploads. The original bytes are never stored or served."""
import os
import uuid

from flask import current_app
from PIL import Image, ImageOps, UnidentifiedImageError

ALLOWED_FORMATS = ("JPEG", "PNG", "WEBP")
MAX_PIXELS = 24_000_000
MAX_SIDE = 1000


def save_image(upload):
    """Decode, shrink and re-encode an upload. Returns a path under static/."""
    try:
        image = Image.open(upload.stream, formats=ALLOWED_FORMATS)
        if image.width * image.height > MAX_PIXELS:
            raise ValueError("That image is too large. Use one under 24 megapixels.")
        image = ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError):
        raise ValueError("Upload a valid JPG, PNG or WebP image.") from None
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    name = f"{uuid.uuid4().hex}.jpg"
    os.makedirs(current_app.config["UPLOAD_FOLDER"], exist_ok=True)
    image.save(os.path.join(current_app.config["UPLOAD_FOLDER"], name), "JPEG", quality=85)
    return f"uploads/{name}"


def delete_image(path):
    """Remove an uploaded file. Bundled illustrations are left alone."""
    if path and path.startswith("uploads/"):
        try:
            os.remove(os.path.join(current_app.config["UPLOAD_FOLDER"],
                                   os.path.basename(path)))
        except OSError:
            pass
