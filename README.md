# Shafwah Business Insight

API dan laporan operasional untuk Salon Muslimah Shafwah. Engine membaca data transaksi, pelanggan, komisi, dan segmentasi RFM dari CSV, lalu memilih 3–5 insight untuk pemilik salon berdasarkan aturan di `aturan_insight.json`.

## Struktur proyek

| Path | Fungsi |
| --- | --- |
| `api.py` | Entry point FastAPI |
| `insight_engine.py` | Evaluasi aturan dan penyusunan insight |
| `forecast.py` | Perbandingan transaksi aktual dengan forecast |
| `laporan.py` | Render laporan HTML |
| `aturan_insight.json` | Ambang, template narasi, dan aturan aktif |
| `requirements.txt` | Dependensi runtime |
| `forecasting-7-hari.csv` | Contoh forecast per kategori |

Workspace lokal menyimpan input di `data/`, keluaran di `artifacts/`, tes di `tests/`, dan notebook demo di `notebooks/`.

## Menjalankan API di komputer lokal

Jalankan dari root repositori dengan Python 3.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn api:app --reload
```

Buka laporan di `http://localhost:8000/` atau dokumentasi Swagger di `http://localhost:8000/docs`. Untuk cek apakah proses API hidup, jalankan `curl http://localhost:8000/health`.

## Data untuk laporan

Simpan lima CSV input berikut di `data/` pada root repositori atau di direktori yang ditunjuk oleh `DATA_DIR`.

| File | Isi |
| --- | --- |
| `transaksi_bersih_v2.csv` | Item dan nilai transaksi |
| `transaksi_dengan_komisi.csv` | Komisi per item |
| `agregat_harian.csv` | Ringkasan transaksi dan omzet harian |
| `customer_bersih.csv` | Data pelanggan dan kunjungan |
| `segmentasi_rfm.csv` | Segmen dan riwayat belanja pelanggan |

Repositori menyertakan [`forecasting-7-hari.csv`](forecasting-7-hari.csv) di root. Salin file ini ke direktori data untuk mengaktifkan perbandingan forecast (INS-08), selama periode forecast sesuai dengan data transaksi. API tetap bisa menjalankan aturan lain tanpa forecast. Jika salah satu dari lima CSV wajib belum tersedia, `/insights` mengembalikan `404 DATA_TIDAK_ADA`.

## Deploy

Dari root repositori, instal dependensi dan arahkan `DATA_DIR` ke direktori CSV di server.

```bash
python -m pip install -r requirements.txt
DATA_DIR=/path/ke/data python -m uvicorn api:app --host 0.0.0.0 --port "${PORT:-8000}"
```

| Variabel | Default | Fungsi |
| --- | --- | --- |
| `DATA_DIR` | `data` | Direktori CSV input |
| `ATURAN_PATH` | `aturan_insight.json` | File konfigurasi aturan insight |
| `TIMEOUT_DETIK` | `20` | Batas waktu perhitungan insight |

Path relatif dihitung dari direktori kerja proses API. Setelah deploy, cek `/health` untuk proses API dan `/insights` untuk memastikan data terbaca.

## Tes lokal

Dari workspace yang memiliki `tests/` dan CSV input, jalankan perintah ini dari root.

```bash
python -m pip install -r tests/requirements.txt
python -m pytest -q tests
```

## Endpoint

| Endpoint | Respons |
| --- | --- |
| `GET /` | Laporan HTML |
| `GET /health` | Status proses API |
| `GET /insights` | Insight terbaru dalam JSON |
| `GET /aturan` | Versi dan ringkasan aturan insight |
| `GET /docs` | Dokumentasi Swagger |
