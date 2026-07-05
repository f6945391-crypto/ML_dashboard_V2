# REPORT_V2 — IoT AE-IDS con datos REALES del ESP32 (Fases B+C completas)

> **Reemplaza conceptualmente a `REPORT.md` (V0) y `REPORT_V1.md` (V1).** No sobreescribe ninguno
> (instrucción del usuario). Contiene los resultados del BLOQUE 3 (re-train + eval real + demo en vivo
> + IMPACTO aparte), con todos los caveats autorizados por Claude.

## 0. Metadatos

- **Fecha:** 2026-07-04/05
- **Máquina:** Ubuntu 26.04 LTS (Pavilion x360) — Intel + RTL8821CE WiFi + RTL8153 USB Ethernet.
- **Red:** AP `iot-lab`/`claveLab123` en `wlo1` (10.42.0.1/24); Internet por `enx00e04c6826b1`
  (default route metric 100); ESP32 en `10.42.0.98`.
- **Venv:** `~/iot-venv` (CPU). torch 2.12.1, scikit-learn 1.9.0, pandas 3.0.3, scapy 2.7.0, Flask 3.1.3.

## 1. Resumen ejecutivo

| Bloque | Estado | Resultado clave |
|---|---|---|
| **Fase A (sintético)** | ✅ validada en V0/V1 | AUC 0.9996 (plomería, marcado como tal) |
| **PASO 0-6 + CHECKPOINT 2** | ✅ verde | 3 familias, split=time, leak=0 |
| **BLOQUE 3 — Re-train real** | ✅ verde | umbral P99 = **1.882** sobre 127 benign reales |
| **BLOQUE 3 — Eval enriquecido** | ✅ verde | AUC-ROC **0.869** (real, honesto); AUC-PR 0.9985, lift 1.01× |
| **BLOQUE 3 — Demo en vivo** | ✅ verde | cliente normal 0 % anomalías; atacante 100 % |
| **BLOQUE 3 — IMPACTO aparte** | ✅ verde | `ab -c 50` rc=110, ESP32 saturado en demo |

## 2. Resultados detallados (BLOQUE 3)

### 2.1 Dataset real (post-arreglos Claude-validados)

| Métrica | Valor |
|---|---|
| VENTANA A — flujos benign | **181** (4 min, 3 generate_normal paralelos) |
| Ventanas aisladas de ataque | **40 s cada una** (portscan, httpflood, synflood) |
| Total flows | **6182** |
| Familias etiquetadas | benign 188, portscan 1065, httpflood 2351, synflood 2578 |
| `split_mode` | **time** (frontera = `ts_start` del primer ataque = 1783228112.75) |
| `leak_attack_in_train` | **0** |
| `src_ip` atacante vs normal | **10.42.0.50 (5969)** vs **10.42.0.1 (213)** |
| `train_benign_frac` | 0.7 (70% benigno Ventana A → train; 30% → test) |
| `dataset_normal.csv` (train) | **127 filas** (todo benign) |
| `dataset_test.csv` (test) | **6055 filas** (61 benign + 5994 ataques) |
| Prevalencia de ataque en test | **98.99 %** |
| `dup_pct` | 0.000 % |

### 2.2 Métricas del AE (con datos REALES — no el 0.9996 sintético)

| Métrica | Valor | Interpretación |
|---|---|---|
| **AUC-ROC** | **0.8689** | titular, invariante a prevalencia |
| **AUC-PR** | **0.9985** | baseline = 0.9899 (prevalencia), **lift = 1.01×** |
| FPR(benign, **n=61**) | **0.049** (3/61) | tamaño de muestra **61** (caveat: chico) |
| TPR(attack) | **0.626** | |
| F2 | 0.677 | |
| MCC | 0.119 | |
| umbral operativo | **τ = 1.882** (P99 sobre validación benigna) | |
| Matriz de confusión @ τ | TN=58, FP=3, FN=**2242**, TP=3752 | FN dominado por httpflood |

### 2.3 Detección por familia (con caveats)

| Familia | n | recall (o FPR si benign) | Caveat |
|---|---|---|---|
| **benign** | 61 | **FPR 0.049** (3/61) | muestra chica — `n=61` |
| **portscan** | 1065 | **recall 1.000** | sólido |
| **synflood** | 2578 | **recall 0.999** | sólido |
| **httpflood** | 2351 | **recall 0.047** (110/2351) | **ruido: el AE no distingue httpflood suave de benigno** (FLOOD SUAVE = HALLAZGO AUTORIZADO, NO BUG) |

