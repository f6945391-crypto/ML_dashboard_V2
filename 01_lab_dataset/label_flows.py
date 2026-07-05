"""
label_flows.py — Etiqueta los flujos cruzando su timestamp con las ventanas de ataque.

Ground truth por construcción: un flujo cae en 'ataque' si su [ts_start, ts_end] solapa una
ventana de attack_windows; hereda la familia. Si no solapa ninguna, es 'benign'.

MiniMax: implementa el TODO (una sola pasada SQL o en Python). Idempotente: re-ejecutable.
"""
from __future__ import annotations
import sqlite3, sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402


def label(conn: sqlite3.Connection) -> dict:
    """Asigna label/attack_family a cada fila de flows. Devuelve conteo por familia.
    Ground truth por construcción: un flujo cae en 'ataque' si su [ts_start, ts_end] solapa
    alguna ventana de attack_windows; hereda la familia de esa ventana. Si solapa varias,
    gana la primera (registrada antes). Si no solapa ninguna, label=0, family='benign'.

    Idempotente: se puede re-ejecutar sin romper nada (re-etiqueta todas las filas).
    """
    windows = conn.execute(
        "SELECT id, family, ts_start, ts_end FROM attack_windows ORDER BY ts_start ASC"
    ).fetchall()
    rows = conn.execute("SELECT flow_id, ts_start, ts_end FROM flows").fetchall()

    counts: dict[str, int] = {}
    updates = []
    for flow_id, f_t0, f_t1 in rows:
        fam = "benign"; lbl = 0
        for w_id, w_fam, w_t0, w_t1 in windows:
            if f_t0 <= w_t1 and f_t1 >= w_t0:        # solape
                fam = w_fam; lbl = 1; break
        counts[fam] = counts.get(fam, 0) + 1
        updates.append((lbl, fam, flow_id))

    conn.executemany(
        "UPDATE flows SET label=?, attack_family=? WHERE flow_id=?", updates
    )
    return counts


if __name__ == "__main__":
    conn = sqlite3.connect(config.DB_PATH)
    counts = label(conn)
    conn.commit(); conn.close()
    print("[label] flujos por familia:", counts)
    total = sum(counts.values()) if counts else 0
    print(f"[label] total={total}  ataque={total - counts.get('benign', 0) if counts else 0}")
