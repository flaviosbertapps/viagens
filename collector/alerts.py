"""Envia e-mail com quedas de preco detectadas no ultimo lote.

Requer secrets SMTP_USER, SMTP_PASS (senha de app do Gmail) e ALERTA_PARA.
Sem eles, apenas imprime o que enviaria."""
import csv, json, os, smtplib, sys
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from html import escape
from urllib.parse import quote
from datetime import datetime, timedelta, timezone
from common import CONFIG, ROOT, OBS_DIR, google_ts

PAGINA = "https://flaviosbertapps.github.io/viagens/"
MESES = "jan fev mar abr mai jun jul ago set out nov dez".split()
DIAS = "seg ter qua qui sex sáb dom".split()

DEFINITIVOS = {"ok", "indisponivel", "estadia_minima", "sem_oferta"}  # respostas que fazem sentido


def enviar(assunto, corpo, html=None):
    u, p, para = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASS"), os.environ.get("ALERTA_PARA")
    print(f"--- {assunto}\n{corpo}")
    if html and os.environ.get("PREVIA_HTML"):
        open(os.environ["PREVIA_HTML"], "w").write(html)
    if not (u and p and para):
        print("(SMTP não configurado; e-mail não enviado)"); return
    if html:
        msg = MIMEMultipart("alternative")
        msg.attach(MIMEText(corpo, "plain", "utf-8")); msg.attach(MIMEText(html, "html", "utf-8"))
    else:
        msg = MIMEText(corpo, "plain", "utf-8")
    msg["Subject"], msg["From"], msg["To"] = assunto, u, para
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:   # falha de login derruba o passo (fica visivel no Actions)
        s.login(u, p); s.send_message(msg)
    print("e-mail enviado")


def saude_da_coleta():
    """Avisa se a coleta desta execucao parece quebrada (Google mudou a pagina, bloqueio etc.)."""
    arqs = sorted(OBS_DIR.glob("*.csv"))
    if not arqs:
        return
    ult = max(arqs, key=lambda a: a.stat().st_mtime)
    quando = datetime.strptime(ult.stem[:15], "%Y%m%d-%H%M%S").replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - quando > timedelta(hours=1):
        return  # arquivo nao e desta execucao
    rows = list(csv.DictReader(ult.open()))
    if len(rows) < 10:
        return
    validos = sum(r["status"] in DEFINITIVOS for r in rows)
    taxa = validos / len(rows)
    print(f"saúde da coleta: {validos}/{len(rows)} respostas válidas ({taxa:.0%})")
    if taxa < 0.3:
        from collections import Counter
        cont = Counter(r["status"] for r in rows)
        enviar("Viagens: coleta possivelmente quebrada",
               f"Só {validos} de {len(rows)} cotações deram resposta válida ({taxa:.0%}).\n"
               f"Status: {dict(cont)}\n\nPode ser mudança na página do Google ou bloqueio. "
               f"Veja a execução no GitHub Actions.")

LIMIAR = CONFIG["alerta_queda_pct"]
RECORDE_PCT = CONFIG.get("alerta_recorde_pct", 5)


def brl(v):
    return "R$ " + f"{int(v):,}".replace(",", ".")


def periodo(ci, n):
    a = datetime.fromisoformat(ci); b = a + timedelta(days=int(n))
    mes_a = "" if a.month == b.month else f" {MESES[a.month-1]}"
    return f"{DIAS[a.weekday()]} {a.day}{mes_a} → {DIAS[b.weekday()]} {b.day} {MESES[b.month-1]}"


def link_google(hotel_cfg, ci, n):
    a = datetime.fromisoformat(ci).date()
    ts = google_ts(a, a + timedelta(days=int(n)), CONFIG["ocupacao"]["adultos"], [])
    return f"https://www.google.com/travel/search?q={quote(hotel_cfg['busca'])}&hl=pt-BR&gl=br&curr=BRL&ts={ts}"


def card(it):
    """Um bloco por oportunidade; CSS inline (clientes de e-mail ignoram <style>)."""
    selos = "".join(f'<span style="display:inline-block;background:#e3f4ea;color:#1f8a4c;border-radius:10px;'
                    f'padding:2px 8px;font-size:12px;margin:0 4px 4px 0">{escape(m)}</span>' for m in it["motivos"])
    antes = (f'<span style="color:#9a9893;text-decoration:line-through;font-size:14px;margin-left:8px">{brl(it["antes"])}</span>'
             if it.get("antes") else "")
    return f"""
<tr><td style="padding:0 0 14px 0">
 <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#ffffff;border:1px solid #e3e1db;border-radius:12px">
  <tr><td style="padding:16px 18px">
   <div style="font-size:12px;color:#6b6a66;text-transform:uppercase;letter-spacing:.04em">{escape(it["periodo"])}{' · ' + escape(it["feriado"]) if it["feriado"] else ''}</div>
   <div style="font-size:18px;font-weight:700;color:#1d1d1b;margin:2px 0 8px">{escape(it["hotel"])}</div>
   <div style="margin:0 0 6px"><span style="font-size:26px;font-weight:700;color:#1f8a4c">{brl(it["preco"])}</span>
     <span style="font-size:13px;color:#6b6a66">/noite</span>{antes}</div>
   <div style="font-size:13px;color:#6b6a66;margin:0 0 10px">total {brl(it["total"])} · {it["noites"]} noite(s) · {escape(it["fonte"] or "fonte ?")}{' · ' + escape(it["regime"]) if it["regime"] else ''}{' · típico' + (' de feriado' if it.get('mediana_tipo') == 'feriados' else '') + ' ' + brl(it["mediana"]) if it.get("mediana") else ''}</div>
   <div style="margin:0 0 12px">{selos}</div>
   <a href="{it["link"]}" style="display:inline-block;background:#1d1d1b;color:#ffffff;text-decoration:none;border-radius:8px;padding:8px 14px;font-size:13px">Ver no Google Hotels</a>
  </td></tr>
 </table>
</td></tr>"""


