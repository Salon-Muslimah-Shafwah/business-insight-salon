import time

import jwt
import pytest
from fastapi.testclient import TestClient

import api, insight_engine

PASSWORD = "password-khusus-pengujian"
SECRET = "kunci-jwt-khusus-pengujian-sepanjang-32-byte"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("OWNER_PASSWORD", PASSWORD)
    monkeypatch.setenv("JWT_SECRET", SECRET)
    with TestClient(api.app, base_url="https://testserver") as client:
        yield client


@pytest.fixture
def c(client):
    login = client.post("/token", json={"password": PASSWORD})
    assert login.status_code == 200
    client.cookies.clear()
    client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
    return client


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_endpoint_terlindungi(client):
    for path in ("/", "/insights", "/aturan"):
        response = client.get(path)
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
    assert client.get("/aturan", headers={"Authorization": "Bearer abc"}).status_code == 401


def test_login_dan_cookie_laporan(client):
    gagal = client.post("/token", json={"password": "salah"})
    assert gagal.status_code == 403
    assert "set-cookie" not in gagal.headers

    login = client.post("/token", json={"password": PASSWORD})
    assert login.status_code == 200
    assert login.json()["expires_in"] == 1800
    assert login.headers["Cache-Control"] == "no-store"
    cookie = login.headers["set-cookie"].lower()
    assert all(flag in cookie for flag in ("httponly", "secure", "samesite=strict", "path=/"))
    laporan = client.get("/")
    assert laporan.status_code == 200
    assert laporan.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("perubahan, kunci, algoritme", [
    ({"exp": 1}, SECRET, "HS256"),
    ({"exp": None}, SECRET, "HS256"),
    ({"sub": "staff"}, SECRET, "HS256"),
    ({"aud": "layanan-lain"}, SECRET, "HS256"),
    ({}, "x" * 32, "HS256"),
    ({}, "", "none"),
])
def test_jwt_tidak_valid(client, perubahan, kunci, algoritme):
    klaim = {"sub": "owner", "aud": api.JWT_AUDIENS, "exp": int(time.time()) + 60}
    klaim.update(perubahan)
    token = jwt.encode(klaim, kunci, algorithm=algoritme)
    response = client.get("/aturan", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_auth_belum_dikonfigurasi(client, monkeypatch):
    monkeypatch.delenv("JWT_SECRET")
    assert client.post("/token", json={"password": PASSWORD}).status_code == 503
    assert client.get("/aturan", headers={"Authorization": "Bearer abc"}).status_code == 503
    assert client.get("/health").status_code == 200


def test_insights_ok(c):
    r = c.get("/insights"); assert r.status_code == 200
    j = r.json(); assert 3 <= len(j["insight"]) <= 5
    assert j["label"] == "Berdasarkan data contoh (sintetis)"
    assert all(i["narasi"] for i in j["insight"])

def test_cache_dipakai(c):
    c.get("/insights"); k = api._cache["kunci"]; h = api._cache["hasil"]
    c.get("/insights"); assert api._cache["hasil"] is h and api._cache["kunci"] == k

def test_data_tidak_ada(c, monkeypatch, tmp_path):
    monkeypatch.setattr(api, "DATA_DIR", str(tmp_path))
    r = c.get("/insights"); assert r.status_code == 404 and r.json()["kode_error"] == "DATA_TIDAK_ADA"

def test_engine_gagal(c, monkeypatch):
    def boom(*a, **k): raise ValueError("x")
    monkeypatch.setattr(insight_engine, "jalankan", boom); api._cache.update(kunci=None, hasil=None)
    r = c.get("/insights"); assert r.status_code == 500 and r.json()["kode_error"] == "ENGINE_GAGAL"

def test_timeout(c, monkeypatch):
    monkeypatch.setattr(api, "TIMEOUT_DETIK", 0.05)
    monkeypatch.setattr(insight_engine, "jalankan", lambda *a, **k: time.sleep(0.5) or {})
    api._cache.update(kunci=None, hasil=None)
    r = c.get("/insights"); assert r.status_code == 504 and r.json()["kode_error"] == "TIMEOUT"

def test_aturan_dan_docs(c, client):
    assert len(c.get("/aturan").json()["aturan"]) == 14
    c.headers.pop("Authorization")
    schema = client.get("/openapi.json").json()
    assert schema["paths"]["/insights"]["get"]["security"] == [{"HTTPBearer": []}]
    assert client.get("/docs").status_code == 200


def test_laporan_dan_cache_forecast(c, monkeypatch, tmp_path):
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
