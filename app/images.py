"""Gesichtsausschnitte und Fotos mit markiertem Gesicht."""
import io
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

FRAME = (40, 220, 110)


def _scaled_box(info, preview_w: int, preview_h: int) -> tuple[float, float, float, float]:
    """Gesichtsbox in Koordinaten der Vorschau. Bei unbrauchbaren Maßen: das ganze Bild."""
    if info.image_w <= 0 or info.image_h <= 0 or info.x2 <= info.x1 or info.y2 <= info.y1:
        return 0.0, 0.0, float(preview_w), float(preview_h)
    sx, sy = preview_w / info.image_w, preview_h / info.image_h
    return info.x1 * sx, info.y1 * sy, info.x2 * sx, info.y2 * sy


def crop_box(info, preview_w: int, preview_h: int, margin: float = 0.4) -> tuple[int, int, int, int]:
    x1, y1, x2, y2 = _scaled_box(info, preview_w, preview_h)
    side = max(x2 - x1, y2 - y1)
    half = side / 2 + side * margin
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    left, top = max(0, round(cx - half)), max(0, round(cy - half))
    right, bottom = min(preview_w, round(cx + half)), min(preview_h, round(cy + half))
    if right <= left or bottom <= top:
        return 0, 0, preview_w, preview_h
    return left, top, right, bottom


def _open(preview: bytes) -> Image.Image:
    return ImageOps.exif_transpose(Image.open(io.BytesIO(preview))).convert("RGB")


def _jpeg(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return out.getvalue()


def face_crop(info, preview: bytes, size: int = 320) -> bytes:
    image = _open(preview)
    crop = image.crop(crop_box(info, *image.size))
    crop.thumbnail((size, size))
    return _jpeg(crop)


def photo_with_box(info, preview: bytes) -> bytes:
    image = _open(preview)
    x1, y1, x2, y2 = (round(v) for v in _scaled_box(info, *image.size))
    ImageDraw.Draw(image).rectangle((x1, y1, max(x2, x1 + 1), max(y2, y1 + 1)), outline=FRAME, width=4)
    return _jpeg(image)


class ImageCache:
    """Legt fertige Ausschnitte als Dateien ab, damit sie nicht jedes Mal neu berechnet werden."""

    _SAFE = re.compile(r"^[A-Za-z0-9-]+$")

    def __init__(self, dir: Path):
        self._dir = Path(dir)
        self._dir.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path | None:
        return self._dir / f"{key}.jpg" if self._SAFE.match(key) else None

    def get(self, key: str) -> bytes | None:
        path = self._path(key)
        if path is None or not path.exists():
            return None
        return path.read_bytes()

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        if path is not None:
            path.write_bytes(data)
