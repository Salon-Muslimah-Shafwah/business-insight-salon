"""Prototype Engine Smart Business Insight Naratif (Salon Shafwah).

Alur: data (CSV) -> metrik -> evaluasi aturan (aturan_insight.json) -> pilih 3-5 -> narasi Indonesia.
Ambang, template, dan tindakan dibaca dari JSON; kode tidak berisi angka ambang.
"""
import json, sys, argparse
from pathlib import Path
import numpy as np
import pandas as pd
from forecast import bandingkan_forecast, kunci_kategori

# ---------- format angka gaya Indonesia ----------
def num(x, d=0):
    s = f"{x:,.{d}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")

def rp(x):
    x = float(x)
    if abs(x) >= 1e9: return f"Rp{num(x/1e9, 1)} miliar"
    if abs(x) >= 1e6: return f"Rp{num(x/1e6, 1)} juta"
    return f"Rp{num(x)}"

def pct(x, d=1): return num(x, d)

# ---------- muat data ----------
class Data:
    def __init__(self, folder, cfg):
        f = Path(folder)
        flt = cfg["pengaturan"]["filter_data"]
        # transaksi_bersih_v2 (ID member terbaru, SCRUM-18) + komisi final per item (SCRUM-19, kunci item_id)
        t = pd.read_csv(f / "transaksi_bersih_v2.csv", parse_dates=["tanggal"])
        k = pd.read_csv(f / "transaksi_dengan_komisi_pro_rata.csv", usecols=["item_id", "komisi_persen_final", "komisi_rp_final"])
        t = t.merge(k, on="item_id", how="left", validate="1:1")
        self.cust = pd.read_csv(f / "customer_bersih.csv", parse_dates=["birth_date"])
        self.t_all = t
        t = t[t.is_legacy_batch == flt["is_legacy_batch"]]
        t = t[t.treatment_tidak_dikenal == flt["treatment_tidak_dikenal"]]
        self.t = t[~t.stylist.str.contains("dummy", case=False, na=False)].copy()
        self.t_stylist = self.t  # dummy stylist keluar dari analisis kinerja (KI05-004)
        self.t_tx = t  # untuk metode bayar: dummy stylist tidak relevan
        a = pd.read_csv(f / "agregat_harian.csv", parse_dates=["tanggal"])
        self.cutoff = t_valid_start = t.tanggal.min()
        self.a = a[a.tanggal >= t_valid_start].copy()  # hanya hari non-legacy
        self.as_of = t.tanggal.max()
        self.forecast_path = f / "forecasting-7-hari.csv"
        self.n_hari_valid = t.tanggal.nunique()
        r = pd.read_csv(f / "segmentasi_rfm.csv")
        self.rfm = r[~r.customer_id.isin(flt["kecualikan_customer_id"])].copy()

def win(df, as_of, hari, geser=0):
    end = as_of - pd.Timedelta(days=geser)
    start = end - pd.Timedelta(days=hari - 1)
    return df[(df.tanggal >= start) & (df.tanggal <= end)]

# ---------- evaluator aturan: tiap fungsi mengembalikan dict atau None ----------
def ins01(d, r):
    p = r["ambang"]; x = win(d.t[d.t.treatment_type == "SINGLE"], d.as_of, p["periode_hari"])
    top = x.treatment_title.value_counts().head(p["top_n"])
    if len(top) < p["top_n"]: return None
    v = dict(periode_hari=p["periode_hari"])
    for i, (k, n) in enumerate(top.items(), 1): v[f"l{i}"], v[f"n{i}"] = k, int(n)
    return dict(v=v, skor=1.0)

def ins02(d, r):
    p = r["ambang"]; h = p["periode_hari"]
    cur = win(d.a, d.as_of, h).omzet.sum(); prev = win(d.a, d.as_of, h, h).omzet.sum()
    if prev <= 0: return None
    ch = (cur - prev) / prev * 100
    if ch >= p["naik_pct"]:
        tingkat, arah = "info", "naik"
    elif ch <= p["turun_pct"]:
        tingkat, arah = "peringatan", "turun"
    else: return None
    saran = ("Cari penyebab kenaikan dan pertahankan." if arah == "naik"
             else "Cek kategori mana yang turun dan jadwal stylist.")
    return dict(tingkat=tingkat, skor=abs(ch) / abs(p["naik_pct"]),
                v=dict(periode_hari=h, omzet=rp(cur), perubahan=f"{arah} {pct(abs(ch))}", saran=saran),
                angka=dict(omzet=float(cur), omzet_sebelumnya=float(prev), perubahan_pct=round(ch, 2)))

