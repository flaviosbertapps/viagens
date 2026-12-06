"""Sondagem 2: Google Hotels com datas/BRL/ocupacao + descoberta de motores de reserva."""
import base64, json, re, time
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import quote
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).parent
OUT = ROOT / "results" / ("v2-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"))
OUT.mkdir(parents=True, exist_ok=True)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
HOTEIS = {
    "jequitimar": "Sofitel Guarujá Jequitimar",
    "novotel_itu": "Novotel Itu Golf & Resort",
    "mavsa": "Mavsa Resort",
    "santa_monica": "Hotel Fazenda Santa Mônica Louveira",
    "royal_palm": "Royal Palm Plaza Resort Campinas",
    "taua_atibaia": "Tauá Resort Atibaia",
    "bourbon_atibaia": "Bourbon Atibaia Resort",
}
ESTADIAS = [(date(2027, 3, 12), date(2027, 3, 14)), (date(2027, 3, 13), date(2027, 3, 14)),
            (date(2027, 5, 14), date(2027, 5, 16)), (date(2027, 5, 15), date(2027, 5, 16))]
SITES = {  # descoberta de motor de reserva
    "santa_monica": ["https://hotelfazendasantamonica.com.br/"],
    "taua_atibaia": ["https://tauaresorts.com.br/", "https://tauaresorts.com.br/atibaia/"],
    "bourbon_atibaia": ["https://www.bourbon.com.br/hotel/bourbon-atibaia-resort", "https://www.bourbon.com.br/"],
    "mavsa": ["http://www.mavsa.com.br/", "https://mavsa.com.br/", "https://www.mavsaresort.com.br/"],
    "royal_palm": ["https://royalpalmplazaresort.com.br/"],
}
ENGINE_RE = re.compile(r"omnibees|hbook|letsbook|cloudbeds|silbeck|synxis|travelclick|simplebooking|niara|fastbooking|d-edge|availpro|bookingengine|motor-?de-?reserva|be\.|reservas?\.", re.I)


def varint(n):
    out = b""
    while True:
        b = n & 0x7F; n >>= 7
        out += bytes([b | (0x80 if n else 0)])
        if not n: return out


def fld(num, payload):  # length-delimited
    return bytes([(num << 3) | 2]) + varint(len(payload)) + payload


def d_msg(d):
    return b"\x08" + varint(d.year) + b"\x10" + varint(d.month) + b"\x18" + varint(d.day)


def ts(ci, co, cur="BRL"):
    dates = fld(2, fld(2, fld(1, d_msg(ci)) + fld(2, d_msg(co))))
    raw = b"\x08\x00" + fld(3, dates) + b"\x32\x02\x08\x00" + fld(5, fld(1, fld(7, cur.encode())))
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def prices(text):
    return re.findall(r"R\$\s?[\d\.]+", text)


def set_guests(page, log):
    """Tenta 2 adultos + 2 criancas (2 e 5) pela interface; registra o que conseguiu."""
    try:
        btn = page.locator("[aria-label*='óspede'], [aria-label*='viajante'], [aria-label*='Número de']").first
        btn.click(timeout=5000); page.wait_for_timeout(1000)
        add_child = page.locator("[aria-label*='Adicionar criança'], [aria-label*='crianças'] >> text=+").first
        for _ in range(2):
            page.locator("button[aria-label*='riança']").filter(has_text="").last.click(timeout=3000)
            page.wait_for_timeout(500)
        selects = page.locator("select")
        n = selects.count(); log["selects_idade"] = n
        ages = ["2", "5"]
        for i in range(min(n, 2)):
            try: selects.nth(n - 2 + i).select_option(label=re.compile(ages[i]))
            except Exception as e: log.setdefault("idade_erros", []).append(str(e)[:120])
        page.screenshot(path=str(OUT / f"{log['tag']}_guests.png"))
        page.locator("button:has-text('Concluído'), button:has-text('Concluir'), button:has-text('OK')").first.click(timeout=3000)
        page.wait_for_timeout(4000)
        log["guests_ok"] = True
    except Exception as e:
        log["guests_erro"] = str(e)[:200]


