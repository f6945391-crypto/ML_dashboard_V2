"""
evaluate_ae.py — Valida el AE sobre dataset_test.csv (benigno+ataque) con ground truth.

Reporta las métricas del proyecto: AUC-ROC (principal), matriz de confusión al umbral, recall,
F2, MCC, FPR, y DETECCIÓN POR FAMILIA de ataque. Es la evidencia de "aplicabilidad" del informe.

MiniMax: implementa los TODO. Usa el umbral guardado por train_ae (no recalibrar sobre el test).
"""
from __future__ import annotations
import json, pickle, sys
from pathlib import Path

import numpy as np
import torch

sys.path.append(str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402
from ae_model import build_model, reconstruction_error  # noqa: E402


def load_artifacts():
    """Carga model, scaler, umbral."""
    with open(config.THRESHOLD_PATH) as f:
        thr = json.load(f)
    tau = float(thr["valor"])
    with open(config.SCALER_PATH, "rb") as f:
        scaler = pickle.load(f)
    # tamaño de entrada = número de features entrenadas
    n_feat = len(config.FEATURE_COLS)
    model = build_model(n_feat)
    model.load_state_dict(torch.load(config.MODEL_PATH, map_location="cpu"))
    model.eval()
    return model, scaler, tau, thr


def load_test():
    """Carga dataset_test.csv. Devuelve (X_scaled, y, familias)."""
    import pandas as pd
    df = pd.read_csv(config.DATASET_TEST)
    X = df[config.FEATURE_COLS].astype(float)
    # Mismo preproceso que en train_ae.load_normal
    for c in config.LOG_FEATURES:
        if c in X.columns:
            v = X[c].clip(lower=0)
            X[c] = np.log1p(v)
    y = df["label"].astype(int).to_numpy()
    fam = df.get("attack_family", pd.Series(["unknown"] * len(df))).astype(str).to_numpy()
    return df, X.values.astype(np.float32), y, fam


def _threshold_table(err: np.ndarray, y: np.ndarray) -> list[dict]:
    """Tabla de umbrales estilo Kaggle: P95/P99, μ±kσ, Q3±k·IQR, + cada uno con su TPR/FPR."""
    out = []
    base = err[y == 0]
    attack = err[y == 1]
    mu, sd = float(np.mean(base)), float(np.std(base))
    q1, q2, q3 = np.percentile(base, [25, 50, 75]).tolist()
    iqr = q3 - q1

    candidates = [
        ("P95",           float(np.percentile(base, 95))),
        ("P99",           float(np.percentile(base, 99))),
        ("mu+1sigma",     mu + 1.0 * sd),
        ("mu+2sigma",     mu + 2.0 * sd),
        ("mu+3sigma",     mu + 3.0 * sd),
        ("Q3+1.5IQR",     q3 + 1.5 * iqr),
        ("Q3+3IQR",       q3 + 3.0 * iqr),
    ]
    for name, tau in candidates:
        y_pred = (err > tau).astype(int)
        tn = int(((y == 0) & (y_pred == 0)).sum())
        fp = int(((y == 0) & (y_pred == 1)).sum())
        fn = int(((y == 1) & (y_pred == 0)).sum())
        tp = int(((y == 1) & (y_pred == 1)).sum())
        tpr = tp / max(tp + fn, 1)
        fpr = fp / max(fp + tn, 1)
        prec = tp / max(tp + fp, 1)
        out.append({"metodo": name, "tau": float(tau),
                    "TP": tp, "FP": fp, "FN": fn, "TN": tn,
                    "TPR": float(tpr), "FPR": float(fpr), "precision": float(prec)})
    return out


def _error_distribution(err: np.ndarray, y: np.ndarray, tau: float, n_bins: int = 40) -> dict:
    """Histogramas del error de reconstrucción normal vs ataque + línea del umbral."""
    base = err[y == 0].tolist()
    attack = err[y == 1].tolist()
    lo = float(min(err.min(), 0.0))
    hi = float(np.percentile(err, 99.5))
    bins = np.linspace(lo, hi, n_bins + 1).tolist()
    base_hist, _ = np.histogram(base, bins=bins)
    atk_hist, _  = np.histogram(attack, bins=bins)
    return {
        "bins_left": bins[:-1],
        "bins_right": bins[1:],
        "hist_normal":   [int(x) for x in base_hist],
        "hist_attack":   [int(x) for x in atk_hist],
        "tau_operativo": float(tau),
        "n_normal":  int(len(base)),
        "n_attack":  int(len(attack)),
    }


def evaluate():
    """Calcula métricas Kaggle + tabla por familia + histograma. Guarda evaluate_report.json."""
    from sklearn.metrics import (
        roc_auc_score, confusion_matrix, matthews_corrcoef, fbeta_score,
        precision_recall_fscore_support, average_precision_score, precision_recall_curve,
    )

    model, scaler, tau, thr_meta = load_artifacts()
    df, X, y, fam = load_test()
    Xs = scaler.transform(X).astype(np.float32)

    with torch.no_grad():
        err = reconstruction_error(model, torch.tensor(Xs)).numpy()

    prev = float((y == 1).mean())  # prevalencia de ataque en test

    # --- Métricas titulares (Kaggle-style) ---
    auc_roc = float(roc_auc_score(y, err)) if len(set(y.tolist())) > 1 else float("nan")
    auc_pr  = float(average_precision_score(y, err)) if len(set(y.tolist())) > 1 else float("nan")
    pr_baseline = prev                  # baseline = prevalencia (predictor aleatorio)
    pr_lift = (auc_pr / pr_baseline) if pr_baseline > 0 else float("nan")

    y_pred = (err > tau).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, y_pred, labels=[0, 1]).ravel()
    fpr_benign = fp / max(fp + tn, 1)
    tpr_attack = tp / max(tp + fn, 1)
    recall_macro = float(np.mean([tpr_attack, 1 - fpr_benign]))
    precision_macro = float(precision_recall_fscore_support(y, y_pred, average="macro", zero_division=0)[0])
    f2  = float(fbeta_score(y, y_pred, beta=2, zero_division=0))
    mcc = float(matthews_corrcoef(y, y_pred)) if len(set(y.tolist())) > 1 else float("nan")

    # --- Tabla por familia (con caveat: httpflood = 13 = ruido) ---
    fam_table = {}
    for f_name in sorted(set(fam.tolist())):
        mask = (fam == f_name)
        if not mask.any(): continue
        yi = y[mask]; pi = y_pred[mask]
        if (yi == 1).any():
            tp_i = int(((yi == 1) & (pi == 1)).sum()); fn_i = int(((yi == 1) & (pi == 0)).sum())
            recall_i = tp_i / max(tp_i + fn_i, 1)
        else:
            tp_i = fn_i = 0; recall_i = float("nan")
        fp_i = int(((yi == 0) & (pi == 1)).sum()); tn_i = int(((yi == 0) & (pi == 0)).sum())
        fpr_i = fp_i / max(fp_i + tn_i, 1)
        fam_table[f_name] = {
            "n": int(mask.sum()),
            "tp": tp_i, "fp": fp_i, "fn": fn_i, "tn": tn_i,
            "recall_or_fpr": float(recall_i) if f_name != "benign" else float(fpr_i),
            "note": ("ruido: muestra chica (n<30)" if (f_name != "benign" and mask.sum() < 30) else None),
        }

    # --- Tabla de umbrales (Kaggle-style grid) ---
    thr_table = _threshold_table(err, y)

    # --- Distribución del error normal vs ataque (histograma) ---
    err_dist = _error_distribution(err, y, tau, n_bins=40)

    # --- Curva PR (puntos para graficar) ---
    prec, rec, _ = precision_recall_curve(y, err)
    pr_curve = {
        "precision": [float(x) for x in prec],
        "recall":    [float(x) for x in rec],
    }

    report = {
        "dataset":       str(config.DATASET_TEST),
        "n_rows":        int(len(y)),
        "label_counts":  {int(k): int(v) for k, v in zip(*np.unique(y, return_counts=True))},
        "umbral_operativo": thr_meta,
        "prevalencia_ataque": prev,
        "metrics": {
            "auc_roc": auc_roc,
            "auc_pr":  auc_pr,
            "pr_baseline": pr_baseline,
            "pr_lift":  pr_lift,
            "fpr_benign": fpr_benign,
            "tpr_attack": tpr_attack,
            "recall_macro": recall_macro,
            "precision_macro": precision_macro,
            "f2": f2,
            "mcc": mcc,
            "n_benign_test": int((y == 0).sum()),   # tamaño de muestra del FPR (caveat)
        },
        "confusion": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        "by_family":  fam_table,
        "threshold_table": thr_table,
        "pr_curve":   pr_curve,
        "error_distribution": err_dist,
    }
    out_path = Path(config.ROOT) / "03_realtime_ae" / "evaluate_report.json"
    out_path.write_text(json.dumps(report, indent=2))

    # --- Consola ---
    print(f"[evaluate] AUC-ROC = {auc_roc:.4f}    (titular, invariante a prevalencia)")
    print(f"[evaluate] AUC-PR  = {auc_pr:.4f}    baseline={pr_baseline:.4f}  lift={pr_lift:.2f}x")
    print(f"[evaluate] FPR(benign, n={int((y==0).sum())}) = {fpr_benign:.4f}   TPR(attack) = {tpr_attack:.4f}")
    print(f"[evaluate] F2 = {f2:.4f}  MCC = {mcc:.4f}")
    print(f"[evaluate] umbral operativo = {tau:.6f} ({thr_meta['metodo']})")
    print(f"[evaluate] matriz de confusión @ τ: TN={tn} FP={fp} FN={fn} TP={tp}")
    print("[evaluate] Tabla por familia:")
    for fam_name, m in fam_table.items():
        metric_name = "FPR" if fam_name == "benign" else "recall"
        note = f"  ({m['note']})" if m["note"] else ""
        print(f"   - {fam_name:>10s}: n={m['n']:5d}  {metric_name}={m['recall_or_fpr']:.3f}{note}")
    print("[evaluate] Tabla de umbrales (Kaggle-style):")
    for r in thr_table:
        print(f"   - {r['metodo']:>10s}: τ={r['tau']:.4f}  TPR={r['TPR']:.3f}  FPR={r['FPR']:.3f}  P={r['precision']:.3f}")
    print(f"[evaluate] reporte JSON -> {out_path}")
    return report


if __name__ == "__main__":
    evaluate()