def ins03(d, r):
    a = d.a; we = a[a.is_weekend].omzet.mean(); wd = a[~a.is_weekend].omzet.mean()
    ratio = we / wd
    if ratio < r["ambang"]["rasio_min"]: return None
    return dict(skor=ratio / r["ambang"]["rasio_min"], v=dict(selisih=pct((ratio - 1) * 100, 0)),
                angka=dict(rasio=round(ratio, 2)))

def ins04(d, r):
    p = r["ambang"]; best = None
    for kat, g in d.t[d.t.treatment_type == "SINGLE"].groupby("kategori_layanan"):
        c, pv = win(g, d.as_of, 30), win(g, d.as_of, 30, 30)
        if min(len(c), len(pv)) < p["min_item_pembanding"] or pv.price.sum() <= 0: continue
        ch = (c.price.sum() - pv.price.sum()) / pv.price.sum() * 100
        if ch >= p["naik_pct"] or ch <= p["turun_pct"]:
            if best is None or abs(ch) > abs(best[1]): best = (kat, ch)
    if not best: return None
    kat, ch = best; naik = ch > 0
    saran = ("Siapkan stok dan stylist." if naik else "Pertimbangkan promo atau cek harga dan kualitas layanan.")
    return dict(tingkat="peluang" if naik else "peringatan", skor=abs(ch) / p["naik_pct"],
                v=dict(kategori=kat, arah="naik" if naik else "turun", persen=pct(abs(ch)), saran=saran),
                angka=dict(kategori=kat, perubahan_pct=round(ch, 2)))

def ins05(d, r):
    p = r["ambang"]; x = win(d.t_stylist, d.as_of, 30)
    x = x[~x.stylist.isin(p.get("kecualikan_stylist", []))]  # mis. pemilik salon
    om = x.groupby("stylist").price.sum()
    if len(om) < p["min_stylist_aktif"]: return None
    dev = (om - om.mean()) / om.mean() * 100
    s = dev.abs().idxmax()
    if abs(dev[s]) < p["deviasi_pct"]: return None
    return dict(skor=abs(dev[s]) / p["deviasi_pct"],
                v=dict(stylist=s, persen=pct(abs(dev[s]), 0), di_bawah_atas="di bawah" if dev[s] < 0 else "di atas"),
                angka={k: float(v) for k, v in om.items()}, perlu_konfirmasi=p.get("butuh_konfirmasi"))

def ins06(d, r):
    it = d.t; share = (it.treatment_type == "PACKAGE").mean() * 100
    if share >= r["ambang"]["porsi_item_max_pct"]: return None
    top = it[it.treatment_type == "PACKAGE"].paket_title.value_counts()
    return dict(skor=r["ambang"]["porsi_item_max_pct"] / max(share, .1),
                v=dict(persen=pct(share), paket_terlaris=top.index[0] if len(top) else "paket"),
                angka=dict(porsi_paket_pct=round(share, 2)))

def ins07(d, r):
    tx = d.t_tx.drop_duplicates("transaction_id"); share = (tx.payment_method == "CASH").mean() * 100
    if share < r["ambang"]["porsi_cash_min_pct"]: return None
    return dict(skor=share / r["ambang"]["porsi_cash_min_pct"], v=dict(persen=pct(share, 0)),
                angka=dict(porsi_cash_pct=round(share, 2)))

def ins08(d, r):
    ambang = r["ambang"]
    aktual = win(d.t, d.as_of, ambang["horizon_hari"]).kategori_layanan.value_counts()
    kategori = {kunci_kategori(nama): (nama, int(jumlah)) for nama, jumlah in aktual.items()}
    try:
        hasil = bandingkan_forecast(d.forecast_path, d.as_of.date(), kategori, ambang)
    except FileNotFoundError:
        return "file forecasting-7-hari.csv belum tersedia"
    except ValueError as exc:
        return f"forecast tidak dapat dipakai: {exc}"
    if hasil is None:
        return None
    nama, jumlah, prediksi, perubahan, skor = hasil
    naik = perubahan > 0
    return dict(
        tingkat="peluang" if naik else "peringatan", skor=skor,
        v=dict(kategori=nama, arah="naik" if naik else "turun", persen=pct(abs(perubahan)), saran=r["tindakan"]),
        angka=dict(kategori=nama, aktual_item=jumlah, prediksi_item=prediksi,
                   perubahan_pct=round(perubahan, 2), horizon_hari=ambang["horizon_hari"]),
    )


