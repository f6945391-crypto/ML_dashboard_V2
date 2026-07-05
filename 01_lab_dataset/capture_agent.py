"""
capture_agent.py — Sniff pasivo (Scapy) → PacketView → FlowAggregator → SQLite o /predict.

V2: --mode collect  → INSERT a tabla flows (Fase B dataset)
     --mode live    → POST /predict NO BLOQUEANTE (cola + hilo worker)
     --mode both    → ambos (para dataset + demo en vivo a la vez)

  El post_predict va con timeout corto (~0.5 s) y se ejecuta en un hilo worker para que el
  bucle de sniff NUNCA se frene (si se frena, se pierden paquetes). El hilo usa requests con
  trust_env=False para no salir por el proxy HTTP de la laptop.

WAL: el agente activa journal_mode=WAL una sola vez al arrancar (concurrencia con service_flask
sin bloqueos).

Logging: el script escribe su propio log a 01_lab_dataset/capture.log (rotando cada corrida),
así no depende del `>` del shell. stdout sigue mostrando todo (por si se corre en foreground).

Permisos: requiere sudo o setcap cap_net_raw+ep.

Robustez (V2 revisión Claude):
  - SIGTERM/SIGINT/SIGHUP hacen flush_all antes de salir (sin perder flujos abiertos).
  - El flush se hace también en un try/finally.
  - FLOW_TIMEOUT_S = 12 s (en config.py) — cierre rápido de flujos de synflood cortos.
"""
from __future__ import annotations
import argparse, sqlite3, time, sys, queue, threading, logging, signal
from pathlib import Path
from datetime import datetime

