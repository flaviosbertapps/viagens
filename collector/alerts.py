"""Envia e-mail com quedas de preco detectadas no ultimo lote.

Requer secrets SMTP_USER, SMTP_PASS (senha de app do Gmail) e ALERTA_PARA.
Sem eles, apenas imprime o que enviaria."""
import csv, json, os, smtplib, sys
from email.mime.text import MIMEText
from datetime import datetime, timedelta, timezone
from common import CONFIG, ROOT, OBS_DIR

DEFINITIVOS = {"ok", "indisponivel", "estadia_minima", "sem_oferta"}  # respostas que fazem sentido


def enviar(assunto, corpo):
    u, p, para = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASS"), os.environ.get("ALERTA_PARA")
    print(f"--- {assunto}\n{corpo}")
    if not (u and p and para):
        print("(SMTP não configurado; e-mail não enviado)"); return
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


def main():
    if os.environ.get("TESTE_EMAIL"):
        enviar("Viagens: e-mail de teste", "Se você recebeu isto, os alertas por e-mail estão funcionando.")
        return
    saude_da_coleta()
    d = json.loads((ROOT / "site" / "data.json").read_text())
    nomes = {h["id"]: h["nome"] for h in d["hoteis"]}
    corte = (datetime.now(timezone.utc) - timedelta(hours=6)).isoformat()
    itens = []
    for k, c in d["celulas"].items():
        if c.get("coletado_em", "") < corte or "preco_noite" not in c:
            continue
        hotel, ci, n = k.split("|")
        motivo = []
        if c.get("variacao_pct", 0) <= -LIMIAR:
            motivo.append(f"caiu {abs(c['variacao_pct'])}% desde a última coleta")
        if len(c["historico"]) >= 3 and c["preco_noite"] <= c["minimo_visto"] and c.get("variacao_pct", 0) < 0:
            motivo.append("menor preço já visto")
        if motivo:
            itens.append(f"- {nomes[hotel]} · {ci} · {n} noite(s): R$ {c['preco_noite']}/noite "
                         f"(total R$ {c['preco_total']}, {c.get('fonte') or 'fonte ?'}, {c.get('regime') or 'regime ?'}) — {'; '.join(motivo)}")
    if not itens:
        print("sem alertas"); return
    enviar(f"Viagens: {len(itens)} queda(s) de preço", "Oportunidades detectadas:\n\n" + "\n".join(itens))


if __name__ == "__main__":
    sys.exit(main())
