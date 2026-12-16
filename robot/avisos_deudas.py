"""CASH FINANZAS (web/deudas) - recordatorios push que llegan con la app cerrada.
La app guarda en Firestore avisos/{uid} (proyecto mis-deudas-416cd):
  subs {hash: suscripción JSON}, hora, pagos, subsc, sueldo, rutina, rutinaHora, ultimaTx, eventos [{f, t, n, v, c}]
Este robot corre cada 20 min (robot.yml) y, a la hora elegida (hora Colombia), envía:
  - cuotas de deudas: el día antes y el mismo día
  - suscripciones y pagos fijos con día: el mismo día
  - sueldo: el mismo día
  - rutina: si a la hora de la rutina no hay nada anotado hoy
  - presupuesto: al llegar al 80 % del tope de una categoría y al pasarse (presu {ym, cats {cat: {n, tope, g}}}),
    sumando lo anotado con el atajo o los SMS del banco que la app aún no ha recogido (rapido/{rk}/items)
Al tocar el aviso se abre la app con el formulario listo (u = ./?abrir=deuda:ID, gasto:ID, ingreso:ID o nuevo).
Lo enviado queda en el mismo documento (campo env) para no repetir.
Secretos (solo en GitHub Actions): VAPID_PRIVATE (el mismo de CASHBET) y DEUDAS_ROBOT_PASS. Sin ellos no hace nada.
Prueba sin enviar: python avisos_deudas.py --seco avisos_prueba.json [--ahora 2026-12-15T08:05:00-05:00]"""
import json, os, re, sys, unicodedata, datetime as dt, urllib.parse, urllib.request, urllib.error

API_KEY = "AIzaSyBWj1p_PeayqGXBM5UsEMjFHxVxlrOdOQ0"   # clave pública de la app web (no es secreta)
PROYECTO = "mis-deudas-416cd"
ROBOT = "robot-avisos@mis-deudas-416cd.firebaseapp.com"
BASE = f"https://firestore.googleapis.com/v1/projects/{PROYECTO}/databases/(default)/documents"
COL = dt.timezone(dt.timedelta(hours=-5))


def _req(url, body=None, h=None, metodo=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=metodo or ("POST" if data else "GET"),
                                 headers={"Content-Type": "application/json", **(h or {})})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.load(r)


def _val(v):
    if "mapValue" in v:
        return {k: _val(x) for k, x in (v["mapValue"].get("fields") or {}).items()}
    if "arrayValue" in v:
        return [_val(x) for x in v["arrayValue"].get("values") or []]
    for k in ("stringValue", "booleanValue", "timestampValue"):
        if k in v:
            return v[k]
    if "integerValue" in v:
        return int(v["integerValue"])
    if "doubleValue" in v:
        return float(v["doubleValue"])
    return None


def _fs(x):
    """Python -> valor tipado de Firestore REST."""
    if isinstance(x, bool):
        return {"booleanValue": x}
    if isinstance(x, int):
        return {"integerValue": str(x)}
    if isinstance(x, float):
        return {"doubleValue": x}
    if isinstance(x, dict):
        return {"mapValue": {"fields": {k: _fs(v) for k, v in x.items()}}}
    if isinstance(x, list):
        return {"arrayValue": {"values": [_fs(v) for v in x]}}
    return {"stringValue": str(x)}


def entrar():
    return _req(f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={API_KEY}",
                {"email": ROBOT, "password": os.environ["DEUDAS_ROBOT_PASS"], "returnSecureToken": True})["idToken"]


def documentos(tok):
    h, out, pt = {"Authorization": "Bearer " + tok}, [], ""
    while True:
        d = _req(f"{BASE}/avisos?pageSize=300" + (f"&pageToken={pt}" if pt else ""), h=h)
        for doc in d.get("documents") or []:
            f = {k: _val(v) for k, v in (doc.get("fields") or {}).items()}
            f["_uid"] = doc["name"].rsplit("/", 1)[1]
            out.append(f)
        pt = d.get("nextPageToken")
        if not pt:
            return out


def pendientes(tok, rk):
    """Lo anotado con el atajo o los SMS que la app todavía no ha recogido."""
    if not rk or not re.fullmatch(r"[a-z0-9]{10,40}", rk):
        return []
    try:
        d = _req(f"{BASE}/rapido/{rk}/items?pageSize=300", h={"Authorization": "Bearer " + tok})
    except Exception:
        return []
    return [{k: _val(v) for k, v in (x.get("fields") or {}).items()} for x in d.get("documents") or []]


def _sin(t):
    return "".join(c for c in unicodedata.normalize("NFD", str(t or "").lower()) if unicodedata.category(c) != "Mn")


