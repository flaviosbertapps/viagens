"""Pagina avulsa comparando os hoteis num periodo especifico.

Uso: ESPECIAL=2027-01-18:4 python collector/especial.py  -> site/especial-2027-01-18-4n.html
A coleta do periodo e feita antes via ALVO (workflow coletar, input alvo)."""
import json, os
from datetime import date, timedelta
from html import escape
from urllib.parse import quote
from build_site import fonte_aceita
from common import CONFIG, ROOT, google_ts, ler_obs, ocupacao_de

MESES = "jan fev mar abr mai jun jul ago set out nov dez".split()
DIAS = "seg ter qua qui sex sáb dom".split()


def brl(v):
    return "R$ " + f"{int(v):,}".replace(",", ".")


def main(per=None):
    ci_s, n_s = (per or os.environ.get("ESPECIAL", "2027-01-18:4")).split(":")
    ci, n = date.fromisoformat(ci_s), int(n_s)
    co = ci + timedelta(days=n)
    obs = [o for o in ler_obs() if o["checkin"] == ci_s and int(o["noites"]) == n]
    linhas = []
    d = json.loads((ROOT / "site" / "data.json").read_text())
    medianas = {k.split("|")[0]: c["mediana"] for k, c in d["celulas"].items() if k.endswith("|2") and c.get("mediana")}
    for h in CONFIG["hoteis"]:
        reg = {"cfg": h}
        for oc in ("adultos", "familia"):
            os_ = sorted((o for o in obs if o["hotel"] == h["id"] and ocupacao_de(o) == oc), key=lambda o: o["coletado_em"])
            if not os_:
                continue
            u = os_[-1]
            ofs = [x for x in json.loads(u.get("ofertas") or "[]") if x.get("preco")]
            acc = sorted((x for x in ofs if fonte_aceita(h["id"], x.get("fonte"))), key=lambda x: x["preco"])
            reg[oc] = {"status": u["status"], "quando": u["coletado_em"][:16].replace("T", " "),
                       "melhor": acc[0] if acc else None, "aceitas": acc,
                       "outras": sorted((x for x in ofs if not fonte_aceita(h["id"], x.get("fonte"))), key=lambda x: x["preco"])[:3]}
        reg["link"] = (f"https://www.google.com/travel/search?q={quote(h['busca'])}&hl=pt-BR&gl=br&curr=BRL"
                       f"&ts={google_ts(ci, co, CONFIG['ocupacao']['adultos'], [])}")
        linhas.append(reg)
    chave = lambda r: (r.get("adultos") or {}).get("melhor", {}) and r["adultos"]["melhor"]["preco"] or 10**9
    linhas.sort(key=chave)
    titulo = f"{DIAS[ci.weekday()]} {ci.day} {MESES[ci.month-1]} → {DIAS[co.weekday()]} {co.day} {MESES[co.month-1]} {co.year}"
    cards = []
    for i, r in enumerate(linhas):
        a, f = r.get("adultos"), r.get("familia")
        m = a and a["melhor"]
        if m:
            preco = (f'<div class="p">{brl(m["preco"])}<small>/noite</small></div>'
                     f'<div class="s">total {brl(m["preco"] * n)} · {escape(m.get("fonte") or "")}'
                     f'{" · " + escape(m["regime"]) if m.get("regime") else ""}</div>')
        else:
            st = (a or {}).get("status", "não coletado")
            preco = f'<div class="p na">sem preço</div><div class="s">{escape(st)}</div>'
        extra = ""
        if f and f["melhor"]:
            extra += f'<div class="s">família (2+2, teto): {brl(f["melhor"]["preco"])}/noite · total {brl(f["melhor"]["preco"] * n)}</div>'
        vistos, outras = {(m or {}).get("fonte")}, []
        for x in (a or {}).get("aceitas", []):
            if x.get("fonte") not in vistos:
                vistos.add(x.get("fonte")); outras.append(x)
        if outras:
            extra += '<div class="s">outras aceitas: ' + ", ".join(
                f'{escape(x.get("fonte") or "?")} {brl(x["preco"])}' for x in outras[:3]) + "</div>"
        med = medianas.get(r["cfg"]["id"])
        if m and med and m["preco"] > 2.5 * med:
            extra += (f'<div class="s" style="color:#b54708">⚠ suspeito: {m["preco"] / med:.1f}× o típico de fim de semana '
                      f'({brl(med)}). Pode ser pacote ou total lido como diária — confira.</div>')
        if a and a["outras"]:
            extra += '<div class="s dim">fontes não aceitas: ' + ", ".join(
                f'{escape(x.get("fonte") or "?")} {brl(x["preco"])}' for x in a["outras"]) + "</div>"
        quando = f'<div class="s dim">coletado {a["quando"]} UTC</div>' if a else ""
        cards.append(f'<div class="c{" top" if i == 0 and m else ""}"><div class="h">{escape(r["cfg"]["nome"])}'
                     f'{" <span class=b>melhor</span>" if i == 0 and m else ""}</div>{preco}{extra}{quando}'
                     f'<a href="{r["link"]}">Ver no Google Hotels</a></div>')
    html = f"""<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{titulo}</title>
<style>body{{font-family:-apple-system,Segoe UI,Roboto,sans-serif;background:#f7f6f3;color:#1d1d1b;margin:0;padding:20px}}
main{{max-width:620px;margin:auto}}h1{{font-size:22px;margin:0}}.sub{{color:#6b6a66;font-size:13px;margin:4px 0 18px}}
.c{{background:#fff;border:1px solid #e3e1db;border-radius:12px;padding:14px 16px;margin-bottom:12px}}
.c.top{{border:2px solid #1f8a4c}}.h{{font-weight:700;font-size:17px}}.b{{background:#e3f4ea;color:#1f8a4c;font-size:11px;
border-radius:8px;padding:2px 7px;vertical-align:middle}}.p{{font-size:24px;font-weight:700;color:#1f8a4c;margin:6px 0 2px}}
.p.na{{color:#9a9893;font-size:18px}}.p small{{font-size:13px;color:#6b6a66;font-weight:400}}.s{{font-size:13px;color:#6b6a66;margin:2px 0}}
.dim{{color:#9a9893}}a{{display:inline-block;margin-top:8px;font-size:13px;color:#fff;background:#1d1d1b;border-radius:8px;
padding:6px 12px;text-decoration:none}}</style></head><body><main>
<h1>{titulo} · {n} noites</h1>
<div class="sub">Preço para {CONFIG["ocupacao"]["adultos"]} adultos, menor entre fontes aceitas (site oficial, Booking, Hoteis.com, Expedia).
Ordenado do mais barato. Confira no site antes de reservar. <a href="./" style="all:unset;text-decoration:underline;cursor:pointer">calendário</a></div>
{''.join(cards)}</main></body></html>"""
    out = ROOT / "site" / f"especial-{ci_s}-{n}n.html"
    out.write_text(html)
    print(out, len(linhas))


if __name__ == "__main__":
    main()
