# Plan de estudio + análisis del caso — Reproducir el análisis del paper QAE en Kaggle

> Para: Fable (agente ejecutor). Objetivo: correr el **dataset real generado del ESP32** en Kaggle
> y sacar **tablas y gráficas al estilo del paper base** (Sharmila & Nagapadma 2023, *Quantized
> Autoencoder … RT-IoT2022*, `s42400-023-00178-5.pdf`), reutilizando el notebook AE ya construido.
> Todas las rutas están al final (§6). Respetar el contrato de features de V2.

## 0. Encuadre

El paper base entrena un **autoencoder solo con tráfico normal**, calcula el **error de
reconstrucción (RE)** para normal y anomalía, fija un **umbral** y reporta métricas. Nuestro caso ya
hizo esto con datos reales del ESP32 (AUC-ROC 0.87; synflood/portscan ~100%; httpflood 4.7%). Este
plan es para **reproducir en Kaggle el ESTILO de tablas/figuras del paper** sobre nuestro dataset,
de forma reproducible y presentable en el informe.

**Qué del paper queremos replicar:**
- **Tabla 5** del paper: features + RE + threshold.
- **Tabla 7** del paper: método de error (MSE/MAE) × threshold × accuracy/precision/recall/F1.
- **Figura de comparación** (la que muestra `x_Normal_test` bajo el umbral y `x_Anomaly_test`
  sobre, con la línea `threshold` en rojo) — es la que hoy NO se ve bien en el dashboard Flask.
- **Ecuación 3** del paper para el umbral: `threshold = μ(RE_normal) + σ(RE_normal)` (además de P95/P99).

## 1. Datos

Usar el **dataset real de V2** (generado del ESP32, ground truth por construcción):
- `dataset_normal.csv` (127 flujos benignos → entrenar el AE).
- `dataset_test.csv` (6055 flujos: 61 benign + 5994 ataque = httpflood 2351, synflood 2578,
  portscan 1065 → evaluar).
- Features (11, contrato V2, en `config.py` → `FEATURE_COLS`): `src_port, dst_port, protocol,
  duration_ms, in_bytes, out_bytes, in_pkts, out_pkts, tcp_flags, pkts_per_s, bytes_per_pkt`.

**Subir a Kaggle** ambos CSV como un *Kaggle Dataset* (privado), y adjuntarlo al notebook.

## 2. Herramienta

Reutilizar el **notebook AE ya construido** (`NF_ToN_IoT_AE_KAGGLE_v1.ipynb`, §6), que **ya genera
tablas estilo paper** (umbral × métrica de error × accuracy/precision/recall/F1, RE por feature,
distribución del error, ROC/PR). Solo hay que **adaptarlo al dataset real**:
1. En el CHUNK de config, apuntar `FEATURES` a las 11 columnas de arriba (no las de NF-ToN-IoT).
2. Cargar `dataset_normal.csv` (train) y `dataset_test.csv` (test) en vez del CSV de NF-ToN-IoT.
3. Mantener: entrenar solo con normal, `StandardScaler` ajustado solo con normal, `log1p` en las
   features de cola larga (`config.LOG_FEATURES`), umbral sin mirar el test.

> El AE es diminuto (~2000 parámetros); **no necesita GPU** en Kaggle. CPU basta.

## 3. Plan de estudio (metodología, pasos para Fable)

**Paso 1 — Reproducibilidad base.** Cargar los CSV, verificar shapes y que `dataset_normal` no tiene
ataques (`label.max()==0`). Entrenar el AE (mismos hiperparámetros que V2: latente 4, epochs 60).

**Paso 2 — RE y umbral (estilo Tabla 5 + Ec. 3).** Calcular RE (MSE y MAE) para normal (val) y para
test. Fijar el umbral por tres métodos y tabularlos: (a) `μ+σ` (Ec. 3 del paper), (b) P95, (c) P99.
Reportar RE medio de normal vs anomalía + el umbral de cada método.

**Paso 3 — Tabla de resultados (estilo Tabla 7).** Para cada método de error (MSE, MAE) × cada
umbral: accuracy, precision, recall, F1 — más MCC, F2, FPR y AUC-ROC/AUC-PR con baseline+lift
(mejoras sobre el paper). Es la tabla que ya produce el notebook AE; solo verificar columnas.

**Paso 4 — Figura de comparación (la de la imagen del paper).** Graficar el RE por muestra separando
`normal` (azul) y `anomalía` (naranja) con la línea de umbral (rojo). CLAVE: usar **escala log en Y**
(o normalizar), porque los scores normales (~1) y de ataque (~1000) difieren en órdenes de magnitud
y en lineal se ven como "rayas". Esto resuelve lo que hoy no se ve bien en el dashboard Flask.

