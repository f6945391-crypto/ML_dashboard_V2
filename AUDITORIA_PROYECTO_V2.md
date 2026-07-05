# Auditoría del proyecto IoT AE-IDS (V2) — flujo, validez, dashboard y mejoras

> Revisión crítica del flujo REAL dentro de `iot_V2` (código y artefactos verificados, no solo el
> chat). Cubre: qué se logró y está bien, qué NO está bien estructurado (dashboard), la métrica de
> throughput con/sin ataque que falta, la lectura correcta de la baja detección, y la validez de la
> recolección de datos y del modelo. Fecha: 2026-07-05.

---

## 1. Flujo del proyecto auditado (etapa por etapa)

| Etapa | Archivo | Veredicto | Nota |
|---|---|---|---|
| Captura pasiva | `01_lab_dataset/capture_agent.py` | ✅ correcto tras fix | scapy→PacketView; post no bloqueante (cola+hilo, timeout 0.5s, trust_env=False); SIGTERM/SIGINT→flush |
| Agregación a flujo | `01_lab_dataset/flow_aggregator.py` | ✅ | 5-tupla + timeout; features derivadas; piso 50 ms en `pkts_per_s` (fix Claude) |
| Etiquetado | `01_lab_dataset/label_flows.py` | ✅ | ground truth por solape temporal con `attack_windows`; idempotente |
| Export + split | `01_lab_dataset/export_dataset.py` | ✅ | held-out por tiempo + 70/30 del benigno; `leak_attack_in_train==0`; mide duplicados |
| Modelo | `03_realtime_ae/ae_model.py` | ✅ | AE denso 11→32→16→4→16→32→11 (~1967 params); score = MSE por muestra |
| Entrenamiento | `03_realtime_ae/train_ae.py` | ✅ anti-fuga, ⚠️ umbral | solo normal; scaler solo normal; **umbral P99 sobre val benigno pequeño (ver §4.1)** |
| Evaluación | `03_realtime_ae/evaluate_ae.py` | ✅ | AUC-ROC/PR+baseline+lift, por familia, tabla de umbrales, histograma; usa el umbral guardado (no recalibra) |
| Servicio | `03_realtime_ae/service_flask.py` | ✅ | carga artifacts una vez; WAL; `/predict` con `src_ip`; SSE; escribe `events` |
| Dashboard | `03_realtime_ae/templates/dashboard.html` | ⚠️ **mal estructurado** | escala lineal + `beginAtZero`, `maxPoints=200`, sin throughput (ver §5) |

**Consistencia del contrato:** `config.FEATURE_COLS` (11 features) se usa idéntico en `train_ae`,
`evaluate_ae` y `service_flask`, y el mismo `log1p` sobre `LOG_FEATURES` se aplica en entrenamiento
e inferencia. No hay desajuste de features entre entrenar y predecir. ✅

---

## 2. Validez de la RECOLECCIÓN de datos

**Lo que la hace válida:**
- **Ground truth por construcción:** las etiquetas salen de las ventanas de ataque que uno mismo
  registró (`attack_windows`), no de un juicio subjetivo. Es la mayor fortaleza del testbed.
- **Red aislada real:** AP en la laptop (`wlo1`) + Internet por Ethernet → todo el tráfico
  laptop↔ESP32 pasa por la interfaz de captura; el flood llega directo al nodo (sin AP intermedio
  que lo distorsione).
- **Anti-fuga en el split:** held-out por tiempo (train = antes del primer ataque; test = después) +
  70/30 del benigno; `leak_attack_in_train==0` verificado.
- **Atribución por `src_ip`** (atacante 10.42.0.50 vs normal 10.42.0.1) sin meter la IP como feature
  del modelo.

**Amenazas a la validez (declarar en el informe):**
1. **Volumen chico:** 127 benignos de entrenamiento y **61 benignos en el test**. Es prueba de
   concepto, no un estudio con potencia estadística.
2. **Prevalencia extrema del test: 98.99 %** (5994 ataque / 61 benigno). Los ataques volumétricos
   generan miles de flujos (synflood 2578, portscan 1065, httpflood 2351) y ahogan el benigno.
3. **httpflood sobre-representado con `-c 5`:** 2351 flujos de una intensidad suave; infla el peso de
   la familia peor detectada en las métricas globales.
4. **Una sola red y un solo dispositivo:** el modelo aprende *esta* red; no generaliza a otro entorno
   (alcance de PoC).

---

## 3. Validez del MODELO