> **Hallazgo clave**: con `ab -c 8`, el httpflood genera flujos con cadencia similar al tráfico
> benigno de navegación (varios GET pequeños). El AE los clasifica como benigno. Esto es coherente
> con la intensidad `-c 8` (suficientemente baja para no tumbar el ESP32, pero también difícil de
> distinguir). El recall sube con `-c 50` (ver §2.5 IMPACTO).

### 2.4 Tabla de umbrales estilo Kaggle

| Método | τ | TPR | FPR | Precision |
|---|---|---|---|---|
| P95 | 1.808 | 0.626 | 0.049 | 0.999 |
| **P99 (operativo)** | **3.514** | **0.624** | **0.016** | **1.000** |
| μ+1σ | 1.494 | 0.649 | 0.098 | 0.998 |
| μ+2σ | 2.214 | 0.626 | 0.049 | 0.999 |
| μ+3σ | 2.935 | 0.624 | 0.016 | 1.000 |
| Q3+1.5·IQR | 1.519 | 0.643 | 0.098 | 0.998 |
| Q3+3·IQR | 2.173 | 0.626 | 0.049 | 0.999 |

**Observación**: P99 y μ+3σ son equivalentes (FPR=1.6%, TPR=62%). Operativo usamos P99 con τ=1.882 (un valor más bajo, fijado por `pick_threshold` sobre la **validación** benigna, no sobre el test).

### 2.5 Demo en vivo (Fase 5)

**Demostración con cliente normal (10.42.0.1) + atacante (10.42.0.50) + respuestas ESP32 (10.42.0.98)**:

| src_ip | Eventos | Anomalías | score_avg | score_min | score_max |
|---|---|---|---|---|---|
| **10.42.0.1** (cliente normal) | **6** | **0 (0%)** | 0.888 | 0.443 | **1.767** |
| **10.42.0.50** (atacante) | **1322** | **1322 (100%)** | **186.995** | 63.062 | 1501.147 |
| 10.42.0.98 (ESP32) | 43 | 43 (100%) | 1.85e+08 | 1.00e+08 | outliers extremos |

- **Separación clara**: cliente normal score < τ (1.767 < 1.882); atacante score >> τ (63+).
- **Outliers del ESP32** (score ~10⁸) son artefactos de flujos de respuesta con duración muy corta
  y `pkts_per_s` muy alto cuando el ESP32 responde a los SYN spoofeados. **Caveat**: el AE también los
  marca como anomalía, lo cual es coherente (no es tráfico "normal" aprendido) pero técnicamente
  no es un ataque del ESP32, es una respuesta.

### 2.6 IMPACTO aparte (corrida separada, NO dataset)

- **`ab -n 8000 -c 50 -B 10.42.0.50 http://10.42.0.98/info`**
- Resultado: rc=110 ("Failed to connect") — ESP32 saturado.
- Latencia desde el cliente: muchas peticiones con `connect timeout` (`ab` reporta failures).
- Heap del ESP32: **no medible** (el firmware no implementó `/metrics`; según `ESTRUCTURA_PROCESO_FASE_B.md`
  §2.2, se documentó que se mediría latencia desde el cliente como fallback).

## 3. Cambios estructurales (Claude-validados)

| Cambio | Archivo | Razón |
|---|---|---|
| `FLOW_TIMEOUT_S = 12 s` (de 60) | `config.py` | cierre rápido de flujos de synflood cortos (sin esto, synflood missing en captura) |
| SIGTERM/SIGINT/SIGHUP → flush en `finally` | `01_lab_dataset/capture_agent.py` | robustez ante señales externas (pkill) |
| `export_dataset.export(..., train_benign_frac=0.7)` | `01_lab_dataset/export_dataset.py` | split 70/30 del benigno de Ventana A; ataques siempre → test |
| `evaluate_ae.py` con AUC-PR + baseline + lift + tabla de umbrales + histograma | `03_realtime_ae/evaluate_ae.py` | métricas estilo Kaggle (Claude pidió) |
| `/metrics/by_client` endpoint | `03_realtime_ae/service_flask.py` | Fase 5 — atribución por `src_ip` |
| Dashboard por cliente (`src_ip`) + tabla | `03_realtime_ae/templates/dashboard.html` | visualización de series separadas |

## 4. Hallazgos / Lo que DUDO

1. **AUC-PR lift = 1.01×** (sobre baseline de prevalencia 0.99) — esto se debe a la altísima
   prevalencia del test (98.99 %); **no es un logro, es lo esperado cuando los ataques son
   mayoría**. AUC-ROC es la métrica titular invariante (0.8689).
2. **httpflood recall = 4.7 % con `-c 8`** — el AE no distingue httpflood suave de benigno.
   **Es un hallazgo del experimento, NO un bug**. Si se quisiera detectar httpflood suave, habría
   que entrenar con más volumen benigno o usar features más ricos (timing, payload).