**Paso 5 — Desglose por familia.** Recall por familia (httpflood/synflood/portscan) + matriz de
confusión al umbral operativo. Es donde está el hallazgo (volumétricos ~100%, httpflood ~4.7%).

**Paso 6 — (opcional) Comparar AE vs VAE.** Correr también `NF_ToN_IoT_VAE_KAGGLE_v5.ipynb` sobre el
mismo dataset para ver si el aparato variacional aporta (ver el informe crítico AE/VAE).

## 4. Análisis del caso (qué interpretar y contrastar con el paper)

1. **Nuestro caso vs el paper:** el paper usa RT-IoT2022 (SSH brute-force + DDoS) con features
   CICFlowmeter; nosotros usamos tráfico HTTP real de un ESP32 con 11 features NetFlow-like propias,
   y ataques volumétricos (synflood, portscan, httpflood). Documentar la equivalencia metodológica
   (AE solo-normal + RE + umbral) y las diferencias de dominio.
2. **Hallazgo central:** el AE detecta casi perfecto los ataques que se desvían fuerte del
   comportamiento normal (synflood 99.9%, portscan 100%) y falla con el HTTP flood suave (4.7%),
   que imita tráfico legítimo. Conectar con la teoría del informe crítico AE/VAE (los ataques que
   imitan lo normal son intrínsecamente difíciles para un detector no supervisado).
3. **Métricas globales engañosas:** con prevalencia de test 98.99% y httpflood sobre-representado,
   el TPR global (62.6%) y el MCC (0.12) subvaloran el detector → **reportar por familia** y usar
   AUC-ROC como titular (AUC-PR sin sentido a esa prevalencia). Declarar el FPR (4.9%) sobre 61
   benign como el número más débil (muestra chica).
4. **Umbral (Ec. 3 vs percentil):** comparar `μ+σ` (paper) vs P99 (nuestro, τ=1.882) y discutir la
   sensibilidad del resultado al método de umbral (punto ya remarcado en el informe crítico).
5. **Limitaciones:** dataset PoC (127 benign train), una sola red, prevalencia extrema.

## 5. Entregables (lo que Fable debe producir)

1. Notebook Kaggle adaptado (`AE_ESP32_paper_style.ipynb`) que corre de punta a punta sobre el
   dataset real y genera: Tabla 5-like, Tabla 7-like, la figura de comparación (log), y el desglose
   por familia.
2. Un breve `ANALISIS_CASO.md` con los 5 puntos del §4, listo para pegar en la sección de Resultados
   del informe IEEE.
3. (opcional) la comparación AE vs VAE.

## 6. Rutas de archivos

**Dataset real (Ubuntu / carpeta sincronizada):**
- `/home/franc0/Sync/ML/research_attack/windows_work_space/new_content/iot_V2/01_lab_dataset/dataset_normal.csv`
- `/home/franc0/Sync/ML/research_attack/windows_work_space/new_content/iot_V2/01_lab_dataset/dataset_test.csv`
- Features / hiperparámetros: `.../iot_V2/config.py` (`FEATURE_COLS`, `LOG_FEATURES`, `LATENT_DIM`)
- Umbral y modelo reales: `.../iot_V2/03_realtime_ae/artifacts/{umbral.json (P99=1.882), modelo.pt, scaler.pkl}`
- Métricas reales de referencia: `.../iot_V2/03_realtime_ae/evaluate_report.json`

**Notebooks Kaggle base (carpeta del proyecto en Windows):**
- `C:\Usuarios\User\Claude\Projects\ML- project\NF_ToN_IoT_AE_KAGGLE_v1.ipynb`  ← base a adaptar
- `C:\Usuarios\User\Claude\Projects\ML- project\NF_ToN_IoT_VAE_KAGGLE_v5.ipynb`  ← opcional (AE vs VAE)

**Referencia teórica y paper:**
- Paper base: `s42400-023-00178-5.pdf` (Sharmila & Nagapadma 2023, Cybersecurity 6:41)
- Informe crítico AE/VAE + umbrales: `C:\Usuarios\User\Claude\Projects\ML- project\Informe-Critico-AE-vs-VAE-Threshold-NF-ToN-IoT.md`
- Diseño del pipeline: `.../iot_V2/README_V2.md`, `.../iot_V2/ARCHITECTURE.md`

> Nota para Fable: los notebooks base están pensados para NF-ToN-IoT; el único cambio de fondo es
> apuntar `FEATURES` a las 11 columnas del dataset real y cargar los dos CSV de §6. No cambies la
> lógica de anti-fuga (AE solo-normal, scaler solo-train, umbral sin mirar test).
