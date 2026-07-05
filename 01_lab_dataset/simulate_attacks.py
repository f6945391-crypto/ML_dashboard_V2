"""
simulate_attacks.py — Lanza ataques CONTROLADOS contra el ESP32 y REGISTRA la ventana temporal.

Cada ataque escribe una fila en attack_windows (ts_start, ts_end, family, tool_cmd) que luego
label_flows.py usa como ground truth. Alcance fijado: synflood, httpflood, portscan (volumétricos,
fáciles, típicos de IoT). Slowloris/bruteforce quedan FUERA (baja señal).

ADVERTENCIA: solo contra tu propio ESP32 en red aislada de laboratorio. Intensidad limitada para
no reiniciar el nodo (ver ARCHITECTURE §7). Requiere: nmap, hping3, apache2-utils (ab); hping3 sudo.

MiniMax: implementa los TODO. Mantén intensidades MODERADAS (parámetros marcados abajo).
"""
from __future__ import annotations
import argparse, subprocess, sqlite3, time, sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402

TARGET      = config.ESP32_IP
ATTACKER_IP = "10.42.0.50"   # alias en wlo1; spoofing de la src_ip para que el cliente
                             # atacante sea distinguible del cliente normal (10.42.0.1)

# Comandos de ataque. Intensidad MODERADA a propósito (no tumbar el nodo antes de capturar).
# V2: spoofing de src_ip para que el agente capture dos src_ip distintas (Fase 5).
# httpflood: V2 final = -n 1500 -c 5 (aprendizaje: -c 20 saturó al ESP32, -c 5 sobrevive).
ATTACKS = {
    # SYN flood desde 10.42.0.50, -i u2000 = 1 paquete cada 2ms (~500 pps), NO --flood.
    "synflood":  ["sudo", "hping3", "-a", ATTACKER_IP, "-S", "-p", "80",
                  "-i", "u2000", "-c", "3000", TARGET],
    # HTTP GET flood: 1500 peticiones, 5 concurrentes (suave), -B para spoofing.
    "httpflood": ["ab", "-n", "1500", "-c", "5", "-B", ATTACKER_IP,
                  f"http://{TARGET}/info"],
    # Port scan TCP connect con spoofing de src_ip (-S) sobre wlo1.
    "portscan":  ["sudo", "nmap", "-S", ATTACKER_IP, "-e", config.CAPTURE_IFACE,
                  "-sT", "-Pn", "-p", "1-1024", TARGET],
}

DURATION_HINT_S = {"synflood": 15, "httpflood": 30, "portscan": 25}  # solo informativo


def record_window(conn, family: str, ts_start: float, ts_end: float, cmd: str) -> None:
    """INSERT en attack_windows. Asegura la tabla por defensa."""
    conn.execute(
        """CREATE TABLE IF NOT EXISTS attack_windows (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family TEXT NOT NULL, ts_start REAL NOT NULL, ts_end REAL NOT NULL,
            target_ip TEXT, tool_cmd TEXT)"""
    )
    conn.execute(
        "INSERT INTO attack_windows (family, ts_start, ts_end, target_ip, tool_cmd) "
        "VALUES (?,?,?,?,?)",
        (family, ts_start, ts_end, TARGET, cmd),
    )


def launch(family: str) -> None:
    """Ejecuta un ataque y registra su ventana [ts_start, ts_end]. Idempotente a nivel DB."""
    cmd_list = ATTACKS[family]
    cmd_str = " ".join(cmd_list)
    print(f"[attack:{family}] lanzando: {cmd_str}")
    ts_start = time.time()
    try:
        proc = subprocess.run(cmd_list, capture_output=True, timeout=600)
        rc = proc.returncode
    except subprocess.TimeoutExpired:
        rc = -1; print(f"[attack:{family}] timeout (sigue contando como ventana completada)")
    except Exception as e:
        rc = -2; print(f"[attack:{family}] excepción: {e}")
    ts_end = time.time()

    try:
        conn = sqlite3.connect(config.DB_PATH)
        record_window(conn, family, ts_start, ts_end, cmd_str)
        conn.commit(); conn.close()
    except Exception as e:
        print(f"[attack:{family}] WARN: no pude escribir attack_windows: {e}")

    print(f"[attack:{family}] ventana {ts_start:.3f}..{ts_end:.3f} "
          f"({ts_end-ts_start:.1f}s) rc={rc}")


def run_all(gap_s: float = 20.0) -> None:
    """Lanza los tres ataques en secuencia con un hueco de tráfico entre ellos.
    IMPORTANTE: dejar 'gap_s' de silencio entre ataques para separar ventanas y dar
    margen a que el ESP32 se recupere. Antes/después conviene tener tráfico NORMAL corriendo.
    """
    for fam in ["portscan", "httpflood", "synflood"]:   # de menos a más agresivo
        print(f"\n=== Lanzando {fam} (~{DURATION_HINT_S[fam]}s) ===")
        launch(fam)
        print(f"--- pausa {gap_s}s ---")
        time.sleep(gap_s)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--attack", choices=list(ATTACKS) + ["all"], default="all")
    ap.add_argument("--gap", type=float, default=20.0)
    args = ap.parse_args()
    if args.attack == "all":
        run_all(args.gap)
    else:
        launch(args.attack)