def ins11(d, r):
    p = r["ambang"]; c = d.cust[(d.cust.customer_id > 1) & d.cust.birth_date.notna()]
    asof = d.as_of.normalize(); n = 0
    for b in c.birth_date:
        try: x = pd.Timestamp(year=asof.year, month=b.month, day=b.day)
        except ValueError: x = pd.Timestamp(year=asof.year, month=3, day=1)  # 29 Feb di tahun non-kabisat
        if x < asof: x = x.replace(year=asof.year + 1)
        n += 0 <= (x - asof).days <= p["hari_ke_depan"]
    if n == 0: return None
    return dict(skor=1.0 + n / 10, v=dict(jumlah=n, hari=p["hari_ke_depan"]), angka=dict(jumlah=n))

def ins09(d, r):
    p = r["ambang"]; lookback = p.get("lookback_hari", 7); worst = None
    for day in d.a.tanggal[d.a.tanggal > d.as_of - pd.Timedelta(days=lookback)]:
        row = d.a[d.a.tanggal == day].iloc[0]
        base = d.a[(d.a.tanggal < day) & (d.a.tanggal >= day - pd.Timedelta(days=p["jendela_hari"]))]
        base = base[base.is_weekend == row.is_weekend]  # bandingkan sesama akhir pekan / hari kerja
        if len(base) < 8 or base.omzet.std() == 0: continue
        z = (row.omzet - base.omzet.mean()) / base.omzet.std()
        if z <= p["z_max"] and (worst is None or z < worst[1]): worst = (row, z)
    if not worst: return None
    row, z = worst
    return dict(skor=abs(z) / abs(p["z_max"]),
                v=dict(tanggal=f"{row.tanggal.day} {BULAN[row.tanggal.month]} {row.tanggal.year}", omzet=rp(row.omzet)),
                angka=dict(z=round(z, 2)))

def ins12(d, r):
    p = r["ambang"]; it = d.t.assign(m=d.t.tanggal.dt.to_period("M"))
    g = it.groupby("m").agg(k=("komisi_rp_final", "sum"), o=("price", "sum")); g["r"] = g.k / g.o * 100
    cur = d.as_of.to_period("M"); prev = g[g.index < cur].tail(p["rata_rata_bulan"])
    if cur not in g.index or len(prev) < p["rata_rata_bulan"]: return None
    c, b = g.loc[cur, "r"], prev.r.mean()
    if c <= b + p["selisih_poin_maks"]: return None
    return dict(skor=(c - b) / p["selisih_poin_maks"], v=dict(persen=pct(c), sebelumnya=pct(b)),
                angka=dict(rasio_pct=round(c, 2), rata_3_bulan_pct=round(b, 2)))

def _seg(d, nama):
    s = d.rfm[d.rfm.segmen == nama]; return s, len(d.rfm)

def ins10(d, r):
    s, _ = _seg(d, r["ambang"]["segmen"])
    if len(s) < r["ambang"]["min_member"]: return None
    return dict(skor=len(s) / r["ambang"]["min_member"], v=dict(jumlah=len(s)), angka=dict(jumlah=len(s)))

def ins13(d, r):
    s, _ = _seg(d, r["ambang"]["segmen"])
    if len(s) < r["ambang"]["min_member"]: return None
    return dict(skor=len(s) / r["ambang"]["min_member"], v=dict(jumlah=len(s)), angka=dict(jumlah=len(s)))

def ins14(d, r):
    s, n = _seg(d, r["ambang"]["segmen"]); sp = s.monetary.sum() / d.rfm.monetary.sum() * 100
    if sp < r["ambang"]["porsi_spend_min_pct"]: return None
    return dict(skor=sp / r["ambang"]["porsi_spend_min_pct"],
                v=dict(jumlah=len(s), persen_member=pct(len(s) / n * 100), persen_spend=pct(sp)),
                angka=dict(porsi_spend_pct=round(sp, 2)))

BULAN = ["", "Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus",
         "September", "Oktober", "November", "Desember"]
EVAL = {"INS-01": ins01, "INS-02": ins02, "INS-03": ins03, "INS-04": ins04, "INS-05": ins05, "INS-06": ins06,
        "INS-07": ins07, "INS-08": ins08, "INS-09": ins09, "INS-10": ins10, "INS-11": ins11, "INS-12": ins12,
        "INS-13": ins13, "INS-14": ins14}

