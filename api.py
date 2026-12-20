"""REST API Smart Business Insight (FastAPI). Dokumentasi interaktif: /docs (Swagger).

Jalankan:  uvicorn api:app --reload
Konfigurasi lewat environment: DATA_DIR, ATURAN_PATH, TIMEOUT_DETIK, JWT_SECRET, OWNER_PASSWORD.
"""
import asyncio, json, os, time
from datetime import date, timedelta
from hmac import compare_digest
from pathlib import Path
from typing import Any, Optional

import jwt
from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, SecretStr

import insight_engine
import prakiraan
from laporan import render_laporan

DATA_DIR = os.getenv("DATA_DIR", "data")
ATURAN_PATH = os.getenv("ATURAN_PATH", "aturan_insight.json")
TIMEOUT_DETIK = float(os.getenv("TIMEOUT_DETIK", "20"))
JWT_MASA_BERLAKU = 30 * 60
JWT_AUDIENS = "shafwah-business-insight"
JWT_COOKIE = "__Host-insight_token"
bearer = HTTPBearer(auto_error=False, bearerFormat="JWT")

app = FastAPI(title="Smart Business Insight - Salon Muslimah Shafwah", version="0.1",
              description="Mengubah data transaksi menjadi 3-5 insight naratif berbahasa Indonesia untuk owner. "
                          "Selama demo, semua angka berasal dari data sintetis (lihat field `label`).")


class Insight(BaseModel):
    id: str = Field(examples=["INS-04"])
    nama: str
    tingkat: str = Field(description="peringatan | peluang | info")
    topik: str
    skor: float = Field(description="angka/ambang, dibatasi 2,0; dipakai untuk urutan")
    narasi: str
    tindakan: str
    angka: dict[str, Any] = Field(default_factory=dict, description="angka pendukung")
    perlu_konfirmasi: Optional[str] = None


class Dilewati(BaseModel):
    id: str
    alasan: str


class TidakTerpilih(BaseModel):
    id: str
    alasan: str
    skor: float


class HasilInsight(BaseModel):
    versi_aturan: str
    data_sampai: str
    label: str
    insight: list[Insight]
    dilewati: list[Dilewati]
    tidak_terpilih: list[TidakTerpilih]
    peringatan_sistem: list[str]


class JumlahHarian(BaseModel):
    tanggal: date
    kategori: str = Field(min_length=1, max_length=120)
    jumlah: int = Field(ge=0, le=10_000)


class PermintaanPrakiraan(BaseModel):
    sampai: date = Field(description="hari terakhir yang datanya lengkap; prakiraan mulai sehari setelahnya")
    data: list[JumlahHarian] = Field(max_length=30_000)


class GalatResponse(BaseModel):
    kode_error: str
    pesan: str


class Galat(Exception):
    def __init__(self, status: int, kode: str, pesan: str):
        self.status, self.kode, self.pesan = status, kode, pesan


@app.exception_handler(Galat)
async def galat_handler(_: Request, e: Galat):
    return JSONResponse(status_code=e.status, content={"kode_error": e.kode, "pesan": e.pesan})


def _konfigurasi_auth() -> tuple[bytes, bytes]:
    secret = os.getenv("JWT_SECRET", "").encode()
    password = os.getenv("OWNER_PASSWORD", "").encode()
    if len(secret) < 32 or len(password) < 16 or compare_digest(secret, password):
        raise HTTPException(503, "Autentikasi belum dikonfigurasi.")
    return secret, password


@app.post("/token", summary="Terbitkan token akses pemilik")
def buat_token(response: Response, password: SecretStr = Body(embed=True)):
    secret, password_owner = _konfigurasi_auth()
    if not compare_digest(password.get_secret_value().encode(), password_owner):
        raise HTTPException(403, "Kata sandi salah.")
    token = jwt.encode(
        {"sub": "owner", "aud": JWT_AUDIENS, "exp": int(time.time()) + JWT_MASA_BERLAKU},
        secret,
        algorithm="HS256",
    )
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(JWT_COOKIE, token, max_age=JWT_MASA_BERLAKU,
                        secure=True, httponly=True, samesite="strict")
    return {"access_token": token, "token_type": "bearer", "expires_in": JWT_MASA_BERLAKU}