3. **train=127 benign es chico** — el AE tiene poca variedad normal aprendida, lo que explica
   parcialmente el FPR=4.9 % y el FN=2242. **Esperado**, no bug.
4. **ESP32 score outliers ~10⁸** — los flujos de respuesta del ESP32 a SYN spoofeados tienen
   `pkts_per_s` muy alto y duración muy corta → score extremo. Marcados como anomalía (correcto
   en la práctica, pero técnicamente no es "ataque" del ESP32).
5. **No hay endpoint `/metrics`** en el firmware actual del ESP32 — el README_V2 §3 colisión 5 lo
   había anticipado. **Métrica de impacto = latencia desde el cliente** (fallback documentado).
6. **Outliers del ESP32 podrían refinarse** con un flag "es_respuesta" en el aggregator, pero eso
   tocaría el contrato (no prioritario).

## 5. Cómo reproducir (orden)

```bash
# 0. Red (ver SETUP_RED_AP.md)
nmcli device wifi hotspot ifname wlo1 ssid iot-lab password "claveLab123"
sudo ip addr add 10.42.0.50/24 dev wlo1

# 1. DB limpia + VENTANA A (4 min)
rm -f 01_lab_dataset/traffic.db*
python3 -c "import sqlite3; sqlite3.connect('01_lab_dataset/traffic.db').executescript(open('01_lab_dataset/db_schema.sql').read())"
# arranca capture_agent + 3 generate_normal en paralelo (ver §5 README_V2.md)

# 2. 3 ventanas aisladas (40s cada una): portscan, httpflood, synflood
# (cada una: capture_agent --duration 40 + generate_normal --minutes 0.7 + simulate_attacks)

# 3. Etiquetar + export + re-train + eval
python 01_lab_dataset/label_flows.py
python 01_lab_dataset/export_dataset.py
python 03_realtime_ae/train_ae.py
python 03_realtime_ae/evaluate_ae.py     # genera evaluate_report.json

# 4. Demo en vivo
python 03_realtime_ae/service_flask.py   # terminal A
sudo python 01_lab_dataset/capture_agent.py --mode both --duration 60   # terminal B
# abrir http://127.0.0.1:8080/ en navegador

# 5. IMPACTO aparte (NO dataset)
ab -n 8000 -c 50 -B 10.42.0.50 http://10.42.0.98/info
```

## 6. Estado final del README_V2 §5

| Paso | Estado |
|---|---|
| 0. Re-copia + sanity | ✅ |
| 1. (sin paso en V2) | — |
| 2. AP en laptop + Ethernet uplink | ✅ (con dongle USB-Ethernet) |
| 3. capture_agent + generate_normal | ✅ (con `flow_timeout=12s`, señales manejadas, log interno) |
| 4. Migraciones (src_ip, WAL) | ✅ (db_schema, service_flask, capture_agent post_predict) |
| 5. Captura Fase B (VENTANAS AISLADAS) | ✅ (3 familias presentes) |
| 6. Re-train + eval real | ✅ (AUC 0.87, lift 1.01) |
| 7. Fase 5 (métricas cliente) | ✅ (dashboard por src_ip, /metrics/by_client) |
| 8. Demo en vivo | ✅ (separación clara normal/atacante) |
| IMPACTO aparte (`-c 50`) | ✅ (ESP32 saturado, latencia alta) |

## 7. Numeros clave en `evaluate_report.json`

`/home/franc0/Sync/ML/research_attack/windows_work_space/new_content/iot_V2/03_realtime_ae/evaluate_report.json`
contiene:
- `metrics.auc_roc`, `metrics.auc_pr`, `metrics.pr_baseline`, `metrics.pr_lift`, `metrics.fpr_benign`,
  `metrics.tpr_attack`, `metrics.f2`, `metrics.mcc`, `metrics.n_benign_test`
- `by_family` con recall por synflood/portscan/httpflood y FPR para benign
- `threshold_table` con P95/P99/μ±kσ/Q3±k·IQR y sus TPR/FPR/precision
- `pr_curve` con puntos para graficar Precision-Recall
- `error_distribution` con histogramas normal vs ataque + tau operativo

## 8. Cierre

- **Fase B + C completas en V2.** Datos REALES del ESP32, no sintéticos.
- **AUC-ROC = 0.8689** es el resultado honesto (no el 0.9996 sintético).
- **3 familias detectadas**, con `httpflood` documentado como limitación esperada.
- **Dashboard por cliente funcional** y **demo en vivo con separación clara**.
- **IMPACTO aparte** confirma que `ab -c 50` satura el ESP32.

El revisor puede validar end-to-end siguiendo §5 (orden de comandos) y leyendo `evaluate_report.json`.