**Lo correcto:**
- AE entrenado **solo con benigno**; `StandardScaler` ajustado **solo con benigno**; el umbral se fija
  sobre una partición de **validación benigna**, no sobre el test; la evaluación usa el umbral
  guardado sin recalibrar. Todo el circuito anti-fuga está bien cerrado.
- Score = error de reconstrucción (MSE por muestra), coherente con la literatura (paper QAE).
- Resultado real honesto: **AUC-ROC 0.869** (bajó del 0.9996 sintético, como debía).

**Debilidades del modelo (§4.1 detalla la más importante):**

### 4.1 Umbral P99 sobre una validación diminuta ⚠️ (el punto más frágil)
`train_ae` hace split 90/10 del benigno: con 127 → val = `max(int(0.1·127), 50) = 50`, train = 77.
El umbral es **P99 sobre 50 puntos**, que es esencialmente el **máximo** del val benigno → muy
sensible a un solo outlier, alta varianza. Y el AE se entrena con **77 benignos**, poco para aprender
la "variedad" normal. Consecuencia directa: el **FPR (4.9 %, 3 falsos positivos / 61)** es inestable
y probablemente optimista/pesimista según la semilla. **Recomendación:** más tráfico normal (para
train y val), y reportar el umbral con su sensibilidad (P95/P99/μ+kσ, que `evaluate_ae` ya tabula).

---

## 4. Lectura correcta de la DETECCIÓN (apreciación sobre la "baja detección")

Aclaración importante, porque el número global engaña: **no son "dos ataques" mal detectados — es
uno.**

| Familia | n (test) | Recall | Lectura |
|---|---|---|---|
| **portscan** | 1065 | **100 %** | sólido (barrido de puertos = comportamiento muy anómalo) |
| **synflood** | 2578 | **99.9 %** | sólido (inundación SYN = pkts/s altísimo, muy anómalo) |
| **httpflood** | 2351 | **4.7 %** | **el único difícil** (flood HTTP suave `-c5` ≈ tráfico legítimo) |

- El **TPR global (62.6 %) y el MCC (0.12) NO significan "el detector es malo".** Están arrastrados
  por (a) el httpflood sobre-representado (2351, casi la mitad del test) que se detecta al 4.7 %, y
  (b) la prevalencia 98.99 %. Son artefactos del **desbalance del test**, no del detector.
- **Por qué httpflood al 4.7 % (hallazgo, no fallo):** un HTTP flood de baja concurrencia genera
  flujos HTTP cortos parecidos a los curls legítimos; a nivel de features agregadas se **confunde con
  tráfico normal**. Es exactamente lo que predice la teoría del AE no supervisado (los ataques que
  *imitan* lo normal son intrínsecamente difíciles). Es un resultado publicable, no un error a
  "arreglar" subiendo la intensidad.
- **Regla para el informe:** titular = **AUC-ROC + tabla por familia**. El TPR/MCC/F2 globales se
  reportan *pero* con la advertencia de que el desbalance los distorsiona. AUC-PR (baseline 0.99,
  lift 1.01) no se usa como logro.

---

## 5. Dashboard Flask — lo que NO está bien estructurado

Verificado en `dashboard.html`: `type:'line'`, `scales:{ y:{ beginAtZero:true }}`, `maxPoints=200`.

1. **Escala lineal + `beginAtZero` = "rayas".** Los scores normales (~0.4–1.8) y de ataque
   (63–1501) difieren en órdenes de magnitud; en lineal, los normales quedan aplastados contra 0 y
   se ven como una línea plana. **Arreglo:** eje Y **logarítmico** (`type:'logarithmic'` en Chart.js)
   o graficar `log10(score)`. Así se ven a la vez los normales, el umbral (τ=1.882) y los ataques.
2. **`maxPoints=200` es corto** para ver una fase normal + una de ataque juntas. Subir a ~800–1000.
3. **Falta la figura estilo paper** (normal azul bajo el umbral / anomalía naranja arriba / línea
   roja). El histograma ya lo calcula `evaluate_ae._error_distribution`; conviene mostrarlo también
   en el dashboard (panel aparte), no solo la serie temporal.
4. **Ventana de tiempo:** con `FLOW_TIMEOUT=12 s` cada flujo aparece hasta 12 s tarde; para la demo,
   ~2–3 min de normal antes del ataque hace la separación clara.

---

## 6. Métrica que FALTA: throughput por usuario (impacto DoS) — propuesta