def wajib_jwt(request: Request, response: Response,
              kredensial: Optional[HTTPAuthorizationCredentials] = Depends(bearer)) -> None:
    token = kredensial.credentials if kredensial else request.cookies.get(JWT_COOKIE)
    if token:
        secret, _ = _konfigurasi_auth()
        try:
            jwt.decode(token, secret, algorithms=["HS256"], audience=JWT_AUDIENS,
                       subject="owner", options={"require": ["exp", "sub"]})
        except jwt.InvalidTokenError:
            pass
        else:
            response.headers["Cache-Control"] = "no-store"
            return
    raise HTTPException(401, "Token akses diperlukan atau tidak valid.",
                        headers={"WWW-Authenticate": "Bearer"})


# cache sederhana: dihitung ulang bila file data/aturan berubah
_cache: dict = {"kunci": None, "hasil": None}

def _kunci():
    files = [Path(ATURAN_PATH)] + sorted(Path(DATA_DIR).glob("*.csv"))
    return tuple((str(f), f.stat().st_mtime_ns) for f in files if f.exists())

def _hitung():
    kunci = _kunci()
    if _cache["kunci"] == kunci and _cache["hasil"] is not None:
        return _cache["hasil"]
    hasil = json.loads(json.dumps(insight_engine.jalankan(DATA_DIR, ATURAN_PATH), default=float))
    _cache.update(kunci=kunci, hasil=hasil)
    return hasil


@app.get("/health", summary="Cek layanan hidup")
def health():
    return {"status": "ok", "waktu": int(time.time())}


@app.get("/insights", response_model=HasilInsight, dependencies=[Depends(wajib_jwt)],
         responses={404: {"model": GalatResponse}, 500: {"model": GalatResponse}, 504: {"model": GalatResponse}},
         summary="Ambil 3-5 insight terbaru untuk dashboard owner")
async def ambil_insight():
    if not Path(ATURAN_PATH).exists():
        raise Galat(500, "ATURAN_TIDAK_ADA", "File aturan insight tidak ditemukan.")
    for nama in ("transaksi_bersih_v2.csv", "transaksi_dengan_komisi_pro_rata.csv", "agregat_harian.csv",
                 "segmentasi_rfm.csv", "customer_bersih.csv"):
        if not (Path(DATA_DIR) / nama).exists():
            raise Galat(404, "DATA_TIDAK_ADA", f"File data {nama} tidak ditemukan.")
    try:
        return await asyncio.wait_for(run_in_threadpool(_hitung), timeout=TIMEOUT_DETIK)
    except asyncio.TimeoutError:
        raise Galat(504, "TIMEOUT", f"Perhitungan insight melebihi {TIMEOUT_DETIK:g} detik.")
    except Exception as e:  # kegagalan engine tidak boleh menjatuhkan dashboard
        raise Galat(500, "ENGINE_GAGAL", f"Perhitungan insight gagal: {type(e).__name__}")


# def biasa: FastAPI menjalankannya di thread terpisah, jadi pelatihan model tidak menahan /health.
@app.post("/forecast", dependencies=[Depends(wajib_jwt)], responses={422: {"model": GalatResponse}},
          summary="Prakiraan jumlah layanan 7 hari per kategori dari data yang dikirim")
def ambil_prakiraan(permintaan: PermintaanPrakiraan):
    awal = permintaan.sampai - timedelta(days=prakiraan.MAKS_HARI)
    if any(not awal < b.tanggal <= permintaan.sampai for b in permintaan.data):
        raise Galat(422, "TANGGAL_DI_LUAR_RENTANG",
                    f"Tanggal data harus dalam {prakiraan.MAKS_HARI} hari sampai {permintaan.sampai}.")
    return prakiraan.prakirakan([b.model_dump() for b in permintaan.data], permintaan.sampai)


@app.get("/", response_class=HTMLResponse, include_in_schema=False, dependencies=[Depends(wajib_jwt)])
async def laporan():
    return render_laporan(await ambil_insight())


@app.get("/aturan", dependencies=[Depends(wajib_jwt)], summary="Lihat aturan, ambang, dan template (hanya baca)")
def lihat_aturan():
    if not Path(ATURAN_PATH).exists():
        raise Galat(500, "ATURAN_TIDAK_ADA", "File aturan insight tidak ditemukan.")
    c = json.load(open(ATURAN_PATH, encoding="utf-8"))
    return {"versi": c["versi"], "pengaturan": c["pengaturan"],
            "aturan": [{k: a[k] for k in ("id", "nama", "tingkat", "topik", "ambang", "aktif")} for a in c["aturan"]]}
