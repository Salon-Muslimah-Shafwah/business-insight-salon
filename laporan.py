from html import escape


def render_laporan(hasil):
    daftar = []
    for insight in hasil["insight"]:
        angka = insight["angka"]
        rincian = ""
        if insight["id"] == "INS-08":
            rincian = f'<p class="rincian">{angka["aktual_item"]} item aktual · {angka["prediksi_item"]} item diprediksi</p>'
        if insight["tindakan"] not in insight["narasi"]:
            rincian += f'<p class="rincian">{escape(insight["tindakan"])}</p>'
        daftar.append(
            f'<li><span class="tingkat {escape(insight["tingkat"])}">{escape(insight["tingkat"])}</span>'
            f'<h2>{escape(insight["nama"])}</h2><p>{escape(insight["narasi"])}</p>{rincian}</li>'
        )
    catatan = hasil["peringatan_sistem"] + [
        f'{item["id"]} · {item["alasan"]}' for item in hasil["dilewati"]
    ]
    status = "".join(f'<p class="catatan">{escape(pesan)}</p>' for pesan in catatan)
    return f"""<!doctype html>
<html lang="id">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Insight Bisnis · Salon Muslimah Shafwah</title>
<style>
:root {{ color-scheme: light; font-family: system-ui, sans-serif; color: #231b22; background: #faf7f5; }}
body {{ margin: 0; }}
main {{ width: min(calc(100% - 2.5rem), 47rem); margin: 3rem auto; }}
header {{ border-bottom: 2px solid #481b38; padding-bottom: 1.15rem; }}
h1 {{ margin: .3rem 0; font: 700 clamp(2rem, 7vw, 3.7rem)/1.08 Georgia, serif; color: #481b38; }}
p {{ margin: .4rem 0; line-height: 1.55; }}
.meta, .rincian {{ color: #574954; }}
ol {{ padding-inline-start: 1.6rem; margin-block: 0; }}
li {{ padding: 1.2rem .25rem; border-bottom: 1px solid #d7cbd1; }}
li::marker {{ color: #481b38; font-weight: 700; }}
h2 {{ font-size: 1.17rem; margin: .25rem 0; }}
.tingkat {{ font-size: .875rem; font-weight: 700; text-transform: capitalize; color: #285547; }}
.peringatan {{ color: #8c321c; }}
.catatan {{ margin-top: 1rem; }}
</style>
<main>
<header>
<p>Salon Muslimah Shafwah</p>
<h1>Insight bisnis</h1>
<p class="meta">Data sampai {escape(hasil["data_sampai"])} · {escape(hasil["label"])}</p>
</header>
<ol>{"".join(daftar)}</ol>
{status}
</main>
</html>
"""
