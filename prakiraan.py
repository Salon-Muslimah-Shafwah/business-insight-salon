"""Prakiraan permintaan layanan 7 hari per kategori.

Melanjutkan notebook tim (forecasting-shafwah): Random Forest dengan fitur lag, rata-rata bergerak, hari,
dan kategori. Bedanya, model dilatih ulang dari data transaksi terbaru di setiap permintaan, jadi tidak ada
file model yang harus disimpan atau dimuat. Hasilnya dipakai hanya bila di backtest lebih akurat daripada
pembanding sederhana (rata-rata hari yang sama empat minggu terakhir).

Fitur omzet dan bulan di notebook tidak dipakai: omzet hari depan belum diketahui saat meramal berantai,
dan data kurang dari setahun belum bisa mengajarkan pola bulan.
"""
from datetime import date, timedelta

import numpy as np
from sklearn.ensemble import RandomForestRegressor

HORIZON = 7
MINIMAL_HARI = 56
LAG_TERJAUH = 14
MINGGU_PEMBANDING = 4
MAKS_HARI = 800
SEED = 42


def _fitur(y: np.ndarray, hari: int, awal: date) -> np.ndarray:
    """Fitur satu hari untuk semua kategori; hanya membaca baris sebelum `hari`."""
    n_kategori = y.shape[1]
    dow = (awal + timedelta(days=hari)).weekday()
    return np.column_stack([
        y[hari - 1], y[hari - 7], y[hari - 7:hari].mean(axis=0), y[hari - 14:hari].mean(axis=0),
        np.full(n_kategori, dow), np.full(n_kategori, dow >= 5), np.eye(n_kategori),
    ])


def _random_forest(y: np.ndarray, awal: date) -> np.ndarray:
    hari_latih = range(LAG_TERJAUH, len(y))
    x = np.vstack([_fitur(y, h, awal) for h in hari_latih])
    model = RandomForestRegressor(n_estimators=200, min_samples_leaf=2, random_state=SEED, n_jobs=2)
    model.fit(x, np.concatenate([y[h] for h in hari_latih]))
    lengkap = y
    for _ in range(HORIZON):  # prediksi kemarin menjadi lag untuk hari berikutnya
        besok = model.predict(_fitur(lengkap, len(lengkap), awal))
        lengkap = np.vstack([lengkap, np.clip(besok, 0, None)])
    return lengkap[len(y):]


def _rata_hari_sama(y: np.ndarray, _awal: date) -> np.ndarray:
    return np.vstack([
        np.mean([y[len(y) + i - 7 * m] for m in range(1, MINGGU_PEMBANDING + 1)], axis=0)
        for i in range(HORIZON)
    ])


MODEL = {"random_forest": _random_forest, "rata_hari_sama": _rata_hari_sama}


def prakirakan(baris: list[dict], sampai: date) -> dict:
    """`baris`: tanggal, kategori, jumlah. Hari tanpa baris dihitung nol sampai `sampai`."""
    baris = [b for b in baris if b["tanggal"] <= sampai]
    awal = min((b["tanggal"] for b in baris), default=sampai)
    n_hari = (sampai - awal).days + 1 if baris else 0
    if n_hari < MINIMAL_HARI:
        return {"cukup": False, "hari_data": n_hari, "minimal_hari": MINIMAL_HARI}

    kategori = sorted({b["kategori"] for b in baris})
    y = np.zeros((n_hari, len(kategori)))
    for b in baris:
        y[(b["tanggal"] - awal).days, kategori.index(b["kategori"])] += b["jumlah"]

    # Backtest: tiap blok tujuh hari diprediksi hanya dari data sebelum blok itu.
    n_blok = 4 if n_hari >= MINIMAL_HARI + 28 else 2
    selisih = {}
    for nama, prediksi in MODEL.items():
        blok = []
        for b in range(n_blok, 0, -1):
            batas = n_hari - HORIZON * b
            blok.append(y[batas:batas + HORIZON] - prediksi(y[:batas], awal))
        selisih[nama] = np.vstack(blok)
    mae = {nama: float(np.abs(s).mean()) for nama, s in selisih.items()}
    terpilih = min(mae, key=mae.get)

    hasil = MODEL[terpilih](y, awal)
    galat = selisih[terpilih]
    galat_total = galat.sum(axis=1)
    total_bawah, total_atas = np.quantile(galat_total, [0.1, 0.9])
    # Per kategori yang ditampilkan jumlah seminggu, jadi rentangnya dari selisih terbesar per minggu uji.
    galat_minggu = galat.reshape(n_blok, HORIZON, -1).sum(axis=1)

    def rentang(nilai, low, high):
        # Rentang selalu memuat prediksinya sendiri, walau galat backtest condong ke satu arah.
        return {"prediksi": round(float(nilai), 1),
                "bawah": round(max(0.0, float(nilai + min(low, 0))), 1),
                "atas": round(float(nilai + max(high, 0)), 1)}

    return {
        "cukup": True,
        "hari_data": n_hari,
        "minimal_hari": MINIMAL_HARI,
        "data_sampai": sampai,
        "model": terpilih,
        "mae": {nama: round(nilai, 2) for nama, nilai in mae.items()},
        "harian": [
            {"tanggal": sampai + timedelta(days=i + 1),
             **rentang(hasil[i].sum(), total_bawah, total_atas)}
            for i in range(HORIZON)
        ],
        "kategori": [
            {"kategori": nama,
             "minggu_lalu": int(y[-HORIZON:, k].sum()),
             **rentang(hasil[:, k].sum(), galat_minggu[:, k].min(), galat_minggu[:, k].max())}
            for k, nama in enumerate(kategori)
        ],
    }
