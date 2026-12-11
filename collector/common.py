import base64, csv, json
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "config.json").read_text())
OBS = ROOT / "data" / "observacoes.csv"
FIELDS = ["coletado_em", "hotel", "checkin", "noites", "status", "preco_noite", "preco_total",
          "fonte", "regime", "hospedes_ok", "ofertas", "ocupacao"]

# "adultos" = serie principal (so adultos); "familia" = com as criancas (teto)
def ocupacao_de(o):
    if o.get("ocupacao"):
        return o["ocupacao"]
    return "adultos" if o["status"] == "ok_so_adultos" else "familia"   # linhas antigas

# Feriados nacionais 2027 (Pascoa 28/03)
FERIADOS = {date(2027, 1, 1): "Ano Novo", date(2027, 2, 8): "Carnaval", date(2027, 2, 9): "Carnaval",
            date(2027, 3, 26): "Sexta-feira Santa", date(2027, 4, 21): "Tiradentes", date(2027, 5, 1): "Dia do Trabalho",
            date(2027, 5, 27): "Corpus Christi", date(2027, 9, 7): "Independência", date(2027, 10, 12): "N. Sra. Aparecida",
            date(2027, 11, 2): "Finados", date(2027, 11, 15): "Proclamação", date(2027, 11, 20): "Consciência Negra",
            date(2027, 12, 25): "Natal"}


def feriado_proximo(ci, noites):
    """Feriado entre quinta antes do check-in e segunda depois do checkout."""
    ini, fim = ci - timedelta(days=(ci.weekday() - 3) % 7 or 0), ci + timedelta(days=noites + 1)
    for d, n in FERIADOS.items():
        if ini <= d <= fim:
            return n
    return ""


def estadias(hotel=None):
    """(checkin, noites) do ano; com hotel, so as estadias configuradas para ele."""
    ano = CONFIG["ano"]
    out = []
    d = date(ano, 1, 1)
    while d.year == ano:
        for e in CONFIG["estadias"]:
            if hotel and "hoteis" in e and hotel not in e["hoteis"]:
                continue
            if d.weekday() == e["inicio_dia_semana"]:
                out.append((d, e["noites"]))
        d += timedelta(days=1)
    return out


# ---- parametro ts do Google Hotels (protobuf) ----
def _varint(n):
    out = b""
    while True:
        b = n & 0x7F; n >>= 7
        out += bytes([b | (0x80 if n else 0)])
        if not n:
            return out


def _f(num, payload):
    return bytes([(num << 3) | 2]) + _varint(len(payload)) + payload


def _date(d):
    return b"\x08" + _varint(d.year) + b"\x10" + _varint(d.month) + b"\x18" + _varint(d.day)


def google_ts(ci, co, adultos, idades, moeda="BRL"):
    hosp = b"".join(_f(1, b"\x08\x03") for _ in range(adultos))
    hosp += b"".join(_f(1, b"\x08\x02\x10" + _varint(a)) for a in idades)
    hosp += b"\x10\x01"
    datas = _f(1, b"\x1a\x00") + _f(2, _f(2, _f(1, _date(ci)) + _f(2, _date(co))) + b"\x32\x02\x08\x00")
    raw = b"\x08\x01" + _f(2, hosp) + _f(3, datas) + _f(5, _f(1, _f(7, moeda.encode())) + b"\x1a\x00")
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


OBS_DIR = ROOT / "data" / "obs"   # um arquivo por execucao: evita conflitos de git


def ler_obs():
    arqs = ([OBS] if OBS.exists() else []) + sorted(OBS_DIR.glob("*.csv"))
    rows = []
    for a in arqs:
        with a.open(newline="") as f:
            rows += list(csv.DictReader(f))
    return rows


def gravar_obs(rows):
    from datetime import datetime, timezone
    OBS_DIR.mkdir(parents=True, exist_ok=True)
    import os
    suf = ("-" + os.environ["HOTEL"]) if os.environ.get("HOTEL") else ""
    arq = OBS_DIR / (datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + suf + ".csv")
    with arq.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
