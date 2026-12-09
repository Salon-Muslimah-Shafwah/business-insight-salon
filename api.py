"""REST API Smart Business Insight (FastAPI). Dokumentasi interaktif: /docs (Swagger).

Jalankan:  uvicorn api:app --reload
Konfigurasi lewat environment: DATA_DIR, ATURAN_PATH, TIMEOUT_DETIK.
"""
import asyncio, json, os, time
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

import insight_engine
from laporan import render_laporan

DATA_DIR = os.getenv("DATA_DIR", "data")
ATURAN_PATH = os.getenv("ATURAN_PATH", "aturan_insight.json")
TIMEOUT_DETIK = float(os.getenv("TIMEOUT_DETIK", "20"))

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


class GalatResponse(BaseModel):
    kode_error: str
    pesan: str


class Galat(Exception):
    def __init__(self, status: int, kode: str, pesan: str):
        self.status, self.kode, self.pesan = status, kode, pesan


@app.exception_handler(Galat)
async def galat_handler(_: Request, e: Galat):
    return JSONResponse(status_code=e.status, content={"kode_error": e.kode, "pesan": e.pesan})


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


@app.get("/insights", response_model=HasilInsight,
         responses={404: {"model": GalatResponse}, 500: {"model": GalatResponse}, 504: {"model": GalatResponse}},
         summary="Ambil 3-5 insight terbaru untuk dashboard owner")
async def ambil_insight():
    if not Path(ATURAN_PATH).exists():
        raise Galat(500, "ATURAN_TIDAK_ADA", "File aturan insight tidak ditemukan.")
    for nama in ("transaksi_bersih_v2.csv", "transaksi_dengan_komisi.csv", "agregat_harian.csv",
                 "segmentasi_rfm.csv", "customer_bersih.csv"):
        if not (Path(DATA_DIR) / nama).exists():
            raise Galat(404, "DATA_TIDAK_ADA", f"File data {nama} tidak ditemukan.")
    try:
        return await asyncio.wait_for(run_in_threadpool(_hitung), timeout=TIMEOUT_DETIK)
    except asyncio.TimeoutError:
        raise Galat(504, "TIMEOUT", f"Perhitungan insight melebihi {TIMEOUT_DETIK:g} detik.")
    except Exception as e:  # kegagalan engine tidak boleh menjatuhkan dashboard
        raise Galat(500, "ENGINE_GAGAL", f"Perhitungan insight gagal: {type(e).__name__}")


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def laporan():
    return render_laporan(await ambil_insight())


@app.get("/aturan", summary="Lihat aturan, ambang, dan template (hanya baca)")
def lihat_aturan():
    if not Path(ATURAN_PATH).exists():
        raise Galat(500, "ATURAN_TIDAK_ADA", "File aturan insight tidak ditemukan.")
    c = json.load(open(ATURAN_PATH, encoding="utf-8"))
    return {"versi": c["versi"], "pengaturan": c["pengaturan"],
            "aturan": [{k: a[k] for k in ("id", "nama", "tingkat", "topik", "ambang", "aktif")} for a in c["aturan"]]}
