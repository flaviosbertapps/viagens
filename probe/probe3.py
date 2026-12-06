"""Sondagem 3: ocupacao no Google Hotels, por-noite vs total, Omnibees com criancas."""
import base64, json, re, time
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import quote
from playwright.sync_api import sync_playwright
from probe2 import ts, UA

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results" / ("v3-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"))
OUT.mkdir(parents=True, exist_ok=True)
CI, CO = date(2027, 3, 12), date(2027, 3, 14)


def dump_controls(page, tag):
    ctl = page.eval_on_selector_all("button, [role=button], [role=spinbutton], select, input",
        "els => els.map(e => ({t: e.tagName, aria: e.getAttribute('aria-label'), txt: (e.innerText||'').trim().slice(0,40), jsname: e.getAttribute('jsname')})).filter(x => x.aria || x.txt)")
    (OUT / f"{tag}_controls.json").write_text(json.dumps(ctl, ensure_ascii=False, indent=1))
    return ctl


def google_guests(ctx):
    """Abre o Tauá, tenta mudar ocupacao pela UI e registra o ts resultante."""
    r = {}
    page = ctx.new_page()
    url = f"https://www.google.com/travel/search?q={quote('Tauá Resort Atibaia')}&hl=pt-BR&gl=br&curr=BRL&ts={ts(CI, CO)}"
    page.goto(url, wait_until="domcontentloaded", timeout=45000); page.wait_for_timeout(5000)
    try:
        page.locator("a:has-text('Tauá')").first.click(timeout=5000); page.wait_for_timeout(5000)
    except Exception as e: r["click_card"] = str(e)[:100]
    r["url_antes"] = page.url
    ctl = dump_controls(page, "g_before")
    cand = [c for c in ctl if c["aria"] and re.search(r"óspede|viajante|adulto|pessoa", c["aria"], re.I)]
    r["candidatos"] = cand[:10]
    tried = []
    for c in cand[:4]:
        try:
            page.locator(f"[aria-label=\"{c['aria']}\"]").first.click(timeout=3000); page.wait_for_timeout(1500)
            tried.append(c["aria"]); break
        except Exception as e: tried.append("ERR " + str(e)[:60])
    r["tentou"] = tried
    page.screenshot(path=str(OUT / "g_dialog.png"))
    ctl2 = dump_controls(page, "g_dialog")
    r["controles_dialogo"] = [c for c in ctl2 if c["aria"] and re.search(r"criança|adulto|idade|concluí", c["aria"] or "", re.I)][:20]
    # tenta adicionar 2 criancas
    for _ in range(2):
        try:
            page.locator("[aria-label*='Adicionar criança'], [aria-label*='crianças'][aria-label*='dicionar']").first.click(timeout=3000)
            page.wait_for_timeout(800)
        except Exception as e: r.setdefault("add_child_err", str(e)[:100])
    sel = page.locator("select"); r["n_select"] = sel.count()
    for i, age in enumerate(["2", "5"]):
        try:
            sel.nth(i).select_option(value=age) if sel.count() > i else None
        except Exception:
            try: sel.nth(i).select_option(label=re.compile(rf"^{age}\b"))
            except Exception as e: r.setdefault("age_err", []).append(str(e)[:80])
    page.screenshot(path=str(OUT / "g_dialog_filled.png"))
    for lbl in ["Concluído", "Concluir", "OK", "Aplicar"]:
        try: page.locator(f"button:has-text('{lbl}')").first.click(timeout=2000); break
        except Exception: pass
    page.wait_for_timeout(5000)
    r["url_depois"] = page.url
    m = re.search(r"[?&]ts=([^&]+)", page.url)
    if m: r["ts_hex"] = base64.urlsafe_b64decode(m.group(1) + "==").hex(" ")
    try:
        page.locator("[role='tab']:has-text('Preços')").first.click(timeout=4000); page.wait_for_timeout(4000)
    except Exception: pass
    page.screenshot(path=str(OUT / "g_after.png"), full_page=True)
    t = page.inner_text("body"); (OUT / "g_after.txt").write_text(t)
    r["por_noite_ou_total"] = re.findall(r"[^\n]{0,40}(?:por noite|total|estadia)[^\n]{0,40}", t, re.I)[:10]
    r["precos"] = re.findall(r"R\$\s?[\d\.]+", t)[:15]
    page.close()
    return r


