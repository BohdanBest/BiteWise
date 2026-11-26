import io
from PIL import Image
from fastapi.testclient import TestClient

from app.main import app


def _make_jpeg_bytes(size=(256, 256), color=(200, 120, 60)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color=color).save(buf, format="JPEG")
    return buf.getvalue()


def test_health_endpoint():
    with TestClient(app) as client:
        resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "model_used" in body
    assert "num_classes" in body


def test_recognize_rejects_non_image():
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/recognize",
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )
    assert resp.status_code == 400


def test_recognize_rejects_corrupted_image():
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/recognize",
            files={"file": ("bad.jpg", b"not-a-valid-jpeg", "image/jpeg")},
        )
    assert resp.status_code == 400


def test_recognize_valid_image_returns_contract():
    img_bytes = _make_jpeg_bytes()
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/recognize",
            files={"file": ("test.jpg", img_bytes, "image/jpeg")},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert "class_id" in body
    assert "confidence" in body
    assert 0.0 <= body["confidence"] <= 1.0
    assert body["filename"] == "test.jpg"
    assert "model_used" in body
