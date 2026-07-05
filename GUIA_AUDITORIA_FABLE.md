# Guía de auditoría del proyecto IoT AE-IDS (V2) — para Fable

> **Rol de Fable:** auditar críticamente el flujo REAL del proyecto dentro de `iot_V2` (código +
> artefactos + números), NO solo describirlo. Verificar cada afirmación con un comando o lectura de
> archivo, reportar hallazgos con severidad, y entregar `INFORME_AUDITORIA_FABLE.md`.
> Este documento dice QUÉ auditar, CÓMO verificarlo y QUÉ entregar. Las rutas están en §7.
>
> Contexto: existe una auditoría preliminar de Claude (`AUDITORIA_PROYECTO_V2.md`) que puedes usar
> como punto de partida, pero tu trabajo es **verificarla de forma independiente y profundizarla**,
> no copiarla. Ya hay indicios (reproducción Kaggle, τ=1.882) de que el **umbral está sin calibrar**
> y el **AE está infra-entrenado**: confírmalo y cuantifícalo.

## 1. Alcance

Auditar: (A) el **flujo de datos** (captura→flujo→etiquetado→split), (B) el **modelo**
(entrenamiento→umbral→evaluación), (C) el **servicio y el dashboard**, y (D) tres consideraciones que
pidió el usuario: **dashboard mal estructurado**, **métrica de throughput por usuario**, y la **baja
detección de httpflood**. Cerrar con **validez de la recolección de datos y del modelo** y qué es
defendible en el informe.

## 2. Metodología

Para cada punto: (1) leer el archivo, (2) correr el comando de verificación, (3) comparar con lo
esperado, (4) registrar hallazgo (OK / ⚠️ / ❌) con evidencia (salida del comando o línea de código).
No aceptes ninguna afirmación sin verificarla. Reproduce los números (no confíes en el
`evaluate_report.json` sin re-correr `evaluate_ae.py`).

## 3. Checklist de auditoría (por etapa)

### A. Flujo de datos
| # | Qué verificar | Cómo (comando/lectura) | Esperado |
|---|---|---|---|
| A1 | Anti-fuga: el dataset de entrenamiento NO tiene ataques | `python -c "import pandas as pd; d=pd.read_csv('01_lab_dataset/dataset_normal.csv'); print(d['label'].max(), len(d))"` | `0` y ~127 filas |
| A2 | Held-out por tiempo real | leer `export_dataset.py` (split por primer ataque + 70/30) y el `split_mode`/`leak_attack_in_train` del último export | `split_mode="time"`, `leak==0` |
| A3 | Etiquetado por ground truth | leer `label_flows.py` (solape temporal con `attack_windows`) | correcto, idempotente |
| A4 | Composición del test | `python -c "import pandas as pd; d=pd.read_csv('01_lab_dataset/dataset_test.csv'); print(d['label'].value_counts().to_dict()); print(d['attack_family'].value_counts().to_dict())"` | benign≈61, ataque≈5994; familias syn/http/portscan |
| A5 | Robustez de captura (fix) | leer `capture_agent.py`: manejo SIGTERM/SIGINT→flush; `FLOW_TIMEOUT_S` en `config.py` | señales manejadas; timeout=12 |
| A6 | `pkts_per_s` sin explotar | leer `flow_aggregator._finalize` (piso de duración) | `max(duration_s, 0.05)` |

### B. Modelo
| # | Qué verificar | Cómo | Esperado / a cuantificar |
|---|---|---|---|
| B1 | Scaler ajustado solo con normal | leer `train_ae.fit_scaler` | `StandardScaler().fit(X_normal)` |
| B2 | **Tamaño de train/val (punto frágil)** | leer `train_ae.train`: `n_val = max(int(0.10·n), 50)` con n=127 | **val=50, train=77** → CUANTIFICAR: el umbral P99 sobre 50 pts ≈ el máximo; alta varianza |
| B3 | Umbral sin mirar el test | leer `pick_threshold` (usa `err_val_ben`) y `evaluate_ae` (carga el umbral guardado, no recalibra) | correcto |
| B4 | Reproducir métricas | `python 03_realtime_ae/evaluate_ae.py` y comparar con `evaluate_report.json` | AUC-ROC≈0.869; por familia: portscan 1.0, synflood 0.999, httpflood 0.047 |
| B5 | Sensibilidad del umbral | mirar la `threshold_table` del reporte (P95/P99/μ±kσ/Q3±IQR) | ¿cuánto cambian TPR/FPR entre métodos? cuantificar |
| B6 | Consistencia de features train↔inferencia | comparar `config.FEATURE_COLS` + `log1p(LOG_FEATURES)` en `train_ae`, `evaluate_ae`, `service_flask.featurize` | idénticos |

### C. Servicio y dashboard
| # | Qué verificar | Cómo | Hallazgo esperado |
|---|---|---|---|
| C1 | Carga de artifacts una vez + WAL | leer `service_flask.load_artifacts` | OK |
| C2 | `src_ip` en `/predict`→`events` | leer `service_flask` + `db_schema.sql` | columna `events.src_ip` presente |
| C3 | **Escala del dashboard** | leer `dashboard.html`: `scales.y.beginAtZero`, `type` | ⚠️ **lineal + beginAtZero** → "rayas" (ver §4a) |
| C4 | `maxPoints` | leer `dashboard.html` | ⚠️ 200 (corto) |

