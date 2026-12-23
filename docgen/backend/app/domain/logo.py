"""The logo of an organisation. Whatever is uploaded is read as a picture and written again, so nothing else that is in the file is kept."""
from __future__ import annotations

import hashlib
import io
import warnings

from PIL import Image, ImageOps

MOST_BYTES = 3 * 1024 * 1024
MOST_PIXELS = 25_000_000
SIZE = (720, 160)          # it is shown about 32 pixels high; this stays sharp on every screen
FORMATS = ("PNG", "JPEG", "WEBP")


def read(data: bytes) -> tuple[bytes, str]:
    """A small PNG, and a mark that changes with the picture. ValueError says what is wrong."""
    if not data:
        raise ValueError("The file is empty.")
    if len(data) > MOST_BYTES:
        raise ValueError("The file is larger than 3 MB. Use a smaller picture.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            im = Image.open(io.BytesIO(data), formats=FORMATS)
            if im.width * im.height > MOST_PIXELS:
                raise ValueError("The picture has too many pixels. Use a smaller one.")
            im = ImageOps.exif_transpose(im).convert("RGBA")
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("This is not a PNG, JPG or WebP picture.") from e
    if min(im.size) < 16:
        raise ValueError("The picture is too small. It should be at least 64 pixels high.")
    if box := im.getchannel("A").getbbox():       # the empty space around it would make it look smaller
        im = im.crop(box)
    im.thumbnail(SIZE, Image.Resampling.LANCZOS)
    out = io.BytesIO()
    im.save(out, "PNG", optimize=True)
    return out.getvalue(), hashlib.sha256(out.getvalue()).hexdigest()[:12]
