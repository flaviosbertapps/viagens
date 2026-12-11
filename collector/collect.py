"""Coleta um lote de cotacoes no Google Hotels e anexa em data/observacoes.csv.

Prioridade: combinacoes nunca coletadas, depois as mais antigas; datas proximas
e feriados envelhecem mais rapido."""
import json, os, random, re, sys, time
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote
from playwright.sync_api import sync_playwright
from common import CONFIG, ROOT, estadias, feriado_proximo, google_ts, gravar_obs, ler_obs, ocupacao_de

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
OCC = CONFIG["ocupacao"]
DEBUG = ROOT / "data" / ("alvo" if os.environ.get("ALVO") else "debug")
OCUPACOES = {"adultos": (OCC["adultos"], []), "familia": (OCC["adultos"], OCC["idades_criancas"])}
FONTES = r"(Booking\.com|Expedia[\w\.]*|Hot[ée]is\.com|Hotels\.com|Decolar[\w\.]*|Trip\.com|Agoda|Priceline|Zarpo|Vrbo|Accor[\w ]*|ALL\.com|Site oficial|[A-Z][\w&\.\- ]{2,40}(?:Resort|Hotel|Hotéis)[\w ]*)"
REGIMES = [("pensão completa", r"pens[ãa]o completa|todas as refei"), ("all inclusive", r"all[- ]inclusive|tudo inclu"),
           ("meia pensão", r"meia[- ]pens[ãa]o"), ("café da manhã", r"caf[ée] da manh[ãa]")]