## 4. Consideraciones específicas del usuario (auditar y proponer)

### 4a. Dashboard mal estructurado
Confirmar en `dashboard.html` que la escala es lineal con `beginAtZero`. **Auditar:** con scores
normales ~0.4–1.8 y de ataque 63–1501, en lineal los normales se aplastan contra 0 (se ven como
"rayas"). **Proponer:** eje Y **logarítmico** (o graficar `log10(score)`), subir `maxPoints` a
~800–1000, y añadir un **panel histograma normal/ataque + línea de umbral** (el dato ya lo produce
`evaluate_ae._error_distribution`). Verifica que la propuesta no rompe el SSE ni las series por cliente.

### 4b. Métrica de throughput por usuario (con vs sin ataque)
**Auditar si el proyecto puede medir el impacto DoS** y proponer cómo. La idea: tasa de paquetes /
throughput por `src_ip` en ventanas de tiempo, para mostrar que **durante el ataque el throughput del
usuario NORMAL disminuye** (el ESP32 saturado deja de atenderlo) mientras el del atacante sube.
- Verificar que `flows` tiene `src_ip`, `ts_start`, `ts_end`, `in_pkts/out_pkts` (sí → se puede
  calcular pkts/s por cliente y ventana).
- Proponer la **gráfica de dos usuarios**: serie del atacante (10.42.0.50, sube) vs usuario normal
  (10.42.0.1, baja) durante la ventana de ataque.
- Segunda vía (más directa del impacto): que `generate_normal` registre **RTT y tasa de éxito** de
  sus requests; durante el ataque el RTT sube y el éxito cae. Auditar si conviene añadirlo.
- **Entregar:** un plan concreto (consulta SQL o script) para producir esa figura desde `traffic.db`.

### 4c. Baja detección (aclarar "los dos ataques")
Auditar la lectura por familia. **Confirmar que NO son dos ataques mal detectados, sino uno**
(httpflood 4.7 %); synflood (99.9 %) y portscan (100 %) van bien. Verificar que el **TPR global
(62.6 %) y el MCC (0.12) están distorsionados** por el httpflood sobre-representado (2351) + la
prevalencia 98.99 %, y NO reflejan un detector malo. Explicar por qué httpflood suave (`-c 5`) es
difícil (imita tráfico legítimo a nivel de features). Recomendar reportar **por familia** con AUC-ROC
como titular.

## 5. Validez (conclusión que Fable debe emitir)

Emitir un juicio, con evidencia, sobre:
- **Recolección de datos:** ¿ground truth correcto? ¿anti-fuga en el split? ¿límites? (volumen chico,
  prevalencia 98.99 %, 61 benign en test, una sola red).
- **Modelo:** ¿anti-fuga en train/scaler/umbral? ¿el umbral P99 sobre 50 val es fiable? ¿el AE con 77
  benign está infra-entrenado? ¿qué tan estable es el FPR (4.9 % sobre 61)?
- **Amenazas a la validez** y **qué es defendible** vs qué no sobre-vender en el informe IEEE.

## 6. Entregable de Fable: `INFORME_AUDITORIA_FABLE.md`

Debe contener:
1. Tabla de checklist (§3) con OK/⚠️/❌ + evidencia (comando y salida) por ítem.
2. Reproducción de las métricas (comparar tu corrida de `evaluate_ae.py` con el `evaluate_report.json`).
3. Las tres consideraciones (§4) con hallazgo + propuesta concreta (incluida la consulta SQL del
   throughput).
4. Juicio de validez (§5) de datos y modelo.
5. Lista priorizada de hallazgos por severidad (❌ crítico / ⚠️ medio / ✅ ok) y recomendaciones.
6. Sección "amenazas a la validez" y "qué es defendible en el informe".

## 7. Rutas

- Código: `.../iot_V2/01_lab_dataset/{capture_agent,flow_aggregator,label_flows,export_dataset,simulate_attacks}.py`,
  `.../iot_V2/03_realtime_ae/{ae_model,train_ae,evaluate_ae,service_flask}.py`,
  `.../iot_V2/03_realtime_ae/templates/dashboard.html`, `.../iot_V2/config.py`, `.../iot_V2/01_lab_dataset/db_schema.sql`
- Datos: `.../iot_V2/01_lab_dataset/{dataset_normal.csv,dataset_test.csv,traffic.db}`
- Resultados/artefactos: `.../iot_V2/03_realtime_ae/evaluate_report.json`, `.../iot_V2/03_realtime_ae/artifacts/{modelo.pt,scaler.pkl,umbral.json,meta.json}`
- Referencias: `.../iot_V2/AUDITORIA_PROYECTO_V2.md` (preliminar de Claude, a verificar), `.../iot_V2/README_V2.md`, `.../iot_V2/DIAGNOSTICO_CAPTURA.md`,
  `C:\Usuarios\User\Claude\Projects\ML- project\Informe-Critico-AE-vs-VAE-Threshold-NF-ToN-IoT.md`
- (ruta base Ubuntu: `/home/franc0/Sync/ML/research_attack/windows_work_space/new_content/iot_V2/`)
