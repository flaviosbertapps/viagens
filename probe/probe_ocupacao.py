"""Teste de ocupacao: mesma data, ocupacoes diferentes, menor preco por fonte.
Se 2+2 custar o mesmo que 4 adultos, a fonte cobra criancas como adultos."""
import json, sys, time
from datetime import date, datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "collector"))
import collect
from calibrar import min_por_fonte
from common import CONFIG
from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent / "results" / ("ocupacao-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"))
OUT.mkdir(parents=True, exist_ok=True)
collect.DEBUG = OUT
CASOS = [("mavsa", date(2027, 4, 23)), ("bourbon_atibaia", date(2027, 4, 23)),
         ("taua_atibaia", date(2027, 6, 18)), ("novotel_itu", date(2027, 6, 4))]  # novotel = controle
OCUP = {"2ad": (2, []), "2ad+5": (2, [5]), "2ad+2,5": (2, [2, 5]), "4ad": (4, []), "2ad+12,12": (2, [12, 12])}
H = {h["id"]: h for h in CONFIG["hoteis"]}
res = {}
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(user_agent=collect.UA, locale="pt-BR", timezone_id="America/Sao_Paulo", viewport={"width": 1366, "height": 900})
    page = ctx.new_page(); qs = {}
    for hid, ci in CASOS:
        res[hid] = {"checkin": str(ci)}
        for nome, (ad, idades) in OCUP.items():
            r = collect.coletar_um(page, H[hid], ci, 2, qs, adultos=ad, idades=idades)
            res[hid][nome] = {"status": r["status"], "hospedes_ok": r["hospedes_ok"], "por_fonte": min_por_fonte(r)}
            print(hid, nome, r["status"], res[hid][nome]["por_fonte"], flush=True)
            time.sleep(5)
    b.close()
(OUT / "resumo.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))