CAT_PAL = [(r"mercad|\bd1\b|\bara\b|exito|olimpica|jumbo|carulla|tienda|fruver|supermerc|makro|isimo|panader|carnicer", "Comida y mercado"),
           (r"almuerz|desayun|restaur|rappi|domicil|hamburg|pizza|cafe|helad|cerve|licor|cine|\bbar\b|mcdonald|kfc|frisby|crepes|el corral|juan valdez|starbucks|ifood", "Salidas y diversión"),
           (r"\bbus\b|taxi|uber|didi|indriver|cabify|transmilenio|tullave|gasolin|terpel|primax|biomax|parquead|peaje|sitp", "Transporte"),
           (r"\bluz\b|acueduct|\bepm\b|codensa|enel|vanti|gases|energia|emcali", "Servicios (luz, agua, gas)"),
           (r"celular|recarga|claro|movistar|\btigo\b|\bwom\b|\betb\b|internet", "Celular e internet"),
           (r"droguer|farmac|cruz verde|cafam|colsubsidio|la rebaja|clinica|hospital|odont", "Salud"),
           (r"ropa|zapat|tenis|zara|koaj|arturo calle|studio f|bershka|peluquer|barber", "Ropa y personales"),
           (r"netflix|spotify|disney|\bhbo\b|prime video|youtube|icloud|smart ?fit|bodytech|gimnas", "Suscripciones")]


def item_gasto(x):
    """(categoría, valor) si el ítem pendiente es un gasto; None si no."""
    if x.get("tipo") != "gasto":
        return None
    if x.get("cat") != "sms":
        return (x.get("cat") or "Otros", int(x.get("valor") or 0))
    try:
        t = urllib.parse.unquote_plus(x.get("nota") or "")
    except Exception:
        t = x.get("nota") or ""
    n = _sin(t)
    if re.search(r"recibiste|te (enviaron|transfirieron|consignaron)|consignacion|abono a tu|nomina|retir|avance|pago (a|de) (tu |su )?tarjeta", n):
        return None
    if not re.search(r"compraste|compra|pagaste|pago por|transferiste|enviaste|debito|transaccion", n):
        return None
    m = re.search(r"(?:cop|\$|usd)\s*\$?\s*(\d[\d.,]*)", t, re.I)
    if not m:
        return None
    v = m.group(1).rstrip(".,")
    v = re.sub(r"[.,]\d{1,2}$", "", v)
    v = int(re.sub(r"\D", "", v) or 0)
    cat = next((c for r, c in CAT_PAL if re.search(r, n)), "Otros")
    return (cat, v) if v > 0 else None


def link(e):
    return f"./?abrir={e.get('t')}:{e.get('i')}" if e.get("i") else "./"


def pesos(v):
    return "$ " + f"{int(round(v or 0)):,}".replace(",", ".")


def mensajes(u, ahora, pend=()):
    """Lista de (clave, payload) que le tocan a este usuario ahora y aún no se enviaron."""
    if not u.get("on") or not u.get("subs"):
        return []
    loc = ahora.astimezone(COL)
    hoy = loc.strftime("%Y-%m-%d")
    man = (loc + dt.timedelta(days=1)).strftime("%Y-%m-%d")
    env, out = u.get("env") or {}, []
    if not (6 <= loc.hour <= 22):
        return []
    ev = u.get("eventos") or []
    hora = int(u.get("hora") if u.get("hora") is not None else 8)
    if loc.hour >= hora and f"dia|{hoy}" not in env:
        partes = []
        if u.get("pagos", True):
            for e in ev:
                if e.get("t") == "deuda" and e.get("f") == hoy:
                    partes.append(("deuda", f"Hoy vence la cuota de {e['n']}: {pesos(e['v'])}", link(e)))
                elif e.get("t") == "deuda" and e.get("f") == man:
                    partes.append(("deuda", f"Mañana vence la cuota de {e['n']}: {pesos(e['v'])}", link(e)))
        if u.get("subsc", True):
            for e in ev:
                if e.get("t") == "gasto" and e.get("f") == hoy:
                    partes.append(("gasto", f"Hoy se cobra {e['n']}: {pesos(e['v'])}", link(e)))
        if u.get("sueldo", True):
            for e in ev:
                if e.get("t") == "ingreso" and e.get("f") == hoy:
                    partes.append(("ingreso", f"Hoy te llega {e['n']} ({pesos(e['v'])}). Reparte la plata apenas llegue.", link(e)))
        if partes:
            hay_deuda = any(k == "deuda" for k, _, _ in partes)
            titulo = "Tienes un pago cerca" if hay_deuda else ("Hoy te llega tu sueldo" if all(k == "ingreso" for k, _, _ in partes) else "Pagos de hoy")
            if len(partes) > 1:
                titulo = f"{len(partes)} recordatorios para hoy"
            # al tocarlo se abre el primero (las deudas van primero) con el valor ya puesto
            out.append((f"dia|{hoy}", {"t": titulo, "b": "\n".join(t for _, t, _ in partes[:6]), "u": partes[0][2], "tag": "dia"}))
        else:
            out.append((f"dia|{hoy}", None))        # nada que avisar hoy: se marca para no revisar otra vez
    rhora = int(u.get("rutinaHora") or 20)
    if u.get("rutina") and loc.hour >= rhora and f"rut|{hoy}" not in env:
        if (u.get("ultimaTx") or "") < hoy:
            out.append((f"rut|{hoy}", {"t": "¿Gastaste algo hoy?", "b": "Toma 1 minuto: anota tus gastos de hoy para que tu presupuesto siga al día.", "u": "./?abrir=nuevo", "tag": "rutina"}))
        else:
            out.append((f"rut|{hoy}", None))
    # presupuesto: 80 % y "te pasaste", una vez por mes y categoría
    pr = u.get("presu") or {}
    ym = loc.strftime("%Y-%m")
    if u.get("presuOn", True) and pr.get("ym") == ym and 7 <= loc.hour <= 22:
        extra = {}
        for x in pend:
            g = item_gasto(x)
            if g and str(x.get("fecha") or hoy)[:7] == ym:
                extra[g[0]] = extra.get(g[0], 0) + g[1]
        for cat, c in (pr.get("cats") or {}).items():
            tope = int(c.get("tope") or 0)
            if tope <= 0:
                continue
            g = int(c.get("g") or 0) + extra.get(cat, 0)
            nom = c.get("n") or cat
            if g > tope and f"p100|{ym}|{cat}" not in env:
                env_k = [f"p100|{ym}|{cat}", f"p80|{ym}|{cat}"]
                out.append((env_k, {"t": f"Te pasaste en {nom}", "b": f"Llevas {pesos(g)} de {pesos(tope)} este mes ({pesos(g - tope)} de más).", "u": "./", "tag": "presu"}))
            elif g >= tope * 0.8 and g <= tope and f"p80|{ym}|{cat}" not in env:
                out.append(([f"p80|{ym}|{cat}"], {"t": f"Ya usaste el {round(g / tope * 100)} % de {nom}", "b": f"Te quedan {pesos(tope - g)} para {nom.lower()} este mes.", "u": "./", "tag": "presu"}))
    return out


