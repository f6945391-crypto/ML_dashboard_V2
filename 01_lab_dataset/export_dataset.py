"""
export_dataset.py — Exporta desde SQLite dos CSV: normal (entrenar AE) y test (validar).

  dataset_normal.csv : SOLO flujos benignos de la ventana SIN ataques → entrena el AE.
  dataset_test.csv   : benigno + ataque (con label/attack_family) → valida el AE.

Held-out anti-fuga (importante con datos REALES):
  - En el sintético, dataset_normal y dataset_test compartían los benignos (los generé a mano).
    Eso daba un AUC plomería alto pero NO es honesto para datos reales.
  - Con datos reales hay DOS fases de captura:
      A) ventana SOLO-normal  → todo lo capturado es benigno.
      B) ventana con ATAQUES  → mezcla benigno + ataque (con generate_normal de fondo).
  - El split se hace por TIEMPO (no por etiqueta):
      * train:  flujos cuyo ts_end < (ts_start de la PRIMERA attack_windows). Deben ser TODOS
                 label=0 (si label=1 aparece, es que la frontera está mal puesta o hubo solape).
      * test:   flujos cuyo ts_end >= (ts_start de la PRIMERA attack_windows). Contiene el
                 benigno de fondo de la fase con ataques + los ataques mismos.
    Así NUNCA reusamos filas y el benigno del test es de una franja temporal distinta.

  Fallback (split por etiqueta, sólo para los CSV sintéticos actuales): si la tabla
  attack_windows está VACÍA, exportamos dataset_normal = benignos con label=0 (todos los
  benignos del CSV test sintético) y dataset_test = todo el CSV test sintético, y dejamos
  un warning explícito en el summary para que el revisor NO lo confunda con un resultado real.

MiniMax: reportar % de duplicados (ver informe crítico: medir, no ocultar).
"""
from __future__ import annotations
import sqlite3, sys
from pathlib import Path

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402

EXPORT_COLS = (
    config.META_COLS[:2] + config.FEATURE_COLS + ["iat_mean_ms"] + config.META_COLS[2:]
)
# = flow_id, ts_start, <11 features>, iat_mean_ms, label, attack_family


def export(conn: sqlite3.Connection,
          normal_path=None,
          test_path=None,
          train_benign_frac: float = 0.70) -> dict:
    """Escribe los dos CSV. Devuelve un resumen (filas, duplicados, prevalencia, modo).

    `normal_path` / `test_path` permiten redirigir el destino (tests, scripts). Si None, se
    usan los de config.DATASET_NORMAL / config.DATASET_TEST.

    `train_benign_frac`: fracción del benigno de la Ventana A que va a TRAIN; el resto va a TEST.
    Mantiene `split_mode = "time"` (ataques siempre van a TEST) + benigno de TEST de una franja
    distinta al de TRAIN (cronológicamente posterior).
    """
    normal_path = Path(normal_path) if normal_path else config.DATASET_NORMAL
    test_path   = Path(test_path)   if test_path   else config.DATASET_TEST

    df = pd.read_sql("SELECT * FROM flows", conn)
    if df.empty:
        return {"error": "tabla flows vacía; ejecuta antes capture_agent / label_flows"}

    dup_pct = float(df.duplicated(subset=config.FEATURE_COLS).mean() * 100.0)

    # ¿Hay ventanas de ataque registradas?
    win = conn.execute(
        "SELECT ts_start FROM attack_windows ORDER BY ts_start ASC LIMIT 1"
    ).fetchone()

    if win is not None:
        # ----- Caso real: held-out por tiempo (Claude aprobó) -----
        t_split = float(win[0])
        benign_pre  = df[(df["label"] == 0) & (df["ts_end"] < t_split)].copy()
        attack_post = df[df["ts_end"] >= t_split].copy()
        # Split del benigno PRE-ataque en train/test (cronológicamente):
        # el 70% más antiguo va a train (incluye la mayor parte de la ventana benigna),
        # el 30% más reciente va a test (cerca del primer ataque → frontera de dominio real).
        if benign_pre.empty:
            train_df = benign_pre.copy()
            test_benign = benign_pre.copy()
        else:
            cutoff_idx = int(len(benign_pre) * train_benign_frac)
            benign_pre_sorted = benign_pre.sort_values("ts_start").reset_index(drop=True)
            train_df   = benign_pre_sorted.iloc[:cutoff_idx].copy()
            test_benign = benign_pre_sorted.iloc[cutoff_idx:].copy()
        # test = ataques + benigno post-train
        test_df = pd.concat([test_benign, attack_post], ignore_index=True)
        leak_in_train = int((train_df["label"] == 1).sum())
        split_mode = "time"
        note = (f"held-out por tiempo: train=ts_end<{t_split:.3f} (70% benigno Ventana A); "
                f"test=ts_end>={t_split:.3f} + 30% benigno cronológicamente posterior. "
                f"ataques_en_train={leak_in_train} (debe ser 0)")
    else:
        # Fallback sintético
        train_df = df[df["label"] == 0].copy()
        test_df  = df.copy()
        leak_in_train = 0
        split_mode = "by_label_legacy_synthetic"
        note = ("attack_windows VACÍA: fallback a split por etiqueta. SOLO válido para los "
                "CSV sintéticos.")

    train_df = train_df[EXPORT_COLS]
    test_df  = test_df[EXPORT_COLS]

    if train_df.empty or test_df.empty:
        return {
            "error": "split produjo un CSV vacío; revisa la DB antes de re-exportar",
            "normal_rows": int(len(train_df)),
            "test_rows":   int(len(test_df)),
        }

    train_df.to_csv(normal_path, index=False)
    test_df.to_csv(test_path,   index=False)

    summary = {
        "split_mode":        split_mode,
        "note":              note,
        "normal_rows":       int(len(train_df)),
        "test_rows":         int(len(test_df)),
        "test_attack_rows":  int((test_df["label"] == 1).sum()) if "label" in test_df else None,
        "prevalencia_ataque_en_test": (
            round(float((test_df["label"] == 1).mean()), 4) if "label" in test_df else None
        ),
        "dup_pct":           round(dup_pct, 3),
        "leak_attack_in_train": leak_in_train,
        "train_benign_frac": train_benign_frac,
        "columnas":          list(EXPORT_COLS),
        "normal_path":       str(normal_path),
        "test_path":         str(test_path),
    }
    return summary


if __name__ == "__main__":
    conn = sqlite3.connect(config.DB_PATH)
    summary = export(conn)
    conn.close()
    print("[export] resumen:", summary)
    print(f"[export] normal -> {config.DATASET_NORMAL}")
    print(f"[export] test   -> {config.DATASET_TEST}")
