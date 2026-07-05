"""
make_synthetic_dataset.py — Genera dataset_normal.csv y dataset_test.csv sin ESP32 ni captura.

Diseña los flujos en el ORDEN y con los VALORES que el agregado produciría si esos paquetes
hubieran pasado por la misma FlowAggregator que pasamos en el Paso 2. El objetivo no es realismo
físico, sino un dataset separable para entrenar y validar el AE end-to-end (sin tocar hardware).

Convenciones:
  - benign       : paquete aislado o pequeños TCP de navegación, pkts_per_s << 5.
  - synflood     : 1 flujo con muchos SYN (in_pkts≈50, duración muy corta, pkts_per_s muy alto,
                   tcp_flags=0x02).
  - httpflood    : N flujos cortos (≈12) a dst_port=80, cada uno con algunos GET, duraciones
                   pequeñas, payloads ~600-1200 B.
  - portscan     : M flujos de 1 paquete a puertos dst crecientes (1..1024), in_pkts=1.

El dataset_sintético se marca como tal y se reemplaza por el real en el Paso 11.
"""
from __future__ import annotations
import math, random, hashlib, sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402

random.seed(42)
np.random.seed(42)

OUT_DIR    = Path(config.ROOT) / "01_lab_dataset"
NORMAL_CSV = config.DATASET_NORMAL
TEST_CSV   = config.DATASET_TEST

# Columnas a exportar (mismas que export_dataset.py)
EXPORT_COLS = (
    config.META_COLS[:2] + config.FEATURE_COLS + ["iat_mean_ms"] + config.META_COLS[2:]
)

VICTIM = "10.0.0.50"     # IP víctima "del ESP32" en este dataset sintético
ATTACKERS = [f"10.0.1.{i}" for i in range(1, 21)]


def make_flow_id(src_ip, src_port, dst_ip, dst_port, proto, ts_start):
    a = (src_ip, src_port); b = (dst_ip, dst_port)
    lo, hi = sorted([a, b])
    raw = f"{lo}-{hi}-{proto}-{ts_start:.6f}"
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def row_normal(i, n):
    """Flujo benigno: HTTP-ish, pocos paquetes, duración ~1-3 s."""
    src_ip   = random.choice(ATTACKERS)
    src_port = random.randint(40000, 65535)
    dst_port = 80
    proto    = 6
    in_pkts  = random.randint(2, 6)
    out_pkts = random.randint(2, 6)
    in_bytes  = sum(random.randint(60, 1500) for _ in range(in_pkts))
    out_bytes = sum(random.randint(60, 1500) for _ in range(out_pkts))
    duration_ms = random.uniform(800, 3000)
    duration_s  = duration_ms / 1000.0
    pkts_per_s  = (in_pkts + out_pkts) / max(duration_s, 1e-9)
    bytes_per_pkt = (in_bytes + out_bytes) / max(in_pkts + out_pkts, 1)
    iat_mean_ms = duration_ms / max(in_pkts + out_pkts - 1, 1)
    ts_start = 1_700_000_000.0 + i * 0.5
    return {
        "flow_id": make_flow_id(src_ip, src_port, VICTIM, dst_port, proto, ts_start),
        "ts_start": ts_start,
        "src_port": src_port, "dst_port": dst_port, "protocol": proto,
        "duration_ms": duration_ms,
        "in_bytes": in_bytes, "out_bytes": out_bytes,
        "in_pkts": in_pkts, "out_pkts": out_pkts,
        "tcp_flags": 0x18,
        "pkts_per_s": pkts_per_s, "bytes_per_pkt": bytes_per_pkt,
        "iat_mean_ms": iat_mean_ms,
        "label": 0, "attack_family": "benign",
    }


def row_synflood(i, n):
    """1 SYN-flood = muchos SYN del mismo atacante al puerto 80 en muy poco tiempo."""
    src_ip   = ATTACKERS[i % len(ATTACKERS)]
    src_port = random.randint(1024, 65535)
    dst_port = 80
    proto    = 6
    n_syns   = random.randint(40, 70)
    in_pkts  = 0
    out_pkts = n_syns                       # todos "out" desde el atacante
    # SYN puros sin payload -> 60 B
    in_bytes = 0
    out_bytes = n_syns * 60
    duration_ms = random.uniform(40, 200)   # ráfaga < 200 ms
    duration_s  = duration_ms / 1000.0
    pkts_per_s  = (in_pkts + out_pkts) / max(duration_s, 1e-9)
    bytes_per_pkt = (in_bytes + out_bytes) / max(in_pkts + out_pkts, 1)
    iat_mean_ms = duration_ms / max(out_pkts - 1, 1)
    ts_start = 1_700_100_000.0 + i * 0.3
    return {
        "flow_id": make_flow_id(src_ip, src_port, VICTIM, dst_port, proto, ts_start),
        "ts_start": ts_start,
        "src_port": src_port, "dst_port": dst_port, "protocol": proto,
        "duration_ms": duration_ms,
        "in_bytes": in_bytes, "out_bytes": out_bytes,
        "in_pkts": in_pkts, "out_pkts": out_pkts,
        "tcp_flags": 0x02,                  # SYN
        "pkts_per_s": pkts_per_s, "bytes_per_pkt": bytes_per_pkt,
        "iat_mean_ms": iat_mean_ms,
        "label": 1, "attack_family": "synflood",
    }