def guardar_env(tok, uid, env, subs):
    campos = {"env": env, "subs": subs}
    mask = "&".join("updateMask.fieldPaths=" + k for k in campos)
    _req(f"{BASE}/avisos/{uid}?{mask}", {"fields": {k: _fs(v) for k, v in campos.items()}}, {"Authorization": "Bearer " + tok}, "PATCH")


def main():
    seco = "--seco" in sys.argv
    ahora = dt.datetime.now(dt.timezone.utc)
    if "--ahora" in sys.argv:
        ahora = dt.datetime.fromisoformat(sys.argv[sys.argv.index("--ahora") + 1])
    if seco:
        docs = json.load(open(sys.argv[sys.argv.index("--seco") + 1], encoding="utf-8"))
        for u in docs:
            for k, m in mensajes(u, ahora, u.get("_pend") or []):
                print(u.get("_uid", "?"), k, json.dumps(m, ensure_ascii=False) if m else "(nada que avisar)")
        return
    if not (os.environ.get("VAPID_PRIVATE") and os.environ.get("DEUDAS_ROBOT_PASS")):
        print("avisos_deudas: faltan los secretos VAPID_PRIVATE o DEUDAS_ROBOT_PASS; no se envía nada")
        return
    from pywebpush import webpush, WebPushException
    from py_vapid import Vapid
    vapid = Vapid.from_raw(os.environ["VAPID_PRIVATE"].encode())
    tok = entrar()
    docs = documentos(tok)
    enviados = 0
    for u in docs:
        pend = pendientes(tok, u.get("rk")) if u.get("on") and u.get("presu") else []
        msgs = mensajes(u, ahora, pend)
        if not msgs:
            continue
        env, subs = dict(u.get("env") or {}), dict(u.get("subs") or {})
        for k, m in msgs:
            for kk in (k if isinstance(k, list) else [k]):
                env[kk] = True
            if not m:
                continue
            for h, s in list(subs.items()):
                try:
                    webpush(subscription_info=json.loads(s), data=json.dumps(m, ensure_ascii=False),
                            vapid_private_key=vapid, vapid_claims={"sub": "https://cashbetapp.github.io"}, ttl=12 * 3600)
                    enviados += 1
                except WebPushException as ex:
                    code = getattr(ex.response, "status_code", None)
                    if code in (404, 410):           # el teléfono ya no acepta avisos: se borra esa suscripción
                        subs.pop(h, None)
                    else:
                        print("push falló", code)
                except Exception as ex:
                    print("push falló", type(ex).__name__)
        # se guardan solo los últimos 10 días
        lim = (ahora.astimezone(COL) - dt.timedelta(days=10)).strftime("%Y-%m-%d")
        env = {k: v for k, v in env.items() if k.split("|", 1)[1] >= lim}
        guardar_env(tok, u["_uid"], env, subs)
    print(f"avisos_deudas: {len(docs)} usuarios, {enviados} avisos enviados")


if __name__ == "__main__":
    main()