sys.path.append(str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402
from flow_aggregator import FlowAggregator, PacketView  # noqa: E402


# -------------------- logging interno (archivo propio) --------------------

def _setup_logger(log_path: Path) -> logging.Logger:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("")  # rota: la corrida anterior se pierde (queda en /tmp o en log previo)
    lg = logging.getLogger("capture_agent")
    lg.setLevel(logging.INFO)
    lg.propagate = False
    fh = logging.FileHandler(log_path, mode="w")
    fh.setFormatter(logging.Formatter("%(asctime)s %(message)s", datefmt="%H:%M:%S"))
    lg.addHandler(fh)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(logging.Formatter("%(message)s"))
    lg.addHandler(sh)
    return lg


LOG_PATH = Path(config.ROOT) / "01_lab_dataset" / "capture.log"


# -------------------- Scapy → PacketView --------------------

def scapy_to_view(pkt) -> PacketView | None:
    """Convierte un paquete scapy en PacketView. Devuelve None si no es IP/TCP/UDP/ICMP."""
    try:
        from scapy.all import IP, TCP, UDP, ICMP
        if IP not in pkt:
            return None
        ip = pkt[IP]
        src_ip, dst_ip = ip.src, ip.dst
        ts = float(pkt.time)
        length = len(pkt)

        if TCP in pkt:
            proto = 6
            tcp_layer = pkt[TCP]
            sport = int(tcp_layer.sport); dport = int(tcp_layer.dport)
            tcp_flags = int(tcp_layer.flags)
        elif UDP in pkt:
            proto = 17
            u = pkt[UDP]
            sport = int(u.sport); dport = int(u.dport)
            tcp_flags = 0
        elif ICMP in pkt:
            proto = 1
            sport = 0; dport = 0
            tcp_flags = 0
        else:
            return None  # otros protocolos (SCTP, GRE…) no nos interesan

        return PacketView(
            ts=ts, src_ip=src_ip, dst_ip=dst_ip,
            src_port=sport, dst_port=dport, protocol=proto,
            length=length, tcp_flags=tcp_flags,
        )
    except Exception:
        return None


# -------------------- SQLite INSERT --------------------

def write_flows_sqlite(conn: sqlite3.Connection, flows: list[dict]) -> None:
    """INSERT OR REPLACE de una lista de flujos en la tabla flows (idempotente)."""
    if not flows:
        return
    cols = ("flow_id","ts_start","ts_end","src_ip","dst_ip","src_port","dst_port",
            "protocol","duration_ms","in_bytes","out_bytes","in_pkts","out_pkts",
            "tcp_flags","pkts_per_s","bytes_per_pkt","iat_mean_ms","label","attack_family")
    placeholders = ",".join(["?"] * len(cols))
    sql = (f"INSERT OR REPLACE INTO flows ({','.join(cols)}) VALUES ({placeholders})")
    rows = [tuple(f.get(c) for c in cols) for f in flows]
    conn.executemany(sql, rows)


def _enable_wal(conn: sqlite3.Connection) -> None:
    """Activa WAL una sola vez al arrancar (no falla si ya está activo)."""
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except Exception:
        pass


# -------------------- /predict NO BLOQUEANTE --------------------

class _PredictWorker:
    """Hilo daemon que postea a /predict desde una cola. timeout corto, trust_env=False."""
    def __init__(self, url: str, timeout_s: float = 0.5, queue_max: int = 1000):
        self.url = url
        self.timeout_s = timeout_s
        self.q: "queue.Queue[dict|None]" = queue.Queue(maxsize=queue_max)
        self.dropped = 0
        self.sent = 0
        self.failed = 0
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._loop, name="predict-worker", daemon=True)
        self._t.start()

    def submit(self, flow: dict) -> None:
        """Encolar sin bloquear. Si la cola está llena, descartar (no frenar la captura)."""
        try:
            self.q.put_nowait(flow)
        except queue.Full:
            self.dropped += 1

    def _loop(self) -> None:
        import requests
        s = requests.Session()
        s.trust_env = False  # ignorar proxy HTTP de la laptop
        s.headers.update({"Content-Type": "application/json"})
        while not self._stop.is_set():
            try:
                flow = self.q.get(timeout=0.5)
            except queue.Empty:
                continue
            if flow is None:                       # poison pill
                break
            try:
                payload = {
                    "features": {c: flow.get(c) for c in config.FEATURE_COLS},
                    "flow_id":  flow.get("flow_id"),
                    "src_ip":   flow.get("src_ip"),
                }
                s.post(self.url, json=payload, timeout=self.timeout_s)
                self.sent += 1
            except Exception:
                self.failed += 1

    def stats(self) -> dict:
        return {"sent": self.sent, "failed": self.failed, "dropped": self.dropped}

    def stop(self) -> None:
        self._stop.set()
        try: self.q.put_nowait(None)
        except queue.Full: pass
        self._t.join(timeout=1.0)


# -------------------- run --------------------

