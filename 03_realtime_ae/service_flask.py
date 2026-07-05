"""
service_flask.py — Servicio HTTP que encapsula el AE (rol del ml-service del repo de referencia).

Endpoints (contrato en ARCHITECTURE §4):
  POST /predict   features de un flujo -> {anomaly, score, threshold, flow_id}
  GET  /stream    SSE: empuja cada evento al dashboard en vivo
  GET  /          sirve templates/dashboard.html
  GET  /health    {status, model_loaded}

Escribe cada veredicto en SQLite (tabla events) para el dashboard y el análisis post-hoc.

MiniMax: implementa los TODO. Carga los artifacts UNA vez al arrancar (no por request).
"""
from __future__ import annotations
import json, pickle, queue, sqlite3, sys, time
from pathlib import Path

import numpy as np
import torch
from flask import Flask, request, jsonify, Response, render_template

sys.path.append(str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402
from ae_model import build_model, reconstruction_error  # noqa: E402

app = Flask(__name__)

# Estado global cargado al arrancar (NO por request)
MODEL = None
SCALER = None
TAU = None
SUBSCRIBERS: list[queue.Queue] = []   # colas SSE, una por cliente del dashboard


def load_artifacts():
    """Carga MODEL, SCALER, TAU desde config.*_PATH. Activa WAL en SQLite (V2)."""
    global MODEL, SCALER, TAU
    with open(config.THRESHOLD_PATH) as f:
        TAU = float(json.load(f)["valor"])
    with open(config.SCALER_PATH, "rb") as f:
        SCALER = pickle.load(f)
    n_feat = len(config.FEATURE_COLS)
    MODEL = build_model(n_feat)
    MODEL.load_state_dict(torch.load(config.MODEL_PATH, map_location="cpu"))
    MODEL.eval()
    # WAL: escrituras/lecturas concurrentes sin bloqueo (capture_agent + service + poller)
    try:
        _c = sqlite3.connect(config.DB_PATH, timeout=2.0)
        _c.execute("PRAGMA journal_mode=WAL")
        # aplica el schema si la DB es nueva (defensa)
        from pathlib import Path as _P
        schema = (_P(config.ROOT) / "01_lab_dataset" / "db_schema.sql").read_text()
        _c.executescript(schema)
        _c.close()
        print("[service] SQLite en modo WAL; DB:", config.DB_PATH)
    except Exception as e:
        print(f"[service] WARN WAL/schema: {e}")


def featurize(features: dict) -> np.ndarray:
    """dict -> vector escalado en el orden de config.FEATURE_COLS.
    Aplica log1p a LOG_FEATURES, ordena por FEATURE_COLS y estandariza con el scaler.
    """
    # 1) copia y aplica log1p a las features marcadas (clip a >=0)
    out = {}
    for c in config.FEATURE_COLS:
        v = float(features.get(c, 0.0))
        if c in config.LOG_FEATURES and v >= 0:
            v = float(np.log1p(v))
        out[c] = v
    # 2) ordena por FEATURE_COLS y forma (1, d)
    arr = np.array([[out[c] for c in config.FEATURE_COLS]], dtype=np.float32)
    # 3) escalado
    return SCALER.transform(arr).astype(np.float32)


def write_event(ev: dict):
    """INSERT en tabla events (V2: incluye src_ip). Crea la tabla si no existe."""
    try:
        conn = sqlite3.connect(config.DB_PATH, timeout=2.0)
        # aseguramos la tabla por si arranca en máquina limpia
        conn.execute("""CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL, flow_id TEXT, score REAL, threshold REAL,
            anomaly INTEGER, attack_family TEXT, src_ip TEXT)""")
        conn.execute(
            "INSERT INTO events (ts, flow_id, score, threshold, anomaly, attack_family, src_ip) "
            "VALUES (?,?,?,?,?,?,?)",
            (ev.get("ts"), ev.get("flow_id"), ev.get("score"), ev.get("threshold"),
             ev.get("anomaly"), ev.get("attack_family"), ev.get("src_ip")),
        )
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[service] WARN write_event: {e}")


def publish(ev: dict):
    """Empuja el evento a todos los suscriptores SSE (no bloqueante)."""
    for q in list(SUBSCRIBERS):
        try:
            q.put_nowait(ev)
        except queue.Full:
            pass


@app.route("/predict", methods=["POST"])
def predict():
    body = request.get_json(silent=True) or {}
    feats = body.get("features") or {}
    x = featurize(feats)
    with torch.no_grad():
        score = float(reconstruction_error(MODEL, torch.tensor(x))[0])
    anomaly = score > TAU
    ev = {
        "ts": time.time(),
        "flow_id": body.get("flow_id"),
        "score": score,
        "threshold": TAU,
        "anomaly": int(anomaly),
        "attack_family": body.get("attack_family"),
        "src_ip": body.get("src_ip"),    # V2: atribución por cliente
        "pkts_per_s": feats.get("pkts_per_s"),   # IOT_merge: panel de throughput del dashboard
    }
    write_event(ev)
    publish(ev)
    return jsonify({"anomaly": bool(anomaly), "score": score, "threshold": TAU,
                    "flow_id": ev["flow_id"]})


@app.route("/stream")
def stream():
    """SSE: cada cliente recibe eventos en tiempo real."""
    def gen():
        q: queue.Queue = queue.Queue(maxsize=200)
        SUBSCRIBERS.append(q)
        try:
            while True:
                ev = q.get()
                yield f"data: {json.dumps(ev)}\n\n"
        finally:
            SUBSCRIBERS.remove(q)
    return Response(gen(), mimetype="text/event-stream")


@app.route("/metrics/by_client")
def metrics_by_client():
    """Conteo de eventos y anomalías agrupados por src_ip (V2: Fase 5)."""
    try:
        conn = sqlite3.connect(config.DB_PATH, timeout=2.0)
        rows = conn.execute(
            "SELECT COALESCE(src_ip,'?') AS src, "
            "       COUNT(*) AS n, SUM(anomaly) AS anom, AVG(score) AS avg_score "
            "FROM events GROUP BY src_ip ORDER BY n DESC"
        ).fetchall()
        conn.close()
        return jsonify({
            "by_src_ip": [
                {"src_ip": r[0], "events": int(r[1]),
                 "anomalies": int(r[2] or 0),
                 "anomaly_rate": float((r[2] or 0) / max(r[1], 1)),
                 "avg_score": float(r[3] or 0.0)}
                for r in rows
            ]
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/health")
def health():
    return jsonify({"status": "ok", "model_loaded": MODEL is not None})


@app.route("/")
def index():
    return render_template("dashboard.html", threshold=TAU)


if __name__ == "__main__":
    load_artifacts()
    print(f"[service] AE cargado. tau={TAU}. Escuchando en "
          f"http://{config.SERVICE_HOST}:{config.SERVICE_PORT}")
    # threaded=True para que SSE y /predict convivan.
    app.run(host=config.SERVICE_HOST, port=config.SERVICE_PORT, threaded=True)
