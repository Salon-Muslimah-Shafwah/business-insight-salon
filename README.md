# Shafwah Business Insight

API dan laporan operasional untuk Salon Muslimah Shafwah. Engine membaca data transaksi, pelanggan, komisi, dan segmentasi RFM dari CSV, lalu memilih 3–5 insight untuk pemilik salon berdasarkan aturan di `aturan_insight.json`.

## Struktur proyek

| Path | Fungsi |
| --- | --- |
| `api.py` | Entry point FastAPI |
| `insight_engine.py` | Evaluasi aturan dan penyusunan insight |
| `forecast.py` | Perbandingan transaksi aktual dengan forecast |
| `prakiraan.py` | Prakiraan 7 hari per kategori (`POST /forecast`), dilatih ulang dari data yang dikirim |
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
export JWT_SECRET="$(python -c 'import secrets; print(secrets.token_hex(32))')"
export OWNER_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
python -m uvicorn api:app --reload
```

Buka `http://localhost:8000/docs`, jalankan `POST /token` dengan body `{"password": "<nilai OWNER_PASSWORD>"}`, lalu buka `http://localhost:8000/` di browser yang sama. Login menyimpan JWT di cookie `HttpOnly` selama 30 menit. Gunakan HTTPS saat deploy agar browser mengirim cookie dan kredensial secara aman. [Perilaku cookie Secure di localhost](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie#secure)

Untuk akses dari klien API, ambil `access_token` dari respons `POST /token` dan kirim lewat header `Authorization: Bearer <access_token>`. Di Swagger, tempel token lewat tombol **Authorize**. Jalankan `curl http://localhost:8000/health` untuk mengecek proses API tanpa token.

## Data untuk laporan

Simpan lima CSV input berikut di `data/` pada root repositori atau di direktori yang ditunjuk oleh `DATA_DIR`.

| File | Isi |
| --- | --- |
| `transaksi_bersih_v2.csv` | Item dan nilai transaksi |
| `transaksi_dengan_komisi_pro_rata.csv` | Komisi per item dengan pro-rata paket dan pembulatan per treatment |
| `agregat_harian.csv` | Ringkasan transaksi dan omzet harian |
| `customer_bersih.csv` | Data pelanggan dan kunjungan |
| `segmentasi_rfm.csv` | Segmen dan riwayat belanja pelanggan |

Repositori menyertakan [`forecasting-7-hari.csv`](forecasting-7-hari.csv) di root. Salin file ini ke direktori data untuk mengaktifkan perbandingan forecast (INS-08), selama periode forecast sesuai dengan data transaksi. API tetap bisa menjalankan aturan lain tanpa forecast. Jika salah satu dari lima CSV wajib belum tersedia, `/insights` mengembalikan `404 DATA_TIDAK_ADA`.

## Deploy

Dari root repositori, instal dependensi dan arahkan `DATA_DIR` ke direktori CSV di server. Atur `JWT_SECRET` dan `OWNER_PASSWORD` melalui konfigurasi rahasia server sebelum menyalakan API.

```bash
python -m pip install -r requirements.txt
DATA_DIR=/path/ke/data python -m uvicorn api:app --host 0.0.0.0 --port "${PORT:-8000}"
```

| Variabel | Default | Fungsi |
| --- | --- | --- |
| `DATA_DIR` | `data` | Direktori CSV input |
| `ATURAN_PATH` | `aturan_insight.json` | File konfigurasi aturan insight |
| `TIMEOUT_DETIK` | `20` | Batas waktu perhitungan insight |
| `JWT_SECRET` | Wajib untuk autentikasi | Kunci HS256 acak minimal 32 byte. Gunakan nilai yang sama di semua instance layanan. |
| `OWNER_PASSWORD` | Wajib untuk autentikasi | Kata sandi acak pemilik minimal 16 byte dan berbeda dari `JWT_SECRET`. |

Path relatif dihitung dari direktori kerja proses API. Setelah deploy, cek `/health` untuk proses API dan akses `/insights` dengan token untuk memastikan data terbaca.

## Tes lokal

Tes memakai CSV sintetis yang dibuat otomatis. Jalankan perintah ini dari root repositori.

```bash
python -m pip install -r tests/requirements.txt
python -m pytest -q tests
```

## Endpoint

| Endpoint | Respons |
| --- | --- |
| `GET /` | Laporan HTML dengan JWT |
| `GET /health` | Status proses API |
| `POST /token` | JWT akses pemilik yang berlaku 30 menit |
| `GET /insights` | Insight terbaru dalam JSON dengan JWT |
| `POST /forecast` | Prakiraan jumlah layanan 7 hari per kategori dengan JWT. Isi: `sampai` (hari terakhir yang lengkap) dan `data` (`tanggal`, `kategori`, `jumlah`). Random Forest dibandingkan dengan rata-rata hari yang sama, dan yang errornya lebih kecil dipakai. Butuh minimal 56 hari; kurang dari itu `cukup: false`. |
| `GET /aturan` | Versi dan ringkasan aturan insight dengan JWT |
| `GET /docs` | Dokumentasi Swagger |
