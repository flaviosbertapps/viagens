"""Gera site/data.json a partir de data/observacoes.csv."""
import json, statistics
from collections import defaultdict
from datetime import datetime, timezone
from common import CONFIG, ROOT, estadias, feriado_proximo, ler_obs
from datetime import date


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
        m = min(ofs, key=lambda x: x["preco"])
        o = dict(o, preco_noite=str(m["preco"]), preco_total=str(m["preco"] * n), fonte=m.get("fonte") or o["fonte"],
                 _corrigido=m.get("corrigido"), _duvidosa=m.get("duvidosa"), _nao_cal=bool(m.get("nao_calibrada")))
        return o, ofs

    hist = defaultdict(list)
    for o in obs:
        hist[(o["hotel"], o["checkin"], int(o["noites"]))].append(o)
    celulas = {}
    for k, lst in hist.items():
        lst.sort(key=lambda o: o["coletado_em"])
        adj = [ajustada(o) for o in lst if o["status"] in ("ok", "ok_so_adultos")]
        oks = [a for a, _ in adj]
        ult = lst[-1]
        c = {"status": ult["status"], "coletado_em": ult["coletado_em"],
             "historico": [[o["coletado_em"][:10], int(o["preco_noite"])] for o in oks]}
        if oks:
            u, ofs = adj[-1]
            c.update(so_adultos=u["status"] == "ok_so_adultos", preco_noite=int(u["preco_noite"]),
                     preco_total=int(u["preco_total"]), fonte=u["fonte"], regime=u["regime"],
                     hospedes_ok=u["hospedes_ok"] == "1", ofertas=ofs,
                     corrigido=u.get("_corrigido"), duvidosa=u.get("_duvidosa"), nao_calibrada=u.get("_nao_cal", False),
                     minimo_visto=min(int(o["preco_noite"]) for o in oks))
            if len(oks) >= 2:
                ant = int(oks[-2]["preco_noite"])
                c["variacao_pct"] = round((c["preco_noite"] - ant) / ant * 100, 1)
        celulas["|".join(map(str, k))] = c
    # mediana por hotel/duracao -> desconto relativo
    for h in CONFIG["hoteis"]:
        for e in CONFIG["estadias"]:
            ps = [c["preco_noite"] for k, c in celulas.items()
                  if k.startswith(h["id"] + "|") and k.endswith(f"|{e['noites']}") and "preco_noite" in c]
            if ps:
                med = statistics.median(ps)
                for k, c in celulas.items():
                    if k.startswith(h["id"] + "|") and k.endswith(f"|{e['noites']}") and "preco_noite" in c:
                        c["vs_mediana_pct"] = round((c["preco_noite"] - med) / med * 100, 1)
                        c["mediana"] = round(med)
    datas = [{"checkin": ci.isoformat(), "noites": n, "feriado": feriado_proximo(ci, n)} for ci, n in estadias()]
    out = {"gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "ocupacao": CONFIG["ocupacao"], "estadias": CONFIG["estadias"],
           "hoteis": [{"id": h["id"], "nome": h["nome"]} for h in CONFIG["hoteis"]],
           "datas": datas, "celulas": celulas, "total_observacoes": len(obs)}
    (ROOT / "site" / "data.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    return out


if __name__ == "__main__":
    construir()
