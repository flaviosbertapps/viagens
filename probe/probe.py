"""Sondagem de viabilidade: o que o Google Hotels e os sites oficiais devolvem
para um acesso automatizado. Saida em probe/results/<timestamp>/."""
import json, re, sys, time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).parent
OUT = ROOT / "results" / datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
OUT.mkdir(parents=True, exist_ok=True)
HOTEIS = json.loads((ROOT / "hoteis.json").read_text())
ENGINE_RE = re.compile(r"omnibees|hbook|letsbook|cloudbeds|silbeck|asksuite|reserv|booking|motor|accor|synxis|travelclick|simplebooking|niara|fastbooking|d-edge|availpro", re.I)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def capture(page, tag):
    page.screenshot(path=str(OUT / f"{tag}.png"), full_page=False)
    text = page.inner_text("body")
    (OUT / f"{tag}.txt").write_text(text)
    return text


def probe_google(ctx, h):
    page = ctx.new_page()
    r = {"hotel": h["id"], "fonte": "google_hotels"}
    try:
        url = f"https://www.google.com/travel/search?q={quote(h['nome'])}&hl=pt-BR&gl=br&curr=BRL"
        resp = page.goto(url, timeout=45000, wait_until="domcontentloaded")
        page.wait_for_timeout(6000)
        r["status"] = resp.status if resp else None
        r["url_final"] = page.url
        text = capture(page, f"google_{h['id']}")
        low = text.lower()
        r["captcha_ou_bloqueio"] = any(k in low for k in ["unusual traffic", "tráfego incomum", "captcha", "not a robot", "não sou um robô"]) or "/sorry/" in page.url
        r["consentimento"] = "consent." in page.url or "antes de continuar" in low or "before you continue" in low
        r["precos_encontrados"] = re.findall(r"R\$\s?[\d\.]+", text)[:15]
    except Exception as e:
        r["erro"] = str(e)[:300]
    page.close()
    return r


def probe_site(ctx, h, site, i):
    page = ctx.new_page()
    r = {"hotel": h["id"], "fonte": "site_oficial", "site": site}
    reqs = []
    page.on("request", lambda q: reqs.append(q.url) if q.resource_type in ("xhr", "fetch", "document") else None)
    try:
        resp = page.goto(site, timeout=45000, wait_until="domcontentloaded")
        page.wait_for_timeout(6000)
        r["status"] = resp.status if resp else None
        r["url_final"] = page.url
        text = capture(page, f"site_{h['id']}_{i}")
        links = page.eval_on_selector_all("a[href], iframe[src], form[action]",
                                          "els => els.map(e => e.href || e.src || e.action)")
        r["links_reserva"] = sorted({l for l in links if l and ENGINE_RE.search(l)})[:20]
        r["requests_motor"] = sorted({u for u in reqs if ENGINE_RE.search(u)})[:20]
        r["mencoes_regime"] = sorted({m.lower() for m in re.findall(r"pens[ãa]o completa|all[- ]inclusive|meia pens[ãa]o|caf[ée] da manh[ãa]", text, re.I)})
        r["bloqueio"] = any(k in text.lower() for k in ["access denied", "cloudflare", "verify you are human", "attention required"])
    except Exception as e:
        r["erro"] = str(e)[:300]
    page.close()
    return r


def main():
    results = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(user_agent=UA, locale="pt-BR", timezone_id="America/Sao_Paulo",
                            viewport={"width": 1366, "height": 900})
        for h in HOTEIS:
            results.append(probe_google(ctx, h)); time.sleep(4)
            for i, s in enumerate(h["sites"]):
                results.append(probe_site(ctx, h, s, i)); time.sleep(3)
        b.close()
    (OUT / "resumo.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.exit(main())