def row_httpflood(i, n):
    """HTTP flood: muchas conexiones cortas a /info desde el mismo atacante (paralelo)."""
    src_ip   = ATTACKERS[i % len(ATTACKERS)]
    src_port = random.randint(1024, 65535)
    dst_port = 80
    proto    = 6
    in_pkts  = random.randint(8, 20)
    out_pkts = random.randint(8, 20)
    in_bytes  = sum(random.randint(60, 1500) for _ in range(in_pkts))
    out_bytes = sum(random.randint(60, 1500) for _ in range(out_pkts))
    duration_ms = random.uniform(150, 600)
    duration_s  = duration_ms / 1000.0
    pkts_per_s  = (in_pkts + out_pkts) / max(duration_s, 1e-9)
    bytes_per_pkt = (in_bytes + out_bytes) / max(in_pkts + out_pkts, 1)
    iat_mean_ms = duration_ms / max(in_pkts + out_pkts - 1, 1)
    ts_start = 1_700_200_000.0 + i * 0.2
    return {
        "flow_id": make_flow_id(src_ip, src_port, VICTIM, dst_port, proto, ts_start),
        "ts_start": ts_start,
        "src_port": src_port, "dst_port": dst_port, "protocol": proto,
        "duration_ms": duration_ms,
        "in_bytes": in_bytes, "out_bytes": out_bytes,
        "in_pkts": in_pkts, "out_pkts": out_pkts,
        "tcp_flags": 0x18,
        "pkts_per_s": pkts_per_s, "bytes_per_pkt": bytes_per_pkt,
        "iat_mean_ms": iat_mean_ms,
        "label": 1, "attack_family": "httpflood",
    }


def row_portscan(i, n):
    """Port scan: 1 paquete SYN a un puerto dst diferente cada vez (in_pkts≈1)."""
    src_ip   = ATTACKERS[i % len(ATTACKERS)]
    src_port = random.randint(40000, 60000)
    dst_port = 1 + (i % 1024)
    proto    = 6
    in_pkts  = 0
    out_pkts = 1
    in_bytes = 0
    out_bytes = 60
    duration_ms = random.uniform(0.5, 4.0)
    duration_s  = duration_ms / 1000.0
    pkts_per_s  = (in_pkts + out_pkts) / max(duration_s, 1e-9)
    bytes_per_pkt = 60.0
    iat_mean_ms   = 0.0
    ts_start = 1_700_300_000.0 + i * 0.05
    return {
        "flow_id": make_flow_id(src_ip, src_port, VICTIM, dst_port, proto, ts_start),
        "ts_start": ts_start,
        "src_port": src_port, "dst_port": dst_port, "protocol": proto,
        "duration_ms": duration_ms,
        "in_bytes": in_bytes, "out_bytes": out_bytes,
        "in_pkts": in_pkts, "out_pkts": out_pkts,
        "tcp_flags": 0x02,
        "pkts_per_s": pkts_per_s, "bytes_per_pkt": bytes_per_pkt,
        "iat_mean_ms": iat_mean_ms,
        "label": 1, "attack_family": "portscan",
    }


def main():
    N_normal = 5000
    N_syn    = 500
    N_http   = 500
    N_scan   = 500
    rows = []
    print(f"[synth] generando {N_normal} benign + {N_syn} syn + {N_http} http + {N_scan} scan ...")
    for i in range(N_normal):
        rows.append(row_normal(i, N_normal))
    for i in range(N_syn):
        rows.append(row_synflood(i, N_syn))
    for i in range(N_http):
        rows.append(row_httpflood(i, N_http))
    for i in range(N_scan):
        rows.append(row_portscan(i, N_scan))

    df = pd.DataFrame(rows)
    # Reordenar exactamente EXPORT_COLS
    for c in EXPORT_COLS:
        if c not in df.columns:
            df[c] = 0
    df = df[EXPORT_COLS]
    # Mezclar
    df = df.sample(frac=1.0, random_state=42).reset_index(drop=True)

    normal_df = df[df.label == 0].copy()
    test_df   = df.copy()    # benigno + todo ataque

    normal_df.to_csv(NORMAL_CSV, index=False)
    test_df.to_csv(TEST_CSV, index=False)

    summary = {
        "normal_rows": int(len(normal_df)),
        "test_rows":   int(len(test_df)),
        "test_attack_rows": int(len(test_df[test_df.label == 1])),
        "prevalencia_ataque_en_test": round(len(test_df[test_df.label==1]) / len(test_df), 4),
        "columnas": list(EXPORT_COLS),
    }
    print("[synth] resumen:", summary)
    print(f"[synth] normal -> {NORMAL_CSV}")
    print(f"[synth] test   -> {TEST_CSV}")


if __name__ == "__main__":
    main()