def prioridade(obs, hoje):
    ultima = {}
    for o in obs:
        if o["status"] in ("erro", "erro_google", "bloqueado", "hotel_nao_encontrado", "invalido"):
            continue  # falha nao conta como coletado
        k = (o["hotel"], o["checkin"], int(o["noites"]), ocupacao_de(o))
        if k not in ultima or o["coletado_em"] > ultima[k]:
            ultima[k] = o["coletado_em"]
    tarefas = []
    for h in CONFIG["hoteis"]:
        for ci, n in estadias(h["id"]):
            if ci <= hoje:
                continue
            for oc in OCUPACOES:
                k = (h["id"], ci.isoformat(), n, oc)
                dias = (ci - hoje).days
                ttl = 2 if dias <= 60 else 4 if dias <= 150 else 7   # dias ate "envelhecer"
                if feriado_proximo(ci, n):
                    ttl = max(1, ttl // 2)
                if oc == "familia":
                    ttl *= OCC.get("teto_a_cada", 4)
                if k not in ultima:
                    score = (1000 if oc == "adultos" else 500) - dias / 10
                else:
                    idade = (datetime.now(timezone.utc) - datetime.fromisoformat(ultima[k])).total_seconds() / 86400
                    score = idade / ttl
                if k not in ultima or score >= 1:
                    tarefas.append((score, h, ci, n, oc))
    tarefas.sort(key=lambda t: -t[0])
    return tarefas


def regime(txt):
    for nome, rx in REGIMES:
        if re.search(rx, txt, re.I):
            return nome
    return ""


def brl(s):
    return int(re.sub(r"\D", "", s))


def painel(text, match):
    """Recorta o painel do hotel (aba Precos) do texto da pagina."""
    i = text.find("Voltar para a lista de todos os resultados")
    if i < 0:
        return None
    nome_antes = text[max(0, i - 200):i]
    if match.lower() not in nome_antes.lower():
        return None
    seg = text[i:]
    for fim in ["Monitorar este hotel", "Hotéis semelhantes", "Patrocinado·Hotéis", "Hotéis conhecidos",
                "Aluguel por temporada", "As pessoas também"]:
        j = seg.find(fim)
        if j > 0:
            seg = seg[:j]; break
    return seg


def ofertas(seg):
    linhas = [l.strip() for l in seg.splitlines() if l.strip()]
    out = []
    for i, l in enumerate(linhas):
        m = re.fullmatch(r"R\$\s?([\d\.]+)", l)
        # oferta real do hotel: preco seguido do botao "Acessar site"
        if not m or i + 1 >= len(linhas) or not linhas[i + 1].startswith("Acessar site"):
            continue
        ctx = linhas[max(0, i - 3):i]
        # fonte: ate 6 linhas acima, sem atravessar a oferta anterior
        acima = []
        for c in reversed(linhas[max(0, i - 6):i]):
            if c.startswith("Acessar site") or c.startswith("Ver preço"):
                break
            acima.append(c)
        fonte = next((c for c in acima if re.fullmatch(FONTES, c)), "")
        if not fonte and acima:
            # bloco da oferta comeca no nome de quem vende (logo apos o "Acessar site" anterior)
            prim = acima[-1]
            if len(prim) <= 40 and not re.match(r"^[\d,·R\$]|^(Preço|Patrocinado|Todas as|Cancelamento|Wi-Fi|Café)", prim):
                fonte = prim
        desc = " | ".join(ctx)
        out.append({"preco": brl(m.group(1)), "fonte": fonte, "regime": regime(desc), "desc": desc[:160]})
    return out


def coletar_um(page, h, ci, n, qs_cache, adultos=None, idades=None, ocupacao=None):
    co = ci + timedelta(days=n)
    if ocupacao:
        adultos, idades = OCUPACOES[ocupacao]
    adultos = OCC["adultos"] if adultos is None else adultos
    idades = OCC["idades_criancas"] if idades is None else idades
    ocupacao = ocupacao or ("adultos" if not idades else "familia")
    ts = google_ts(ci, co, adultos, idades)
    base = f"https://www.google.com/travel/search?q={quote(h['busca'])}&hl=pt-BR&gl=br&curr=BRL&ts={ts}"
    row = {"coletado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"), "hotel": h["id"],
           "checkin": ci.isoformat(), "noites": n, "status": "erro", "preco_noite": "", "preco_total": "",
           "fonte": "", "regime": "", "hospedes_ok": "", "ofertas": "", "ocupacao": ocupacao}
    try:
        urls = ([base + "&qs=" + qs_cache[h["id"]]] if h["id"] in qs_cache else []) + [base]
        seg = None
        for url in urls:
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(3500)
            if "/sorry/" in page.url:
                row["status"] = "bloqueado"; return row
            for espera in (20, 60):
                if not page.inner_text("body").lstrip().startswith("500."):
                    break
                page.wait_for_timeout(espera * 1000)
                page.goto(url, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(3500)
            if page.inner_text("body").lstrip().startswith("500."):
                row["status"] = "erro_google"; return row
            if "Voltar para a lista" not in page.inner_text("body"):
                try:
                    page.locator(f"a:has-text(\"{h['match']}\")").first.click(timeout=6000)
                    page.wait_for_timeout(3500)
                except Exception:
                    continue
            try:
                page.locator("[role='tab']:has-text('Preços')").first.click(timeout=4000)
                page.wait_for_timeout(3000)
            except Exception:
                pass
            seg = painel(page.inner_text("body"), h["match"])
            for _ in range(6):  # precos carregam depois do painel
                if not seg or re.search(r"\nR\$\s?[\d\.]+\n", seg):
                    break
                page.wait_for_timeout(2000)
                seg = painel(page.inner_text("body"), h["match"])
            if seg:
                m = re.search(r"[?&]qs=([^&]+)", page.url)
                if m:
                    qs_cache[h["id"]] = m.group(1)
                break
        dbg = DEBUG / f"{h['id']}_{ci}_{n}_{ocupacao}"
        dbg.with_suffix(".txt").write_text(page.inner_text("body"))
        if os.environ.get("ALVO"):
            page.screenshot(path=str(dbg.with_suffix(".png")), full_page=True)
            dbg.with_suffix(".html").write_text(page.content())
        if not seg:
            page.screenshot(path=str(dbg.with_suffix(".png")))
            row["status"] = "hotel_nao_encontrado"; return row
        ofs = ofertas(seg)
        row["hospedes_ok"] = "1" if re.search(rf"\b{adultos + len(idades)} hóspedes", seg) else "0"
        if not ofs:
            m = re.search(r"Disponível para ([^\n]+?) por R\$\s?([\d\.]+)", seg)
            if m:
                row["status"] = "indisponivel"
                row["ofertas"] = json.dumps({"sugestao": m.group(1), "preco": brl(m.group(2))}, ensure_ascii=False)
                return row
            m = re.search(r"disponibilidade para estadia de (\d+) noites?.*?R\$\s?([\d\.]+)", seg)
            if m:
                row["status"] = "estadia_minima"
                row["ofertas"] = json.dumps({"min_noites": int(m.group(1)), "preco_noite_extra": brl(m.group(2))})
                return row
            if "Entrar em contato com esse hotel" in seg:
                row["status"] = "sem_oferta"
                return row
            page.screenshot(path=str(dbg.with_suffix(".png")), full_page=True)
            row["status"] = "sem_preco"
            row["ofertas"] = json.dumps({"trecho": seg[:300]}, ensure_ascii=False)
            return row
        if not re.search(r"\nR\$", seg) or len(ofs) < 2:
            page.screenshot(path=str(dbg.with_suffix(".png")), full_page=True)
        melhor = min(ofs, key=lambda o: o["preco"])
        row.update(status="ok", preco_noite=melhor["preco"], preco_total=melhor["preco"] * n,
                   fonte=melhor["fonte"], regime=melhor["regime"] or regime(seg),
                   ofertas=json.dumps(ofs[:12], ensure_ascii=False))
    except Exception as e:
        row["ofertas"] = json.dumps({"erro": str(e)[:200]})
    return row


def main():
    lote = int(os.environ.get("LOTE") or CONFIG["lote_por_execucao"])
    alvo = os.environ.get("ALVO")  # ex.: "mavsa:2027-02-12:2" para depurar uma cotacao
    if alvo:
        tarefas = []
        for a in alvo.split(","):  # varios alvos separados por virgula
            hid, ci, n = a.strip().split(":")
            for oc in OCUPACOES:
                tarefas.append((0, next(h for h in CONFIG["hoteis"] if h["id"] == hid), date.fromisoformat(ci), int(n), oc))
    elif os.environ.get("HOTEL"):  # varredura completa de um hotel (so adultos)
        h = next(x for x in CONFIG["hoteis"] if x["id"] == os.environ["HOTEL"])
        tarefas = [(0, h, ci, n, "adultos") for ci, n in estadias(h["id"]) if ci > date.today()]
    else:
        tarefas = prioridade(ler_obs(), date.today())[:lote]
    import calibrar
    cal = calibrar.carregar()
    calib = [] if (alvo or os.environ.get("HOTEL")) else calibrar.pendentes(cal, ler_obs(), date.today())
    print(f"{len(tarefas)} tarefas neste lote; {len(calib)} calibrações")
    rows, qs_cache = [], {}
    import shutil; shutil.rmtree(DEBUG, ignore_errors=True); DEBUG.mkdir(parents=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(user_agent=UA, locale="pt-BR", timezone_id="America/Sao_Paulo",
                            viewport={"width": 1366, "height": 900})
        page = ctx.new_page()
        bloqueios = 0
        for _, h, ci, n, oc in tarefas:
            r = coletar_um(page, h, ci, n, qs_cache, ocupacao=oc)
            print(r["hotel"], r["checkin"], r["noites"], oc, r["status"], r["preco_noite"], r["fonte"], r["regime"])
            rows.append(r)
            bloqueios = bloqueios + 1 if r["status"] in ("bloqueado", "erro_google") else 0
            if bloqueios >= 3:
                print("3 erros/bloqueios seguidos; parando o lote"); break
            time.sleep(random.uniform(4, 8))
        for h, ci, _ in calib:
            r2 = coletar_um(page, h, ci, 2, qs_cache, ocupacao="adultos"); time.sleep(random.uniform(4, 8))
            r3 = coletar_um(page, h, ci, 3, qs_cache, ocupacao="adultos"); time.sleep(random.uniform(4, 8))
            res = calibrar.registrar(cal, h["id"], ci, r2, r3)
            print("calibração", h["id"], ci, r2["status"], r3["status"], res)
        calibrar.salvar(cal)
        b.close()
    gravar_obs(rows)
    ok = sum(r["status"] == "ok" for r in rows)
    print(f"ok={ok}/{len(rows)}")


if __name__ == "__main__":
    sys.exit(main())
