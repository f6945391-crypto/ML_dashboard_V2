"""
generate_normal.py — Genera TRÁFICO NORMAL variado contra el ESP32 (clase benigna).

Objetivo: que el AE aprenda la VARIEDAD del comportamiento legítimo, no una única forma.
Mezcla cadencias, recursos y ráfagas. Correr ANTES y en paralelo a la captura en modo collect,
SIN ataques activos (esta ventana es 100% benigna).

MiniMax: implementa los TODO. No usar concurrencia agresiva (esto es tráfico normal, no flood).
"""
from __future__ import annotations
import argparse, subprocess, time, random, sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402

BASE = f"http://{config.ESP32_IP}"
RESOURCES = ["/info", "/status", "/wot", "/hello"]   # recursos del L6


def one_request(path: str) -> None:
    """Una petición legítima con curl. Toleramos fallos (el ESP32 puede reiniciarse)."""
    import subprocess
    url = BASE + path
    try:
        # curl sin proxy para la subred 10.42.0.x (ya exportado en no_proxy);
        # igualmente pasamos --noproxy por defensa.
        subprocess.run(
            ["curl", "-s", "-o", "/dev/null", "--noproxy", "10.42.0.0/24",
             "--max-time", "5", "--connect-timeout", "3", url],
            timeout=8, check=False,
        )
    except subprocess.TimeoutExpired:
        pass
    except Exception as e:
        print(f"[normal] warn: {e}")


def run(minutes: float) -> None:
    """Bucle de tráfico normal con patrón realista durante `minutes`.
    Patrón: la mayoría peticiones cada 1-5 s; a veces ráfaga corta (0.1-0.3 s);
    cada cierto tiempo, pausa larga (10-20 s) simulando inactividad.
    """
    import random, time
    end = time.time() + minutes * 60.0
    n = 0
    last_print = time.time()
    print(f"[normal] arrancando {minutes} min contra {BASE} (intervalo dominante 1-5 s)")
    while time.time() < end:
        path = random.choice(RESOURCES)
        one_request(path)
        n += 1
        # 15% ráfaga corta, 5% pausa larga, resto intervalo normal 1-5 s
        r = random.random()
        if   r < 0.05: sleep_s = random.uniform(10, 20)
        elif r < 0.20: sleep_s = random.uniform(0.1, 0.3)
        else:          sleep_s = random.uniform(1.0, 5.0)
        # respeta el tiempo total
        if time.time() + sleep_s > end: break
        time.sleep(sleep_s)
        if time.time() - last_print > 30:
            print(f"[normal] {n} requests hasta ahora, t={int((end-time.time())/60)} min restantes")
            last_print = time.time()
    print(f"[normal] fin: {n} requests en {minutes} min")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=30.0)
    args = ap.parse_args()
    print(f"[normal] generando tráfico benigno {args.minutes} min contra {BASE}")
    run(args.minutes)