def omnibees(ctx, hid, q):
    rows = []
    page = ctx.new_page(); jsons = []
    def on_resp(resp):
        try:
            if "json" in (resp.headers.get("content-type") or ""):
                jsons.append({"url": resp.url, "body": resp.text()[:4000]})
        except Exception: pass
    page.on("response", on_resp)
    for ch, ag in [(0, ""), (2, "2;5")]:
        tag = f"ob_{hid}_ch{ch}"
        url = (f"https://book.omnibees.com/hotelresults?q={q}&lang=pt-BR&version=4&CheckIn={CI:%d%m%Y}"
               f"&CheckOut={CO:%d%m%Y}&NRooms=1&ad=2&ch={ch}&ag={ag}&currencyId=16")
        r = {"hotel": hid, "ch": ch, "url": url}
        jsons.clear()
        try:
            resp = page.goto(url, wait_until="domcontentloaded", timeout=60000); page.wait_for_timeout(12000)
            r["status"] = resp.status if resp else None; r["url_final"] = page.url
            page.screenshot(path=str(OUT / f"{tag}.png"), full_page=True)
            t = page.inner_text("body"); (OUT / f"{tag}.txt").write_text(t)
            r["precos"] = re.findall(r"R\$\s?[\d\.,]+", t)[:20]
            r["regimes"] = sorted({m.lower() for m in re.findall(r"pens[ãa]o completa|meia[- ]pens[ãa]o|all[- ]inclusive|caf[ée] da manh[ãa]", t, re.I)})
            r["bloqueio"] = bool(re.search(r"captcha|access denied|verify you are human", t, re.I))
            (OUT / f"{tag}_json.json").write_text(json.dumps(jsons, ensure_ascii=False, indent=1))
            r["json_urls"] = [j["url"] for j in jsons][:15]
        except Exception as e:
            r["erro"] = str(e)[:300]
        rows.append(r); time.sleep(3)
    page.close()
    return rows


def jequitimar(ctx):
    page = ctx.new_page(); r = {}
    for q in ["Sofitel Guarujá Jequitimar", "Jequitimar Guarujá"]:
        url = f"https://www.google.com/travel/search?q={quote(q)}&hl=pt-BR&gl=br&curr=BRL&ts={ts(CI, CO)}"
        page.goto(url, wait_until="domcontentloaded", timeout=45000); page.wait_for_timeout(7000)
        t = page.inner_text("body"); tag = "g_jeq_" + q.split()[0]
        (OUT / f"{tag}.txt").write_text(t); page.screenshot(path=str(OUT / f"{tag}.png"), full_page=True)
        r[q] = {"url": page.url, "len": len(t), "precos": re.findall(r"R\$\s?[\d\.]+", t)[:10],
                "trecho": re.findall(r"[^\n]*(?:Jequitimar|indispon|esgotad)[^\n]*", t, re.I)[:8]}
    page.close(); return r


def main():
    res = {}
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(user_agent=UA, locale="pt-BR", timezone_id="America/Sao_Paulo",
                            viewport={"width": 1366, "height": 900})
        for name, fn in [("google_ocupacao", lambda: google_guests(ctx)),
                         ("omnibees", lambda: omnibees(ctx, "bourbon_atibaia", 1895) + omnibees(ctx, "santa_monica", 19725)),
                         ("jequitimar", lambda: jequitimar(ctx))]:
            try: res[name] = fn()
            except Exception as e: res[name] = {"erro": str(e)[:300]}
        b.close()
    (OUT / "resumo.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
