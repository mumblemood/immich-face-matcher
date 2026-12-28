import io
from dataclasses import replace

from PIL import Image

from app.db import FaceInfo
from app.images import ImageCache, crop_box, face_crop, photo_with_box

INFO = FaceInfo("f", "a", None, image_w=1000, image_h=500, x1=400, y1=100, x2=600, y2=300)


def make_jpeg(w, h, color=(40, 90, 160)):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "JPEG")
    return buf.getvalue()


def test_crop_box_scales_squares_and_adds_margin():
    assert crop_box(INFO, 500, 250) == (160, 10, 340, 190)   # Box 200..300/50..150 -> Quadrat 100 -> +40 je Seite


def test_crop_box_makes_tall_boxes_square():
    tall = replace(INFO, x1=450, x2=550)                      # 100 breit, 200 hoch
    left, top, right, bottom = crop_box(tall, 1000, 500, margin=0.0)
    assert (right - left, bottom - top) == (200, 200) and (left + right) // 2 == 500


def test_crop_box_clamped_to_image():
    edge = replace(INFO, x1=0, y1=0, x2=100, y2=100)
    box = crop_box(edge, 1000, 500)
    assert box[:2] == (0, 0) and box[2] <= 1000 and box[3] <= 500


def test_crop_box_survives_broken_dimensions():
    broken = replace(INFO, image_w=0, image_h=0)
    left, top, right, bottom = crop_box(broken, 500, 250)
    assert 0 <= left < right <= 500 and 0 <= top < bottom <= 250


def test_face_crop_is_small_jpeg():
    out = Image.open(io.BytesIO(face_crop(INFO, make_jpeg(2000, 1000))))
    assert out.format == "JPEG" and max(out.size) <= 320


def test_photo_with_box_keeps_size_and_draws_frame():
    out = Image.open(io.BytesIO(photo_with_box(INFO, make_jpeg(500, 250)))).convert("RGB")
    assert out.size == (500, 250)
    r, g, b = out.getpixel((200, 100))          # linke Kante des Rahmens (Box 200..300 / 50..150)
    assert g > 180 and r < 120                  # Rahmen ist grün, nicht mehr die Bildfarbe


def test_cache_roundtrip(tmp_path):
    c = ImageCache(tmp_path / "crops")
    assert c.get("f") is None
    c.put("f", b"x")
    assert c.get("f") == b"x"


def test_cache_ignores_unsafe_keys(tmp_path):
    c = ImageCache(tmp_path)
    c.put("../x", b"x")
    assert c.get("../x") is None and not (tmp_path.parent / "x.jpg").exists()