def probe_google(ctx, hid, nome):
    rows = []
    page = ctx.new_page()
    for k, (ci, co) in enumerate(ESTADIAS):
        tag = f"g_{hid}_{ci:%m%d}_{(co-ci).days}n"
        r = {"hotel": hid, "checkin": str(ci), "noites": (co - ci).days, "tag": tag}
        try:
            url = f"https://www.google.com/travel/search?q={quote(nome)}&hl=pt-BR&gl=br&curr=BRL&ts={ts(ci, co)}"
            page.goto(url, timeout=45000, wait_until="domcontentloaded"); page.wait_for_timeout(5000)
            r["url_busca"] = page.url
            if "/entity/" not in page.url:
                # clicar no card cujo nome bate
                first_word = nome.split()[0]
                cards = page.locator(f"a:has-text('{first_word}')")
                r["cards"] = cards.count()
                if cards.count():
                    cards.first.click(timeout=5000); page.wait_for_timeout(5000)
            r["url_hotel"] = page.url
            if k == 0:
                set_guests(page, r)
                r["url_pos_guests"] = page.url
            # aba de precos
            try:
                page.locator("[role='tab']:has-text('Preços'), a:has-text('Preços')").first.click(timeout=4000)
                page.wait_for_timeout(4000)
            except Exception: pass
            page.screenshot(path=str(OUT / f"{tag}.png"), full_page=True)
            text = page.inner_text("body"); (OUT / f"{tag}.txt").write_text(text)
            r["titulo"] = page.title()
            r["precos"] = prices(text)[:20]
            r["usd"] = len(re.findall(r"US\$", text))
            r["bloqueio"] = "/sorry/" in page.url
            r["fontes"] = sorted(set(re.findall(r"(Booking\.com|Expedia[\w\.]*|Hoteis\.com|Hotels\.com|Decolar[\w\.]*|Trip\.com|Agoda|Site oficial|Priceline|Zarpo)", text)))
        except Exception as e:
            r["erro"] = str(e)[:300]
        rows.append(r); time.sleep(3)
    page.close()
    return rows


def probe_site(ctx, hid, url, i):
    page = ctx.new_page(); reqs = []
    page.on("request", lambda q: reqs.append(q.url))
    r = {"hotel": hid, "site": url}
    try:
        resp = page.goto(url, timeout=45000, wait_until="domcontentloaded"); page.wait_for_timeout(7000)
        r["status"] = resp.status if resp else None; r["url_final"] = page.url
        html = page.content(); (OUT / f"site_{hid}_{i}.html").write_text(html)
        page.screenshot(path=str(OUT / f"site_{hid}_{i}.png"))
        r["engine_snippets"] = sorted({html[max(0, m.start()-80):m.end()+120].replace("\n", " ")
                                       for m in re.finditer(r"omnibees|hbook|letsbook|silbeck|synxis|simplebooking|niara|fastbooking|cloudbeds|asksuite", html, re.I)})[:10]
        r["requests_motor"] = sorted({u for u in reqs if ENGINE_RE.search(u)})[:25]
        links = page.eval_on_selector_all("a[href]", "els => els.map(e => [e.innerText.trim().slice(0,40), e.href])")
        r["links_reservar"] = [l for l in links if re.search(r"reserv|book|tarifa|disponib", l[0] + l[1], re.I)][:20]
    except Exception as e:
        r["erro"] = str(e)[:300]
    page.close(); return r


def main():
    res = {"google": [], "sites": []}
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(user_agent=UA, locale="pt-BR", timezone_id="America/Sao_Paulo",
                            viewport={"width": 1366, "height": 900}, ignore_https_errors=True)
        for hid, nome in HOTEIS.items():
            res["google"] += probe_google(ctx, hid, nome)
        for hid, urls in SITES.items():
            for i, u in enumerate(urls):
                res["sites"].append(probe_site(ctx, hid, u, i))
        b.close()
    (OUT / "resumo.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))
    print(json.dumps(res, ensure_ascii=False, indent=1)[:20000])


if __name__ == "__main__":
    main()
