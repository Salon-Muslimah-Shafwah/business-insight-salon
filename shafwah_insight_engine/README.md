# Prototype Engine Smart Business Insight Naratif

Mengubah metrik data salon menjadi 3-5 butir kesimpulan naratif berbahasa Indonesia untuk owner.

## Cara pakai
    python -m pip install -r requirements.txt
    python insight_engine.py --json hasil_insight.json --html ../hasil-insight.html
    pytest -q test_engine.py

## Alur
1. Muat data: `transaksi_bersih_v2.csv`, `customer_bersih.csv`, `transaksi_dengan_komisi.csv`, `agregat_harian.csv`, `segmentasi_rfm.csv`.
2. Filter (dari `aturan_insight.json`): buang batch buku lama (sebelum 2026-06-16), layanan tidak dikenal, stylist dummy.
3. Hitung metrik dan evaluasi tiap aturan INS-01..INS-14 (termasuk INS-08 jika forecast tersedia). Ambang, template, dan saran dibaca dari JSON, jadi bisa diubah tanpa mengubah kode.
4. Seleksi: urut peringatan > peluang > info, lalu skor (angka/ambang, dibatasi 2,0); maks 2 per topik; maks 5.
5. Narasi: isi template dengan angka berformat Indonesia dan beri label data sintetis.

## Keputusan desain (bisa diubah)
- Tanggal acuan = tanggal data terakhir (2026-10-31), bukan hari ini.
- INS-02: naik -> info, turun -> peringatan. INS-04: naik -> peluang, turun -> peringatan.
- INS-09: z-score dibandingkan sesama hari (akhir pekan vs hari kerja) agar pola akhir pekan tidak dianggap anomali. Hanya 7 hari terakhir yang diperiksa (`lookback_hari`, bisa ditambahkan di JSON).
- INS-07 dihitung per transaksi (bukan per item). INS-12 memakai bulan berjalan vs rata-rata 3 bulan sebelumnya.
- Filter `kecualikan_customer_id: [1]` hanya dipakai pada aturan member (INS-10/13/14). Pada omzet, Pelanggan Umum tetap dihitung karena merupakan mayoritas omzet.
- INS-05: Prapti (pemilik, dikonfirmasi 3 Des 2026) dikeluarkan dari perbandingan lewat `kecualikan_stylist` di JSON. Dengan 4 stylist lain, tidak ada yang menyimpang >25%, jadi insight ini tidak muncul.
- Skor tiap aturan = angka/ambang; skala antar aturan tidak sepenuhnya sebanding, jadi ini heuristik awal.

## Catatan data (3 Des 2026)
- Memakai `transaksi_bersih_v2.csv` dan `customer_bersih.csv` (SCRUM-18 terbaru). ID member di RFM cocok 250/250 dengan v2, jadi masalah ID lama sudah selesai (file `transaksi_bersih.csv` lama masih 71 pelanggan).
- Komisi final diambil dari SCRUM-19 lewat `item_id` (hanya customer_id/customer_name yang berbeda antara v1 dan v2).

## Forecast tujuh hari

INS-08 membandingkan jumlah item per kategori pada tujuh hari terakhir transaksi valid dengan tujuh hari sesudahnya pada `data/forecasting-7-hari.csv`. Aturan memakai kategori yang punya transaksi aktual dan memilih perubahan terbesar relatif terhadap ambang di JSON. Jika tanggal forecast tidak lengkap atau file belum tersedia, alasannya muncul di `dilewati` dan aturan lain tetap berjalan.

Saat memperbarui forecast, ganti CSV di folder data dengan file baru secara atomik (tulis ke file sementara, lalu rename). API menghitung ulang saat versi file berubah. Pembuatan forecast terjadwal berada di luar proses API.

## API (FastAPI + Swagger)
    pip install -r requirements.txt
    uvicorn api:app --host 0.0.0.0 --port 8000

Buka `http://localhost:8000/` untuk laporan dan `http://localhost:8000/docs` untuk Swagger.
Jalankan dari folder ini. Di server, pastikan `DATA_DIR` dan `ATURAN_PATH` menunjuk ke file yang tersedia.

| Endpoint | Fungsi |
|---|---|
| `GET /insights` | 3-5 insight untuk dashboard owner (cache; dihitung ulang bila file data/aturan berubah) |
| `GET /aturan` | Lihat aturan, ambang, versi (hanya baca) |
| `GET /health` | Cek layanan hidup |

Kode error (format `{"kode_error", "pesan"}`): `DATA_TIDAK_ADA` (404), `ATURAN_TIDAK_ADA` (500), `ENGINE_GAGAL` (500), `TIMEOUT` (504).
Konfigurasi lewat environment: `DATA_DIR`, `ATURAN_PATH`, `TIMEOUT_DETIK` (default 20).
Engine masih membaca file CSV di `DATA_DIR`. Bila backend ingin mengirim data langsung dari database, yang disesuaikan adalah class `Data` di `insight_engine.py`.
Jalankan `python -m pytest -q` untuk menguji engine, forecast, dan API.
