import csv
from collections import defaultdict
from datetime import date, timedelta


def kunci_kategori(nama):
    return " ".join(nama.casefold().replace("_", " ").replace("&", "dan").split())


def bandingkan_forecast(path, data_sampai, aktual, ambang):
    hari = {data_sampai + timedelta(days=i) for i in range(1, ambang["horizon_hari"] + 1)}
    proyeksi = defaultdict(dict)
    with path.open(encoding="utf-8-sig", newline="") as file:
        baris = csv.DictReader(file)
        if not {"Tanggal", "Kategori", "Prediksi_Jumlah_Item"}.issubset(baris.fieldnames or []):
            raise ValueError("kolom tanggal, kategori, atau prediksi item tidak ditemukan")
        for row in baris:
            try:
                tanggal = date.fromisoformat(row["Tanggal"])
                kategori = kunci_kategori(row["Kategori"])
                jumlah = int(row["Prediksi_Jumlah_Item"])
                if not kategori or jumlah < 0:
                    raise ValueError
            except (AttributeError, TypeError, ValueError) as exc:
                raise ValueError("tanggal, kategori, atau prediksi item tidak valid") from exc
            if tanggal in hari:
                if tanggal in proyeksi[kategori]:
                    raise ValueError("tanggal dan kategori muncul lebih dari sekali")
                proyeksi[kategori][tanggal] = jumlah

    if not proyeksi or any(set(prediksi) != hari for prediksi in proyeksi.values()):
        raise ValueError("tanggal forecast tidak mencakup periode setelah data transaksi")
    kategori_cocok = proyeksi.keys() & aktual.keys()
    if not kategori_cocok:
        raise ValueError("kategori forecast tidak cocok dengan data transaksi")

    kandidat = []
    for kategori in sorted(kategori_cocok):
        nama, jumlah = aktual[kategori]
        prediksi = sum(proyeksi[kategori].values())
        perubahan = 100 * (prediksi - jumlah) / jumlah
        if perubahan >= ambang["naik_pct"] or perubahan <= ambang["turun_pct"]:
            batas = ambang["naik_pct"] if perubahan > 0 else ambang["turun_pct"]
            kandidat.append((nama, jumlah, prediksi, perubahan, abs(perubahan / batas)))
    return max(kandidat, key=lambda item: item[4], default=None)
