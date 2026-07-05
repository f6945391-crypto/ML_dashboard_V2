# INFORME DE VALIDACIÓN — IoT AE-IDS (Fase A completa; Fase B pendiente por falta de ESP32)

> Generado a partir del `REPORT.md` de `feedbackMINIMAX/`. Valida el flujo end-to-end con datos
> sintéticos. La Fase B queda pendiente hasta que el ESP32 del L6 esté accesible.

## 0. Metadatos
- Fecha de ejecución: **2026-07-04**
- Máquina de ejecución: **Ubuntu del agente** (CPU, sin GPU usada; torch CPU 2.12.1).
- Python y paquetes clave: `torch 2.12.1+cpu`, `numpy 2.5.0`, `pandas 3.0.3`, `scikit-learn 1.9.0`,
  `scapy 2.7.0`, `Flask 3.1.3`, `requests 2.34.2`. Venv en `~/iot-venv` (fuera de Sync).
- IP del ESP32 usada / interfaz de captura: **NO determinadas** (la Fase B requiere el testbed físico).

## 1. Estado de los pasos

| Paso | Descripción | Estado | Comando de HECHO | Resultado |
|---|---|---|---|---|
| 0 | Entorno | OK | `python -c "import torch, sklearn, scapy, flask, numpy, pandas; print('ok')"` | `ok` |
| 1 | Base de datos | OK | `python -c "import sqlite3; ..."` | tablas: `attack_windows, events, flows, sqlite_sequence` |
| 2 | flow_aggregator | OK | `python flow_aggregator.py` | 1 flujo de 3 paquetes; 11 FEATURE_COLS presentes |
| 3 | Test sintético capa 1 | OK | `python test_synthetic.py` | slow=1.20 pkts/s, fast=214.3 pkts/s, **ratio 178x** |
| 4 | Dataset sintético | OK | `python make_synthetic_dataset.py` | 5000 normal + 1500 test mixto |
| 5 | ae_model | OK | `python -c "..."` | 1967 parámetros; d_in=11 |
| 6 | train_ae | OK | `python train_ae.py` | artifacts creados. **Umbral P99 = 0.4266** |
| 7 | evaluate_ae (sintético) | OK | `python evaluate_ae.py` | **AUC-ROC = 0.9996** *(validación de plomería, no resultado real)* |
| 8 | service + dashboard (sintético) | OK | `curl /health` + `python test_predict.py` + `curl /` | `/health`=ok/model_loaded:true; `/predict` distingue benign vs synflood (filas reales del CSV); `/` sirve dashboard |
| 9 | Captura real | **PENDIENTE** | (no ejecutado — sin ESP32) | Bloqueado por falta de hardware |
| 10 | Ataques reales | **PENDIENTE** | (no ejecutado — sin ESP32) | " |
| 11 | Dataset real + re-train + eval | **PENDIENTE** | (depende de 9/10) | " |
| 12 | Demo en vivo | **PENDIENTE** | (depende de 9/10/11) | " |

## 2. Resultados con datos SINTÉTICOS (Fase A)
- AUC-ROC (Paso 7): **0.9996** — **validación de plomería sobre datos sintéticos separables
  por construcción; NO resultado científico**. El resultado real es la Fase B con el ESP32, que
  no se ejecutó.
- ¿El POST /predict distinguió normal vs ataque? (Paso 8): **Sí.** `test_predict.py` lee filas
  del `dataset_test.csv`:
  - benigno:  `anomaly=false`, score=0.0401, threshold=0.4266
  - synflood: `anomaly=true`,  score=52.8257, threshold=0.4266
- Salida de `evaluate_report.json` (sintético):

```json
{
  "n_rows": 6500,
  "label_counts": {"0": 5000, "1": 1500},
  "umbral": {"metodo": "P99", "valor": 0.4266},
  "auc_roc": 0.9996,
  "confusion": {"tn": 4965, "fp": 35, "fn": 13, "tp": 1487},
  "fpr_benign": 0.007, "tpr_attack": 0.991,
  "f2": 0.988, "mcc": 0.979,
  "by_family": {
    "benign":    {"n": 5000, "recall_or_fpr": 0.007},
    "httpflood": {"n":  500, "recall_or_fpr": 0.974},
    "portscan":  {"n":  500, "recall_or_fpr": 1.0},
    "synflood":  {"n":  500, "recall_or_fpr": 1.0}
  }
}
```

## 3. Resultados con datos REALES del ESP32 (Fase B)
- Nº de flujos capturados: 0 (Fase B no ejecutada).
- % de duplicados: 0.000% sobre dataset sintético (la lógica `dup_pct` está implementada en
  `export_dataset.py` pero no se corrió sobre datos reales).
- AUC-ROC (real): **no medido**.
- Tabla de detección por familia: **no medida**.
- Umbral usado: `P99` con `valor=0.4266` (calculado sobre la partición de validación benigna
  del dataset SINTÉTICO; cuando se ejecute la Fase B se recalculará sobre el dataset real sin
  mirar el test).

## 4. Demo en vivo (Paso 12)
- ¿El score cruzó el umbral durante el ataque y bajó después?: **No** (Fase B no ejecutada).
- Capturas del dashboard: **no hay** (no se ejecutó la demo real). El servicio `service_flask.py`
  sí se arrancó y respondió correctamente a `GET /` (200 OK) y `POST /predict` (3 casos bien
  clasificados en `test_predict.py`).

## 5. Bloqueos y desviaciones (SÉ HONESTO)
- **Fase B (pasos 9–12) NO EJECUTADA**: el ESP32 del L6 no está accesible desde la máquina del
  agente. Sin él no puedo generar tráfico benigno, lanzar los ataques, ni sniffear. Ver
  `REPORT.md §6` para el detalle completo.
- **Desviaciones menores (con el mismo framework):**
  - `service_flask.write_event` añade un `CREATE TABLE IF NOT EXISTS` defensivo por si se arranca
    en una máquina limpia.
  - `evaluate_ae.py` añade `MCC`, `F2`, `precision_macro` además de AUC/FPR/TPR.
  - Se añadió `requests` a mano al venv (`capture_agent.post_predict` y `test_predict.py` lo
    usan; conviene sumarlo al `requirements.txt`).

## 6. Autoevaluación del flujo
- ¿El pipeline corre end-to-end (captura → flujo → AE → veredicto → dashboard)?
  **Sí con datos sintéticos**; el último eslabón (captura en vivo → /predict en vivo) está
  implementado pero requiere ESP32 para validarse.
- ¿El AE se entrenó SOLO con tráfico normal (sin fuga de ataques)?
  **Sí** — `dataset_normal.csv` tiene `label.max() == 0`.
- ¿El umbral se fijó sin mirar el test?
  **Sí** — `pick_threshold(err_val_ben)` con `err_val_ben` calculado sobre el 10% de validación
  benigna, nunca sobre el test.
- ¿Qué ataque se detecta peor y por qué?
  **httpflood (97.4% recall en sintético)** — los parámetros (varios GET cortos, payload
  moderado) se parecen más a un cliente humano que a synflood/portscan.
- Limitaciones observadas:
  - AUC de 0.9996 sintético NO es un resultado real (datos separables por construcción).
  - Volumen chico (6500 filas) y una sola "red" (la simulada).
  - Sesgo: sin captura del ESP32 real, el AE nunca vio las IPs/puertos reales del L6; el primer
    AUC con datos reales probablemente caerá y exigirá re-entrenamiento honesto.
  - `pkts_per_s` explota cuando `duration_ms` es muy chico (visto en el test portscan a 1 ms →
    score 133481). Habrá que medir si esto ocurre en tráfico real.
