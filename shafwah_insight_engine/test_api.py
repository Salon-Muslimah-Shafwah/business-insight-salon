import asyncio, time
from fastapi.testclient import TestClient
import api, insight_engine

c = TestClient(api.app)

def test_health():
    assert c.get("/health").json()["status"] == "ok"

def test_insights_ok():
    r = c.get("/insights"); assert r.status_code == 200
    j = r.json(); assert 3 <= len(j["insight"]) <= 5
    assert j["label"] == "Berdasarkan data contoh (sintetis)"
    assert all(i["narasi"] for i in j["insight"])

def test_cache_dipakai():
    c.get("/insights"); k = api._cache["kunci"]; h = api._cache["hasil"]
    c.get("/insights"); assert api._cache["hasil"] is h and api._cache["kunci"] == k

def test_data_tidak_ada(monkeypatch, tmp_path):
    monkeypatch.setattr(api, "DATA_DIR", str(tmp_path))
    r = c.get("/insights"); assert r.status_code == 404 and r.json()["kode_error"] == "DATA_TIDAK_ADA"

def test_engine_gagal(monkeypatch):
    def boom(*a, **k): raise ValueError("x")
    monkeypatch.setattr(insight_engine, "jalankan", boom); api._cache.update(kunci=None, hasil=None)
    r = c.get("/insights"); assert r.status_code == 500 and r.json()["kode_error"] == "ENGINE_GAGAL"

def test_timeout(monkeypatch):
    monkeypatch.setattr(api, "TIMEOUT_DETIK", 0.05)
    monkeypatch.setattr(insight_engine, "jalankan", lambda *a, **k: time.sleep(0.5) or {})
    api._cache.update(kunci=None, hasil=None)
    r = c.get("/insights"); assert r.status_code == 504 and r.json()["kode_error"] == "TIMEOUT"

def test_aturan_dan_docs():
    assert len(c.get("/aturan").json()["aturan"]) == 14
    assert c.get("/openapi.json").status_code == 200 and c.get("/docs").status_code == 200


def test_laporan_dan_cache_forecast(monkeypatch, tmp_path):
    import shutil
    from pathlib import Path

    folder = tmp_path / "data"
    shutil.copytree(Path(api.DATA_DIR), folder)
    monkeypatch.setattr(api, "DATA_DIR", str(folder))
    laporan = c.get("/")
    assert laporan.status_code == 200
    assert "7 item diprediksi" in laporan.text
    (folder / "forecasting-7-hari.csv").unlink()
    hasil = c.get("/insights").json()
    assert any(item["id"] == "INS-08" for item in hasil["dilewati"])