def montar_html(itens, titulo):
    corpo = "".join(card(i) for i in itens)
    return f"""<!DOCTYPE html><html><body style="margin:0;padding:0;background:#f7f6f3">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f7f6f3"><tr><td align="center" style="padding:24px 12px">
 <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif">
  <tr><td style="padding:0 0 16px 0">
   <div style="font-size:22px;font-weight:700;color:#1d1d1b">{escape(titulo)}</div>
   <div style="font-size:13px;color:#6b6a66">Preços para {CONFIG["ocupacao"]["adultos"]} adultos · Google Hotels · fontes aceitas</div>
  </td></tr>
  {corpo}
  <tr><td style="padding:6px 0 0;font-size:12px;color:#9a9893">
   <a href="{PAGINA}" style="color:#6b6a66">Abrir o calendário completo</a> · preços mudam rápido; confira antes de reservar.
  </td></tr>
 </table>
</td></tr></table></body></html>"""


def montar_texto(itens):
    linhas = []
    for i in itens:
        linhas.append(f"{i['hotel']} — {i['periodo']}\n  {brl(i['preco'])}/noite (total {brl(i['total'])}) · {i['fonte'] or 'fonte ?'}"
                      f"{' · antes ' + brl(i['antes']) if i.get('antes') else ''}\n  {'; '.join(i['motivos'])}\n  {i['link']}")
    return "\n\n".join(linhas) + f"\n\nCalendário: {PAGINA}"


def item(d, k, c, motivos):
    hotel, ci, n = k.split("|")
    cfg = next(h for h in CONFIG["hoteis"] if h["id"] == hotel)
    hist = c.get("historico") or []
    fer = next((x["feriado"] for x in d["datas"] if x["checkin"] == ci and x["noites"] == int(n)), "")
    return {"hotel": cfg["nome"], "periodo": periodo(ci, n), "feriado": fer, "noites": n, "preco": c["preco_noite"],
            "total": c["preco_total"], "fonte": c.get("fonte"), "regime": c.get("regime"), "mediana": c.get("mediana"), "mediana_tipo": c.get("mediana_tipo"),
            "antes": hist[-2][1] if len(hist) >= 2 and hist[-2][1] > c["preco_noite"] else None,
            "motivos": motivos, "link": link_google(cfg, ci, n), "ci": ci}


def main():
    if os.environ.get("TESTE_EMAIL") and os.environ["TESTE_EMAIL"] != "layout":
        enviar("Viagens: e-mail de teste", "Se você recebeu isto, os alertas por e-mail estão funcionando.")
        return
    saude_da_coleta()
    if not os.environ.get("TESTE_EMAIL") and not os.environ.get("ALERTA_DIARIO"):
        print("alertas de preço só no resumo diário (primeiro lote do dia)"); return
    d = json.loads((ROOT / "site" / "data.json").read_text())
    nomes = {h["id"]: h["nome"] for h in d["hoteis"]}
    corte = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()  # resumo do dia
    itens = []
    for k, c in d["celulas"].items():
        if c.get("coletado_em", "") < corte or "preco_noite" not in c:
            continue
        motivo = []
        if c.get("variacao_pct", 0) <= -LIMIAR:
            motivo.append(f"caiu {round(abs(c['variacao_pct']))}% desde a última coleta")
        # recorde so conta se bater o minimo anterior com folga (evita alertas de 1-3%)
        ant = [v for _, v in c["historico"][:-1]]
        # recorde acima do tipico e ruido; queda >= LIMIAR alerta sempre (feriados sao caros por natureza)
        if len(ant) >= 2 and c["preco_noite"] <= min(ant) * (1 - RECORDE_PCT / 100) \
                and (c.get("vs_mediana_pct") or 0) <= 0:
            motivo.append(f"menor preço já visto ({round((1 - c['preco_noite'] / min(ant)) * 100)}% abaixo do recorde anterior)")
        if motivo:
            itens.append(item(d, k, c, motivo))
    teste = os.environ.get("TESTE_EMAIL") == "layout"
    if teste:  # amostra com as 3 datas mais abaixo do tipico, para ver o layout
        cands = sorted((x for x in d["celulas"].items() if x[1].get("vs_mediana_pct") is not None
                        and x[0].split("|")[1] > datetime.now().date().isoformat()), key=lambda x: x[1]["vs_mediana_pct"])[:3]
        itens = [item(d, k, c, [f"{round(abs(c['vs_mediana_pct']))}% abaixo do típico", "exemplo de layout"]) for k, c in cands]
    if not itens:
        print("sem alertas"); return
    itens.sort(key=lambda i: (i["ci"], i["hotel"], int(i["noites"])))  # ordem cronologica
    titulo = f"Resumo do dia: {len(itens)} queda{'s' if len(itens) > 1 else ''} de preço"
    hoteis = sorted({i["hotel"] for i in itens})
    assunto = ("[teste] " if teste else "") + f"Viagens: {itens[0]['hotel']} {brl(itens[0]['preco'])}/noite" + \
        (f" e mais {len(itens)-1}" if len(itens) > 1 else "")
    enviar(assunto, montar_texto(itens), montar_html(itens, titulo))


if __name__ == "__main__":
    sys.exit(main())
