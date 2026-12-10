"""Calibracao automatica: descobre, por hotel e fonte, se o Google mostra a diaria
ou o total da estadia rotulado como diaria.

Teste: mesma data de check-in (sexta) cotada com 2 noites (sex->dom) e 3 noites (sex->seg).
Se a fonte informa a diaria, o "preco por noite" fica estavel (razao ~0,8-1,2).
Se informa o total, ele cresce com as noites (razao ~1,5)."""
import json, os
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from common import CONFIG, ROOT, ocupacao_de

ARQ = ROOT / "data" / "calibracao.json"
VALIDADE_DIAS = 14
POR_EXECUCAO = 3


def carregar():
    return json.loads(ARQ.read_text()) if ARQ.exists() else {"fontes": {}, "hoteis": {}}


def salvar(cal):
    ARQ.write_text(json.dumps(cal, ensure_ascii=False, indent=2) + "\n")


def classificar(razao):
    if razao <= 1.2:
        return "noite"
    if 1.35 <= razao <= 1.75:
        return "total"
    return "duvidosa"


def chave(hotel, fonte):
    return f"{hotel}|{fonte or '?'}"


def pendentes(cal, obs, hoje):
    """Hoteis a calibrar nesta execucao e a data de check-in a usar."""
    forcar = os.environ.get("CALIBRAR") == "todos"
    limite = (datetime.now(timezone.utc) - timedelta(days=VALIDADE_DIAS)).isoformat()
    fontes_vistas = defaultdict(set)
    for o in obs:
        if o["status"] in ("ok", "ok_so_adultos") and o["ofertas"].startswith("["):
            for x in json.loads(o["ofertas"]):
                fontes_vistas[o["hotel"]].add(chave(o["hotel"], x.get("fonte")))
    out = []
    for h in CONFIG["hoteis"]:
        hid = h["id"]
        nova_fonte = any(k not in cal["fontes"] for k in fontes_vistas[hid])
        if not (forcar or cal["hoteis"].get(hid, "") < limite or nova_fonte):
            continue
        # sexta futura (>7 dias) que ja teve preco em 2 noites, preferindo a com mais fontes
        cands = [o for o in obs if o["hotel"] == hid and o["noites"] == "2" and o["status"] in ("ok", "ok_so_adultos") and ocupacao_de(o) == "adultos"
                 and o["checkin"] > (hoje + timedelta(days=7)).isoformat() and o["ofertas"].startswith("[")]
        if not cands:
            continue
        melhor = max(cands, key=lambda o: (len({x.get("fonte") for x in json.loads(o["ofertas"])}), o["coletado_em"]))
        out.append((h, date.fromisoformat(melhor["checkin"]), melhor["status"] == "ok_so_adultos"))
    return out if forcar else out[:POR_EXECUCAO]


def min_por_fonte(row):
    m = {}
    if row["status"] in ("ok", "ok_so_adultos") and row["ofertas"].startswith("["):
        for x in json.loads(row["ofertas"]):
            f = x.get("fonte") or "?"
            m[f] = min(m.get(f, 10**9), x["preco"])
    return m


def registrar(cal, hid, ci, r2, r3):
    p2, p3 = min_por_fonte(r2), min_por_fonte(r3)
    agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    res = {}
    for f in p2.keys() & p3.keys():
        razao = round(p3[f] / p2[f], 2)
        cal["fontes"][chave(hid, f)] = {"modo": classificar(razao), "razao": razao, "p2": p2[f], "p3": p3[f],
                                        "checkin": ci.isoformat(), "medido_em": agora}
        res[f] = (classificar(razao), razao)
    cal["hoteis"][hid] = agora
    return res


def ajustar(hotel, noites, ofertas, cal):
    """Aplica a calibracao a uma lista de ofertas; devolve ofertas ajustadas."""
    out = []
    for x in ofertas:
        c = cal["fontes"].get(chave(hotel, x.get("fonte")))
        y = dict(x)
        if c and c["modo"] == "total":
            y["preco"] = round(x["preco"] / noites); y["corrigido"] = c["razao"]
        elif c and c["modo"] == "duvidosa":
            y["duvidosa"] = c["razao"]
        elif not c:
            y["nao_calibrada"] = True
        out.append(y)
    return out