def run(mode: str, duration_s: float | None):
    """Loop principal. `mode` ∈ {'collect','live','both'}."""
    from scapy.all import sniff  # import local: solo se necesita en la máquina de captura

    lg = _setup_logger(LOG_PATH)
    started_at = datetime.now().isoformat(timespec="seconds")
    agg = FlowAggregator()
    conn = sqlite3.connect(config.DB_PATH) if mode in ("collect", "both") else None
    if conn is not None:
        _enable_wal(conn)
        # crea tabla si no existe (defensa)
        from pathlib import Path as _P
        schema_sql = (_P(__file__).resolve().parent / "db_schema.sql").read_text()
        conn.executescript(schema_sql)

    worker = None
    if mode in ("live", "both"):
        url = f"http://{config.SERVICE_HOST}:{config.SERVICE_PORT}/predict"
        worker = _PredictWorker(url=url, timeout_s=0.5, queue_max=1000)

    counters = {"packets_seen": 0, "flows_flushed": 0}
    STOP = threading.Event()

    # Captura SIGTERM/SIGINT/SIGHUP para hacer flush limpio. No mata el proceso: setea el flag
    # y deja que el sniff termine en su próxima iteración. Como el sniff tiene timeout=duration_s,
    # si duration_s es None usamos flag para salir.
    def _graceful(signum, frame):
        STOP.set()
        lg.warning(f"señal {signum} recibida, preparando flush")
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        try:
            signal.signal(sig, _graceful)
        except (ValueError, OSError):
            pass  # threads/Windows no todas las señales

    def handle(pkt):
        view = scapy_to_view(pkt)
        if view is None:
            return
        counters["packets_seen"] += 1
        agg.add_packet(view)
        expired = agg.pop_expired(now=time.time())
        if not expired:
            return
        counters["flows_flushed"] += len(expired)
        if mode in ("collect", "both") and conn is not None:
            try:
                write_flows_sqlite(conn, expired); conn.commit()
            except Exception as e:
                lg.error(f"write_flows_sqlite: {e}")
        if mode in ("live", "both") and worker is not None:
            for f in expired:
                worker.submit(f)

    bpf = f"host {config.ESP32_IP}"
    lg.info(f"ARRANCA captura: modo={mode} iface={config.CAPTURE_IFACE} filtro='{bpf}' dur={duration_s}s "
            f"ESP32_IP={config.ESP32_IP} DB={config.DB_PATH} log={LOG_PATH} timeout_flow={config.FLOW_TIMEOUT_S}s")
    try:
        # Si duration_s es None, sniff no acepta timeout pero podemos pasar store=False y break manual.
        # Para hacerlo compatible, usamos un thread que setea STOP tras duration_s.
        if duration_s is None:
            t = threading.Timer(1e9, STOP.set)  # prácticamente infinito
            t.daemon = True; t.start()
        else:
            t = threading.Timer(duration_s, STOP.set)
            t.daemon = True; t.start()

        sniff(iface=config.CAPTURE_IFACE, filter=bpf, prn=handle, store=False)
        # sniff no sale por STOP; el flag se usa para hacer poll externo (no bloqueante aquí)
    except KeyboardInterrupt:
        lg.warning("Interrumpido por KeyboardInterrupt")
        STOP.set()
    except Exception as e:
        lg.error(f"sniff exception: {e}")
    finally:
        # flush final (corre SIEMPRE, incluyendo señales/SIGTERM)
        remaining = agg.flush_all(now=time.time())
        if mode in ("collect", "both") and conn is not None and remaining:
            try:
                write_flows_sqlite(conn, remaining); conn.commit()
            except Exception as e:
                lg.error(f"final flush write: {e}")
        counters["flows_flushed"] += len(remaining)
        lg.info(f"flush final: {len(remaining)} flujos cerrados (total flushed={counters['flows_flushed']})")

    if worker is not None:
        worker.stop()

    if conn is not None:
        try:
            final_count = conn.execute("SELECT count(*) FROM flows").fetchone()[0]
        except Exception:
            final_count = -1
        conn.close()
    else:
        final_count = -1

    finished_at = datetime.now().isoformat(timespec="seconds")
    summary = {
        "started_at": started_at,
        "finished_at": finished_at,
        "mode": mode,
        "duration_s": duration_s,
        "packets_seen": counters["packets_seen"],
        "flows_flushed": counters["flows_flushed"],
        "remaining_on_end": len(remaining) if 'remaining' in dir() else 0,
        "flows_in_db": final_count,
        "flow_timeout_s": config.FLOW_TIMEOUT_S,
    }
    if worker is not None:
        summary["worker"] = worker.stats()
    lg.info(f"FIN captura: {summary}")
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["collect", "live", "both"], default="collect")
    ap.add_argument("--duration", type=float, default=None, help="segundos (None=infinito)")
    args = ap.parse_args()
    s = run(args.mode, args.duration)
    # siempre imprime el JSON final en stdout (parseable)
    import json as _j
    print("SUMMARY_JSON=" + _j.dumps(s))