Hoy el dashboard muestra **detección** (score/anomalía por cliente), pero no el **impacto** del
ataque sobre el servicio legítimo. La métrica que pediste y que conviene añadir:

**Tasa de paquetes / throughput por `src_ip` en el tiempo.** De la tabla `flows` (o en vivo desde el
agente), por ventana temporal (p. ej. cada 5 s) y por cliente:
- `pkts_per_s` y `bytes_per_s` agregados del **usuario normal** (10.42.0.1) y del **atacante**
  (10.42.0.50).

**Lo que debe evidenciar (y es la historia de "impacto"):**
- **Sin ataque:** el throughput del usuario normal es estable (el ESP32 le responde).
- **Con ataque:** el atacante dispara su throughput, y el del **usuario normal DISMINUYE** — porque
  el ESP32 se satura (rc=110/119, timeouts) y deja de atender al cliente legítimo. Esa **caída del
  throughput/respuesta del usuario normal durante el ataque es la prueba del denial-of-service**,
  complementaria a la detección del AE.

**Gráfica de dos usuarios (la que querés):**
- Serie A — **usuario 1 (atacante, 10.42.0.50):** throughput sube en la ventana de ataque.
- Serie B — **usuario 2 (normal, 10.42.0.1):** throughput/tasa de éxito baja en esa misma ventana.
- Overlay opcional: las anomalías detectadas por el AE, para ver que la subida del atacante coincide
  con las anomalías, y la caída del normal con el impacto.

**Cómo medirlo (dos vías):**
1. **Desde los flujos** (post-hoc): `SELECT src_ip, ...` agrupando por ventanas de 5 s → pkts/s por
   cliente. Sirve para una figura del informe.
2. **Desde el cliente** (en vivo): `generate_normal` registra el **RTT y la tasa de éxito** de sus
   requests; durante el ataque el RTT sube y la tasa de éxito cae (medición directa del impacto, ya
   que el ESP32 no tiene `/metrics` de heap). Es lo más honesto para "el throughput del usuario baja".

---

## 7. Qué es DEFENDIBLE en el informe (y qué no)

**Defendible:**
- El AE, entrenado solo con tráfico normal real de un nodo IoT, **detecta ataques volumétricos
  (synflood, portscan) casi perfecto** y da **AUC-ROC 0.87** — patrón de seguridad aplicable.
- **Hallazgo:** el HTTP flood suave **no se detecta** (4.7 %) porque imita tráfico legítimo (coherente
  con la teoría del AE no supervisado).
- **Aplicabilidad en vivo:** separación por cliente (atacante 100 % anomalías, normal 0 %) + (con la
  §6) el **impacto DoS** medible como caída del throughput del usuario normal.
- Metodología rigurosa: ground truth por construcción, anti-fuga, held-out por tiempo.

**No sobre-vender:**
- El **FPR (4.9 %)** y el **umbral**: apoyados en 61 benign de test y 50 de validación → alta
  varianza. Declararlo.
- Las **métricas globales** (TPR 62.6 %, MCC 0.12): distorsionadas por el desbalance; usar por familia.
- **Generalización:** una sola red/dispositivo; es PoC.

---

## 8. Recomendaciones priorizadas

1. **Dashboard (rápido, alto impacto visual):** eje Y logarítmico + `maxPoints≈800` + panel histograma
   normal/ataque con la línea de umbral (§5).
2. **Métrica de throughput por usuario (§6):** añadir la serie de pkts/s por `src_ip` y/o el RTT+éxito
   desde `generate_normal`; es lo que demuestra el impacto DoS y completa la narrativa.
3. **Robustez del resultado (si hay tiempo):** más tráfico normal (subir train/val y los 61 benign de
   test) para estabilizar el umbral y el FPR.
4. **Reporte:** por familia como titular; declarar límites (prevalencia, FPR, PoC) sin esconderlos.

## 9. Rutas de referencia
- Código auditado: `.../iot_V2/01_lab_dataset/*`, `.../iot_V2/03_realtime_ae/*`, `.../iot_V2/config.py`
- Resultados: `.../iot_V2/03_realtime_ae/evaluate_report.json`, `.../iot_V2/03_realtime_ae/artifacts/*`
- Informe teórico: `C:\Usuarios\User\Claude\Projects\ML- project\Informe-Critico-AE-vs-VAE-Threshold-NF-ToN-IoT.md`
- Diseño: `.../iot_V2/README_V2.md`, `.../iot_V2/ARCHITECTURE.md`, `.../iot_V2/DIAGNOSTICO_CAPTURA.md`