# ---------- seleksi & narasi ----------
SKOR_MAKS = 2.0

def pilih(hasil, st):
    urut = {k: i for i, k in enumerate(st["urutan_tingkat"])}
    for h in hasil: h["skor"] = min(h["skor"], SKOR_MAKS)  # skor = angka/ambang; dibatasi agar skala antar aturan tidak timpang
    hasil = sorted(hasil, key=lambda h: (urut[h["tingkat"]], -h["skor"]))
    dipilih, per_topik, tolak = [], {}, []
    for h in hasil:
        if len(dipilih) >= st["maks_insight"]: tolak.append((h["id"], "melebihi batas maksimum", h["skor"])); continue
        if per_topik.get(h["topik"], 0) >= st["maks_per_topik"]: tolak.append((h["id"], "melebihi batas per topik", h["skor"])); continue
        dipilih.append(h); per_topik[h["topik"]] = per_topik.get(h["topik"], 0) + 1
    return dipilih, tolak

def jalankan(data_dir, aturan_path):
    cfg = json.load(open(aturan_path, encoding="utf-8")); st = cfg["pengaturan"]
    d = Data(data_dir, cfg)
    out = dict(versi_aturan=cfg["versi"], data_sampai=str(d.as_of.date()), label=st["label_sintetis"],
               insight=[], dilewati=[], tidak_terpilih=[], peringatan_sistem=[])
    if d.n_hari_valid < st["min_hari_data_valid"]:
        out["peringatan_sistem"].append(f"Data valid hanya {d.n_hari_valid} hari (minimum {st['min_hari_data_valid']}); insight tidak ditampilkan.")
        return out
    hasil = []
    for r in cfg["aturan"]:
        if not r.get("aktif", True): out["dilewati"].append(dict(id=r["id"], alasan="aturan dimatikan")); continue
        res = EVAL[r["id"]](d, r)
        if isinstance(res, str): out["dilewati"].append(dict(id=r["id"], alasan=res)); continue
        if res is None: continue
        tingkat = res.get("tingkat") or r["tingkat"]
        if "/" in tingkat: tingkat = tingkat.split("/")[0]
        kalimat = r["template"].format(**res["v"])
        hasil.append(dict(id=r["id"], nama=r["nama"], tingkat=tingkat, topik=r["topik"], skor=res["skor"],
                          narasi=kalimat, tindakan=r["tindakan"], angka=res.get("angka", {}),
                          **({"perlu_konfirmasi": res["perlu_konfirmasi"]} if res.get("perlu_konfirmasi") else {})))
    dipilih, tolak = pilih(hasil, st)
    out["insight"] = [{k: (round(float(v), 2) if k == "skor" else v) for k, v in h.items()} for h in dipilih]
    out["tidak_terpilih"] = [dict(id=i, alasan=a, skor=round(float(sk), 2)) for i, a, sk in tolak]
    if len(dipilih) < st["min_insight"]:
        out["peringatan_sistem"].append(f"Hanya {len(dipilih)} insight memenuhi ambang (minimum {st['min_insight']}).")
    return out

def tampilkan(out):
    ikon = {"peringatan": "[PERINGATAN]", "peluang": "[PELUANG]", "info": "[INFO]"}
    L = [f"Insight Bisnis (data sampai {out['data_sampai']})", f"* {out['label']}", ""]
    for i, h in enumerate(out["insight"], 1):
        L.append(f"{i}. {ikon[h['tingkat']]} {h['narasi']}")
        sisa = [k for k in h["tindakan"].split(". ") if k.rstrip(".") not in h["narasi"]]
        if sisa and not h["tindakan"].startswith("Jika naik"): L.append("   Saran: " + ". ".join(sisa).rstrip(".") + ".")
        if "perlu_konfirmasi" in h: L.append(f"   (Perlu konfirmasi: {h['perlu_konfirmasi']})")
    L += [""] + out["peringatan_sistem"]
    return "\n".join(L)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data"); ap.add_argument("--aturan", default="aturan_insight.json")
    ap.add_argument("--json", help="simpan hasil JSON ke path ini")
    ap.add_argument("--html", help="simpan laporan HTML ke path ini")
    a = ap.parse_args(); out = jalankan(a.data, a.aturan)
    if a.json: Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    if a.html:
        from laporan import render_laporan
        Path(a.html).write_text(render_laporan(out), encoding="utf-8")
    print(tampilkan(out))
