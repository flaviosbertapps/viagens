"""Sondagem: Accor (ALL.com) responde busca de tarifas a partir do GitHub Actions?
Pega o link 'Site oficial' do painel do Google e tenta abrir a busca com datas."""
import json, re, sys
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import quote
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "collector"))
from common import google_ts
from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent / "results" / ("accor-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"))
OUT.mkdir(parents=True, exist_ok=True)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
CI, CO = date(2027, 2, 26), date(2027, 2, 28)
HOTEIS = {"novotel_itu": ("Novotel Itu Golf & Resort", "Novotel Itu"), "jequitimar": ("Jequitimar Guarujá", "Jequitimar")}
res = {}
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(user_agent=UA, locale="pt-BR", timezone_id="America/Sao_Paulo", viewport={"width": 1366, "height": 900})
    page = ctx.new_page()
    for hid, (busca, match) in HOTEIS.items():
        r = res[hid] = {}
        try:
            page.goto(f"https://www.google.com/travel/search?q={quote(busca)}&hl=pt-BR&gl=br&curr=BRL&ts={google_ts(CI, CO, 2, [2, 5])}",
                      wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(4000)
            if "Voltar para a lista" not in page.inner_text("body"):
                page.locator(f"a:has-text(\"{match}\")").first.click(timeout=6000); page.wait_for_timeout(4000)
            page.locator("[role='tab']:has-text('Preços')").first.click(timeout=4000); page.wait_for_timeout(5000)
            links = page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
            acc = [l for l in links if re.search(r"accor|all\.com|googleadservices|/aclk", l, re.I)]
            r["links_google"] = acc[:10]
            m = None
            for l in links:
                m = re.search(r"all\.accor\.com[^\"']*?/hotel/([A-Z0-9]{4})", l) or re.search(r"hotel(?:Code|code|_code)=([A-Z0-9]{4})", l)
                if m: break
            code = m.group(1) if m else None
            r["codigo"] = code
            if code:
                url = (f"https://all.accor.com/ssr/app/accor/rates/{code}/index.pt-br.shtml?dateIn={CI}&nights=2"
                       f"&compositions=2,2,5&stayplus=false&snu=false&currency=BRL")
                r["url_accor"] = url
                pg = ctx.new_page(); jsons = []
                pg.on("response", lambda resp: jsons.append(resp.url) if "json" in (resp.headers.get("content-type") or "") else None)
                resp = pg.goto(url, wait_until="domcontentloaded", timeout=60000); pg.wait_for_timeout(12000)
                t = pg.inner_text("body")
                r["status"] = resp.status if resp else None
                r["precos"] = re.findall(r"R\$\s?[\d\.,]+|BRL\s?[\d\.,]+", t)[:15]
                r["bloqueio"] = bool(re.search(r"access denied|captcha|verify you are human|unusual|Pardon Our Interruption", t, re.I))
                r["json"] = jsons[:15]
                (OUT / f"{hid}.txt").write_text(t); pg.screenshot(path=str(OUT / f"{hid}.png"), full_page=True); pg.close()
        except Exception as e:
            r["erro"] = str(e)[:300]
    b.close()
(OUT / "resumo.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))
print(json.dumps(res, ensure_ascii=False, indent=2))
