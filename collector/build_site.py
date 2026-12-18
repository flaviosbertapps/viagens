"""Gera site/data.json a partir de data/observacoes.csv."""
import json, statistics
from collections import defaultdict
from datetime import datetime, timezone
from common import CONFIG, ROOT, estadias, feriado_proximo, ler_obs, ocupacao_de
from datetime import date


import re as _re
_FA = CONFIG.get("fontes_aceitas", {})
_PADROES = [_re.compile(p, _re.I) for p in _FA.get("padroes", [])]
_MATCH = {h["id"]: h["match"].lower() for h in CONFIG["hoteis"]}


def fonte_aceita(hotel, fonte):
    """Site oficial (ou o proprio nome do hotel), Booking.com, Hoteis.com - configuravel."""
    if not _PADROES:
        return bool(fonte)
    f = (fonte or "").strip()
    if any(p.search(f) for p in _PADROES):
        return True
    return _FA.get("aceitar_nome_do_hotel", False) and bool(f) and _MATCH[hotel] in f.lower()


POLITICA = {h["id"]: h.get("criancas") for h in CONFIG["hoteis"]}


def estimar(hotel, piso, teto):
    """Estimativa da diaria da familia pela politica de criancas do hotel (se informada).
    Cada crianca no Google custa (teto - piso) / n_criancas; a politica diz quanto disso se paga."""
    pol, idades = POLITICA.get(hotel), CONFIG["ocupacao"]["idades_criancas"]
    if not pol or not idades or teto <= piso:
        return None
    por_crianca = (teto - piso) / len(idades)
    frac = 0
    for a in idades:
        if a <= pol.get("gratis_ate", -1):
            continue
        frac += pol.get("pct_ate_desconto", 100) / 100 if a <= pol.get("desconto_ate", -1) else 1
    return round(piso + frac * por_crianca)


