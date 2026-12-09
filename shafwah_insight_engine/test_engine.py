"""Uji: angka engine dicocokkan dengan hitungan independen (pandas langsung dari CSV)."""
import json, pandas as pd
from insight_engine import jalankan, pilih, num, rp

out = jalankan("data", "aturan_insight.json")
H = {h["id"]: h for h in out["insight"]}
t = pd.read_csv("data/transaksi_bersih_v2.csv", parse_dates=["tanggal"])
v = t[(~t.is_legacy_batch) & (~t.treatment_tidak_dikenal)]
vs = v[~v.stylist.str.contains("dummy")]
end = v.tanggal.max()

def test_jumlah_dan_urutan():
    assert 3 <= len(out["insight"]) <= 5
    urut = {"peringatan": 0, "peluang": 1, "info": 2}
    t_ = [urut[h["tingkat"]] for h in out["insight"]]
    assert t_ == sorted(t_)
    from collections import Counter
    assert max(Counter(h["topik"] for h in out["insight"]).values()) <= 2

def test_label_sintetis():
    assert out["label"] == "Berdasarkan data contoh (sintetis)"

def test_data_legacy_tidak_dipakai():
    assert out["data_sampai"] == "2026-10-31" and v.tanggal.min() == pd.Timestamp("2026-06-16")

def test_ins06_porsi_paket():
    assert round((vs.treatment_type == "PACKAGE").mean() * 100, 2) == H["INS-06"]["angka"]["porsi_paket_pct"]

def test_ins05_pemilik_dikeluarkan():
    x = vs[(vs.tanggal > end - pd.Timedelta(days=30)) & (vs.stylist != "Prapti")].groupby("stylist").price.sum()
    assert len(x) == 4
    ada = abs((x - x.mean()) / x.mean() * 100).max() >= 25
    semua = {h["id"] for h in out["insight"]} | {h["id"] for h in out["tidak_terpilih"]}
    assert ("INS-05" in semua) == ada
    assert all("Prapti" not in h["narasi"] for h in out["insight"] if h["id"] == "INS-05")

def test_ins04_kategori():
    k = "Perawatan Facial Acne"; g = v[(v.kategori_layanan == k) & (v.treatment_type == "SINGLE")]
    c = g[g.tanggal > end - pd.Timedelta(days=30)].price.sum()
    p = g[(g.tanggal <= end - pd.Timedelta(days=30)) & (g.tanggal > end - pd.Timedelta(days=60))].price.sum()
    assert round((c - p) / p * 100, 2) == H["INS-04"]["angka"]["perubahan_pct"]

def test_ins10_13_dari_rfm():
    r = pd.read_csv("data/segmentasi_rfm.csv")
    assert H["INS-10"]["angka"]["jumlah"] == (r.segmen == "At Risk").sum() == 40
    assert H["INS-13"]["angka"]["jumlah"] == (r.segmen == "Potensial").sum() == 31

def test_seleksi_batas_topik():
    dummy = [dict(id=f"X{i}", tingkat="peluang", topik="a", skor=3 - i) for i in range(4)]
    dipilih, tolak = pilih(dummy, {"urutan_tingkat": ["peringatan", "peluang", "info"], "maks_insight": 5, "maks_per_topik": 2})
    assert len(dipilih) == 2 and len(tolak) == 2

def test_data_kurang_dari_14_hari(tmp_path):
    import shutil; shutil.copytree("data", tmp_path / "d")
    d = pd.read_csv(tmp_path / "d/transaksi_bersih_v2.csv", parse_dates=["tanggal"])
    ok = d[(d.is_legacy_batch) | (d.tanggal < "2026-06-29")]
    ok.to_csv(tmp_path / "d/transaksi_bersih_v2.csv", index=False)
    o = jalankan(str(tmp_path / "d"), "aturan_insight.json")
    assert o["insight"] == [] and o["peringatan_sistem"]

def test_ins10_13_cocok_dengan_transaksi_v2():
    r = pd.read_csv("data/segmentasi_rfm.csv"); m = t[(~t.is_legacy_batch) & (t.customer_id > 1)].groupby("customer_id").price.sum()  # RFM memakai semua item non-legacy
    j = r.set_index("customer_id").monetary.to_frame().join(m.rename("v2"), how="inner")
    assert len(j) == len(r) == 250 and (j.monetary == j.v2).all()

def test_ins11_ulang_tahun():
    c = pd.read_csv("data/customer_bersih.csv", parse_dates=["birth_date"])
    hari = [(pd.Timestamp(2026, b.month, b.day) - end).days for b in c.birth_date.dropna()]
    n = sum(0 <= h <= 7 for h in hari)
    ids = {h["id"] for h in out["insight"]} | {h["id"] for h in out["tidak_terpilih"]}
    assert n == 1 and "INS-11" in ids

def test_format_indonesia():
    assert num(1234567.891, 1) == "1.234.567,9" and rp(35126000) == "Rp35,1 juta"


def test_ins08_memakai_forecast():
    from pathlib import Path
    from datetime import date
    from forecast import bandingkan_forecast, kunci_kategori
    import pytest

    file = Path("data/forecasting-7-hari.csv")
    assert H["INS-08"]["angka"] == {
        "kategori": "PAKET",
        "aktual_item": 9,
        "prediksi_item": 7,
        "perubahan_pct": -22.22,
        "horizon_hari": 7,
    }
    ambang = {"horizon_hari": 7, "naik_pct": 10, "turun_pct": -10}
    with pytest.raises(ValueError, match="tanggal forecast"):
        bandingkan_forecast(file, date(2026, 11, 1), {kunci_kategori("PAKET"): ("PAKET", 9)}, ambang)
