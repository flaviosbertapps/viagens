"""Envia e-mail com quedas de preco detectadas no ultimo lote.

Requer secrets SMTP_USER, SMTP_PASS (senha de app do Gmail) e ALERTA_PARA.
Sem eles, apenas imprime o que enviaria."""
import json, os, smtplib, sys
from email.mime.text import MIMEText
from datetime import datetime, timedelta, timezone
from common import CONFIG, ROOT

LIMIAR = CONFIG["alerta_queda_pct"]


def main():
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
    corpo = "Oportunidades detectadas:\n\n" + "\n".join(itens)
    print(corpo)
    u, p, para = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASS"), os.environ.get("ALERTA_PARA")
    if not (u and p and para):
        print("(SMTP não configurado; e-mail não enviado)"); return
    msg = MIMEText(corpo, "plain", "utf-8")
    msg["Subject"] = f"Viagens: {len(itens)} queda(s) de preço"
    msg["From"], msg["To"] = u, para
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(u, p); s.send_message(msg)
    print("e-mail enviado")


if __name__ == "__main__":
    sys.exit(main())