def construir():
    import calibrar
    cal = calibrar.carregar()
    obs = ler_obs()
    def ajustada(o):
        """Linha com a calibracao aplicada as ofertas; preco = menor oferta ajustada."""
        if o["status"] not in ("ok", "ok_so_adultos") or not o["ofertas"].startswith("["):
            return o, []
        n = int(o["noites"])
        ofs = calibrar.ajustar(o["hotel"], n, json.loads(o["ofertas"]), cal)
        if not ofs:
            return o, []
        # preco principal: menor oferta de fonte identificada; sem fonte so se nao houver outra
        for x in ofs:
            x["aceita"] = fonte_aceita(o["hotel"], x.get("fonte"))
        aceitas = [x for x in ofs if x["aceita"]]
        if not aceitas:
            return dict(o, status="sem_fonte_aceita"), ofs
        m = min(aceitas, key=lambda x: x["preco"])
        o = dict(o, preco_noite=str(m["preco"]), preco_total=str(m["preco"] * n), fonte=m.get("fonte") or o["fonte"],
                 _corrigido=m.get("corrigido"), _duvidosa=m.get("duvidosa"), _nao_cal=bool(m.get("nao_calibrada")))
        return o, ofs

    hist, fam = defaultdict(list), defaultdict(list)
    for o in obs:
        k = (o["hotel"], o["checkin"], int(o["noites"]))
        (hist if ocupacao_de(o) == "adultos" else fam)[k].append(o)
    celulas = {}
    for k in set(hist) | set(fam):
        lst = hist.get(k, [])
        if not lst:  # so ha cotacao da familia
            c = {"status": "sem_cotacao_adultos", "coletado_em": max(o["coletado_em"] for o in fam[k]), "historico": []}
            fk = sorted((a for a in (ajustada(o)[0] for o in fam[k] if o["status"] in ("ok", "ok_so_adultos"))
                         if a["status"] != "sem_fonte_aceita"), key=lambda o: o["coletado_em"])
            if fk:
                c["teto_noite"] = int(fk[-1]["preco_noite"]); c["teto_em"] = fk[-1]["coletado_em"][:10]
            celulas["|".join(map(str, k))] = c
            continue
        lst.sort(key=lambda o: o["coletado_em"])
        adj = [a for a in (ajustada(o) for o in lst if o["status"] in ("ok", "ok_so_adultos"))
               if a[0]["status"] != "sem_fonte_aceita"]
        oks = [a for a, _ in adj]
        ult = lst[-1]
        st = ult["status"]
        if st in ("ok", "ok_so_adultos") and not adj:
            st = "sem_fonte_aceita"
        c = {"status": st, "coletado_em": ult["coletado_em"],
             "historico": [[o["coletado_em"][:10], int(o["preco_noite"])] for o in oks]}
        if oks:
            u, ofs = adj[-1]
            c.update(preco_noite=int(u["preco_noite"]),
                     preco_total=int(u["preco_total"]), fonte=u["fonte"], regime=u["regime"],
                     hospedes_ok=u["hospedes_ok"] == "1", ofertas=ofs,
                     corrigido=u.get("_corrigido"), duvidosa=u.get("_duvidosa"), nao_calibrada=u.get("_nao_cal", False),
                     minimo_visto=min(int(o["preco_noite"]) for o in oks))
            if len(oks) >= 2:
                ant = int(oks[-2]["preco_noite"])
                c["variacao_pct"] = round((c["preco_noite"] - ant) / ant * 100, 1)
        # teto: ultima cotacao da familia (Google cobra criancas como adultos)
        fk = sorted((a for a in (ajustada(o)[0] for o in fam.get(k, []) if o["status"] in ("ok", "ok_so_adultos"))
                     if a["status"] != "sem_fonte_aceita"), key=lambda o: o["coletado_em"])
        if fk and "preco_noite" in c:
            c["teto_noite"] = int(fk[-1]["preco_noite"]); c["teto_em"] = fk[-1]["coletado_em"][:10]
            est = estimar(k[0], c["preco_noite"], c["teto_noite"])
            if est:
                c["estimativa_familia"] = est
        celulas["|".join(map(str, k))] = c
    # mediana por hotel/duracao/tipo (feriado x fim de semana comum) -> desconto relativo
    from datetime import date as _d
    fer = {}
    def tipo(k):
        if k not in fer:
            _, ci, n = k.split("|")
            fer[k] = "feriado" if feriado_proximo(_d.fromisoformat(ci), int(n)) else "comum"
        return fer[k]
    def robusta(ps):
        med = statistics.median(ps)
        normais = [p for p in ps if med / 1.6 <= p <= med * 1.6]  # ignora eventos (shows etc.)
        return statistics.median(normais) if len(normais) >= 3 else med
    for h in CONFIG["hoteis"]:
        for e in CONFIG["estadias"]:
            ks = [k for k, c in celulas.items()
                  if k.startswith(h["id"] + "|") and k.endswith(f"|{e['noites']}") and "preco_noite" in c]
            if not ks:
                continue
            grupos = {t: [celulas[k]["preco_noite"] for k in ks if tipo(k) == t] for t in ("comum", "feriado")}
            geral = robusta([celulas[k]["preco_noite"] for k in ks])
            meds = {t: (robusta(ps) if len(ps) >= 3 else None) for t, ps in grupos.items()}
            # feriado "mais barato" que fim de semana comum = dado ruim (tarifa-base de datas distantes): descarta
            if meds["feriado"] and meds["comum"] and meds["feriado"] < meds["comum"]:
                meds["feriado"] = None
            for k in ks:
                c, t = celulas[k], tipo(k)
                med = meds[t] or meds["comum"] or geral  # feriados com poucos dados caem na mediana comum
                c["vs_mediana_pct"] = round((c["preco_noite"] - med) / med * 100, 1)
                c["mediana"] = round(med)
                c["mediana_tipo"] = "feriados" if t == "feriado" and meds["feriado"] else "fins de semana comuns"
    datas = [{"checkin": ci.isoformat(), "noites": n, "feriado": feriado_proximo(ci, n)} for ci, n in estadias()]
    out = {"gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "ocupacao": CONFIG["ocupacao"], "estadias": CONFIG["estadias"],
           "hoteis": [{"id": h["id"], "nome": h["nome"], "criancas": h.get("criancas")} for h in CONFIG["hoteis"]],
           "datas": datas, "celulas": celulas, "total_observacoes": len(obs)}
    (ROOT / "site" / "data.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    return out


if __name__ == "__main__":
    construir()
    import especial  # paginas avulsas listadas em config.json "especiais" (ex.: "2027-01-18:4")
    for e in CONFIG.get("especiais", []):
        especial.main(e)
