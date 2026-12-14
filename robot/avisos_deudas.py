"""CASH FINANZAS (web/deudas) - recordatorios push que llegan con la app cerrada.
La app guarda en Firestore avisos/{uid} (proyecto mis-deudas-416cd):
  subs {hash: suscripción JSON}, hora, pagos, subsc, sueldo, rutina, rutinaHora, ultimaTx, eventos [{f, t, n, v, c}]
Este robot corre cada 20 min (robot.yml) y, a la hora elegida (hora Colombia), envía:
  - cuotas de deudas: el día antes y el mismo día
  - suscripciones y pagos fijos con día: el mismo día
  - sueldo: el mismo día
  - rutina: si a la hora de la rutina no hay nada anotado hoy
Lo enviado queda en el mismo documento (campo env) para no repetir.
Secretos (solo en GitHub Actions): VAPID_PRIVATE (el mismo de CASHBET) y DEUDAS_ROBOT_PASS. Sin ellos no hace nada.
Prueba sin enviar: python avisos_deudas.py --seco avisos_prueba.json [--ahora 2026-12-15T08:05:00-05:00]"""
import json, os, sys, datetime as dt, urllib.request, urllib.error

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


def pesos(v):
    return "$ " + f"{int(round(v or 0)):,}".replace(",", ".")


def mensajes(u, ahora):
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
                    partes.append(("deuda", f"Hoy vence la cuota de {e['n']}: {pesos(e['v'])}"))
                elif e.get("t") == "deuda" and e.get("f") == man:
                    partes.append(("deuda", f"Mañana vence la cuota de {e['n']}: {pesos(e['v'])}"))
        if u.get("subsc", True):
            for e in ev:
                if e.get("t") == "gasto" and e.get("f") == hoy:
                    partes.append(("gasto", f"Hoy se cobra {e['n']}: {pesos(e['v'])}"))
        if u.get("sueldo", True):
            for e in ev:
                if e.get("t") == "ingreso" and e.get("f") == hoy:
                    partes.append(("ingreso", f"Hoy te llega {e['n']} ({pesos(e['v'])}). Reparte la plata apenas llegue."))
        if partes:
            hay_deuda = any(k == "deuda" for k, _ in partes)
            titulo = "Tienes un pago cerca" if hay_deuda else ("Hoy te llega tu sueldo" if all(k == "ingreso" for k, _ in partes) else "Pagos de hoy")
            if len(partes) > 1:
                titulo = f"{len(partes)} recordatorios para hoy"
            out.append((f"dia|{hoy}", {"t": titulo, "b": "\n".join(t for _, t in partes[:6]), "u": "./", "tag": "dia"}))
        else:
            out.append((f"dia|{hoy}", None))        # nada que avisar hoy: se marca para no revisar otra vez
    rhora = int(u.get("rutinaHora") or 20)
    if u.get("rutina") and loc.hour >= rhora and f"rut|{hoy}" not in env:
        if (u.get("ultimaTx") or "") < hoy:
            out.append((f"rut|{hoy}", {"t": "¿Gastaste algo hoy?", "b": "Toma 1 minuto: anota tus gastos de hoy para que tu presupuesto siga al día.", "u": "./", "tag": "rutina"}))
        else:
            out.append((f"rut|{hoy}", None))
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
            for k, m in mensajes(u, ahora):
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
        msgs = mensajes(u, ahora)
        if not msgs:
            continue
        env, subs = dict(u.get("env") or {}), dict(u.get("subs") or {})
        for k, m in msgs:
            env[k] = True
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
