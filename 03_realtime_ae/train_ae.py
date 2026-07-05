"""
train_ae.py — Entrena el AE con dataset_normal.csv y serializa los artifacts.

Anti-fuga: entrena SOLO con tráfico normal; el StandardScaler se ajusta SOLO con normal.
Fija el umbral tau sobre el error de reconstrucción de una partición de validación benigna.

Salidas: artifacts/{modelo.pt, scaler.pkl, umbral.json, meta.json}  (rutas en config).

MiniMax: implementa los TODO. La arquitectura y el score ya están en ae_model.py (no reimplementar).
"""
from __future__ import annotations
import json, pickle, sys
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader, TensorDataset

sys.path.append(str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402
from ae_model import build_model, reconstruction_error  # noqa: E402


def load_normal():
    """Carga dataset_normal.csv, aplica log1p a config.LOG_FEATURES, devuelve X (np.float32)."""
    import pandas as pd
    df = pd.read_csv(config.DATASET_NORMAL)
    X = df[config.FEATURE_COLS].astype(float)
    # log1p SOLO sobre las features marcadas (recorta colas largas)
    for c in config.LOG_FEATURES:
        if c in X.columns:
            v = X[c].clip(lower=0)
            X[c] = np.log1p(v)
    return X.values.astype(np.float32)


def fit_scaler(X):
    """Ajusta StandardScaler SOLO con normal. Devuelve (scaler, X_scaled)."""
    from sklearn.preprocessing import StandardScaler
    scaler = StandardScaler().fit(X)
    Xs = scaler.transform(X).astype(np.float32)
    return scaler, Xs


def train(X_scaled) -> tuple:
    """Entrena el AE (split train/val benigno). Devuelve (model, err_val_ben np.array)."""
    torch.manual_seed(config.SEED)
    np.random.seed(config.SEED)

    n = X_scaled.shape[0]
    idx = np.random.permutation(n)
    n_val = max(int(0.10 * n), 50)
    val_idx, tr_idx = idx[:n_val], idx[n_val:]

    X_tr = torch.tensor(X_scaled[tr_idx])
    X_va = torch.tensor(X_scaled[val_idx])

    model = build_model(X_scaled.shape[1])
    opt = torch.optim.Adam(model.parameters(), lr=config.LR)
    loss_fn = torch.nn.MSELoss()

    ds_tr = TensorDataset(X_tr)
    loader = DataLoader(ds_tr, batch_size=config.BATCH_SIZE, shuffle=True)

    best_val = float("inf")
    bad = 0
    best_state = None
    for epoch in range(1, config.EPOCHS + 1):
        model.train()
        for (xb,) in loader:
            opt.zero_grad()
            xhat = model(xb)
            loss = loss_fn(xhat, xb)
            loss.backward()
            opt.step()
        model.eval()
        with torch.no_grad():
            v = loss_fn(model(X_va), X_va).item()
        if v < best_val - 1e-6:
            best_val, bad = v, 0
            best_state = {k: t.detach().clone() for k, t in model.state_dict().items()}
        else:
            bad += 1
            if bad >= config.PATIENCE:
                print(f"[train] early stop @ epoch {epoch} (best val MSE={best_val:.6f})")
                break

    if best_state is not None:
        model.load_state_dict(best_state)

    err_val = reconstruction_error(model, X_va).detach().cpu().numpy()
    return model, err_val


def pick_threshold(err_val_ben: np.ndarray) -> dict:
    """Fija tau según config.THRESHOLD_METHOD sobre el error del val benigno."""
    method = config.THRESHOLD_METHOD
    if method == "P95":
        tau = float(np.percentile(err_val_ben, 95))
    elif method == "P99":
        tau = float(np.percentile(err_val_ben, 99))
    elif method == "mu+1sigma":
        tau = float(np.mean(err_val_ben) + 1.0 * np.std(err_val_ben))
    elif method == "mu+2sigma":
        tau = float(np.mean(err_val_ben) + 2.0 * np.std(err_val_ben))
    elif method == "mu+3sigma":
        tau = float(np.mean(err_val_ben) + 3.0 * np.std(err_val_ben))
    else:
        raise ValueError(f"THRESHOLD_METHOD desconocido: {method}")
    return {"metodo": method, "valor": tau, "features": config.FEATURE_COLS}


def main():
    config.ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    X = load_normal()
    scaler, Xs = fit_scaler(X)
    model, err_val = train(Xs)
    thr = pick_threshold(err_val)

    torch.save(model.state_dict(), config.MODEL_PATH)
    with open(config.SCALER_PATH, "wb") as f:
        pickle.dump(scaler, f)
    with open(config.THRESHOLD_PATH, "w") as f:
        json.dump(thr, f, indent=2)
    with open(config.META_PATH, "w") as f:
        json.dump({"latent_dim": config.LATENT_DIM, "epochs": config.EPOCHS,
                   "train_rows": int(len(X)), "seed": config.SEED,
                   "threshold": thr}, f, indent=2)
    print(f"[train] artifacts en {config.ARTIFACTS_DIR}")
    print(f"[train] umbral: {thr}")


if __name__ == "__main__":
    main()
