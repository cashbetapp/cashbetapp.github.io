"""CASHBET - análisis de los picks que SALIERON EN LA APP (campo "vis" del registro).

Uso: python analisis.py [desde AAAA-MM-DD]   (por defecto 2026-11-13)
Lee data/ledger.json (descifrado por el flujo) y escribe data/analisis.json SOLO con totales
(acierto, ROI, conteos): no publica picks uno por uno.
"""
import datetime as dt, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evaluar import mercado   # mismo nombre de mercado que usa la validación

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
DESDE = sys.argv[1] if len(sys.argv) > 1 else "2026-11-13"
BANDAS = [("menos de 65 %", 0, 0.645), ("65-69 %", 0.645, 0.695), ("70-73 %", 0.695, 0.735), ("74 %+", 0.735, 1.01)]


def met(xs):
    g = [e for e in xs if e.get("estado") in ("acierto", "fallo")]
    o = {"n": len(g), "aciertos": sum(e["estado"] == "acierto" for e in g),
         "nulos": sum(e.get("estado") in ("push", "nulo") for e in xs), "pendientes": sum(not e.get("estado") for e in xs)}
    if g:
        o["acierto"] = round(100 * o["aciertos"] / len(g), 1)
        o["prob_media"] = round(100 * sum(float(e["p"]) for e in g) / len(g), 1)
        # ROI solo con cuota REAL de una casa (partidos con cuota_casa, props NBA con línea de la casa)
        cu = [e for e in g if e.get("cuota") and (e.get("cuota_casa") or e.get("casa_real") or e.get("pl"))]
        o["con_cuota_real"] = len(cu)
        if cu:
            gan = sum((float(e["cuota"]) - 1) if e["estado"] == "acierto" else -1 for e in cu)
            o["roi"] = {"n": len(cu), "u": round(gan, 2), "pct": round(100 * gan / len(cu), 1),
                        "cuota_media": round(sum(float(e["cuota"]) for e in cu) / len(cu), 2)}
    return o


def banda(p):
    for t, lo, hi in BANDAS:
        if lo <= p < hi:
            return t
    return "?"


def tipo(c, e):
    if c == "partidos":
        return "Partido · " + ("NBA" if e.get("dep") == "nba" else "fútbol") + " · " + str(e.get("m"))
    if c == "props":
        return "Jugador NBA · " + str(e.get("tipo")) + " · " + ("Más" if e.get("lado") == "mas" else "Menos")
    s = {"cor": "Córners", "sot": "Tiros a puerta", "tir": "Tiros", "fal": "Faltas", "tar": "Tarjetas"}.get(e.get("s"), e.get("s"))
    sc = {"t": "partido", "h": "equipo", "a": "equipo"}.get(e.get("sc"), "jugador")
    lado = "Más" if "|mas|" in str(e.get("m")) else "Menos"
    return f"{s} ({sc}) · {lado}"


def main():
    L = json.load(open(os.path.join(DATA, "ledger.json"), encoding="utf-8"))
    todos = []
    for c in ("partidos", "props", "extra"):
        for k, e in (L.get(c) or {}).items():
            if e.get("vis") and e.get("at", "") >= DESDE and not e.get("ret") and e.get("estado") != "retirado":
                todos.append((c, e))
    grupos = {"global": {}, "banda": {}, "deporte": {}, "coleccion": {}, "tipo": {}, "mercado": {}, "dia": {},
              "respaldado": {}, "nba_props_lado": {}, "banda_deporte": {}, "liga": {}}
    def add(g, k, e):
        grupos[g].setdefault(k, []).append(e)
    for c, e in todos:
        p = float(e["p"]); d = "nba" if c == "props" or e.get("dep") == "nba" else "futbol"
        add("global", "todos", e); add("banda", banda(p), e); add("deporte", d, e)
        add("coleccion", c, e); add("tipo", tipo(c, e), e); add("dia", e["at"][:10], e)
        add("banda_deporte", f"{d} · {banda(p)}", e)
        add("respaldado", "sí" if e.get("rsp") else "no", e)
        add("liga", e.get("liga") or e.get("lg") or ("NBA" if d == "nba" else "?"), e)
        try:
            add("mercado", mercado(c, e), e)
        except Exception:
            pass
        if c == "props":
            add("nba_props_lado", ("Más" if e.get("lado") == "mas" else "Menos") + (" · titular-regla" if e["at"] >= "2026-11-14" else " · antes"), e)
    out = {"generado": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "desde": DESDE, "picks_vistos": len(todos),
           **{g: {k: met(v) for k, v in sorted(xs.items())} for g, xs in grupos.items()}}
    json.dump(out, open(os.path.join(DATA, "analisis.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("analisis:", len(todos), "picks que salieron en la app desde", DESDE)


if __name__ == "__main__":
    main()
