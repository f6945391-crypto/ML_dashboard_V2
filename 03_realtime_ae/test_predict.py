"""
test_predict.py — Verifica que el servicio /predict distinga una fila benigna de una fila de
ataque DEL DATASET_TEST.CSV REAL (no payloads hardcoded). Esto hace el test fiel al contrato:
mismas features que el AE vio / vería.

Uso: con `service_flask.py` corriendo en :8080, ejecuta:
    python test_predict.py
"""
from __future__ import annotations
import sys
from pathlib import Path

import pandas as pd
import requests

sys.path.append(str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402

URL = f"http://{config.SERVICE_HOST}:{config.SERVICE_PORT}"
TEST_CSV = config.DATASET_TEST


def pick_one(df: pd.DataFrame, **where) -> pd.Series:
    """Devuelve la primera fila que cumpla las condiciones; assertion si no hay."""
    sub = df.copy()
    for k, v in where.items():
        sub = sub[sub[k] == v]
    assert not sub.empty, f"sin filas que cumplan {where}"
    return sub.iloc[0]


def post(payload):
    r = requests.post(f"{URL}/predict", json=payload, timeout=5)
    r.raise_for_status()
    return r.json()


def main():
    df = pd.read_csv(TEST_CSV)
    assert {"label", "attack_family"}.issubset(df.columns), \
        "dataset_test.csv debe tener label y attack_family"

    benign_row  = pick_one(df, label=0,                      attack_family="benign")
    attack_row  = pick_one(df, label=1,                      attack_family="synflood")

    def payload_from_row(row, fam):
        feats = {c: float(row[c]) for c in config.FEATURE_COLS}
        return {"features": feats, "attack_family": fam, "flow_id": str(row["flow_id"])}

    print("[test_predict] filas leídas del CSV:")
    print(f"   benign_idx={benign_row.name}  attack_idx={attack_row.name}")
    print(f"   benign.score_objetivo_pkts/s = {benign_row['pkts_per_s']:.2f}")
    print(f"   synflood.score_objetivo_pkts/s = {attack_row['pkts_per_s']:.2f}")

    r_b = post(payload_from_row(benign_row, "benign"))
    r_a = post(payload_from_row(attack_row, "synflood"))

    ok_b = (r_b["anomaly"] is False)
    ok_a = (r_a["anomaly"] is True)
    print(f"[test_predict] benign  -> anomaly={r_b['anomaly']}  score={r_b['score']:.4f}  "
          f"threshold={r_b['threshold']:.4f}  {'OK' if ok_b else 'FAIL'}")
    print(f"[test_predict] synflood-> anomaly={r_a['anomaly']}  score={r_a['score']:.4f}  "
          f"threshold={r_a['threshold']:.4f}  {'OK' if ok_a else 'FAIL'}")

    if ok_b and ok_a:
        print("[OK] predict distingue normal vs ataque")
    else:
        print("[FAIL] predict NO distingue normal vs ataque")
        sys.exit(1)


if __name__ == "__main__":
    main()
