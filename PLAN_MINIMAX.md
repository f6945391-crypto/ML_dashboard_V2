# PLAN DE IMPLEMENTACIÓN PARA AGENTE (MiniMax) — IoT AE-IDS

> Este plan está diseñado para un agente que ejecuta paso a paso y **tiende a estancarse**. Por eso:
> cada paso es **atómico**, tiene un **criterio de HECHO verificable con un comando**, y una **regla
> de escape** si algo falla. **No avances al siguiente paso hasta que el checkpoint del actual pase.**
> Al final produces `INFORME_VALIDACION.md` (usa la plantilla) para que un revisor valide el flujo.

## Reglas globales (léelas antes de empezar)

1. **Un paso a la vez.** No implementes dos archivos en paralelo. Termina y verifica uno, luego el
   siguiente.
2. **Contrato congelado.** No cambies `config.FEATURE_COLS`, el orden de columnas, ni las firmas de
   funciones de los esqueletos. Solo rellena los bloques `TODO`.
3. **Si un checkpoint falla 2 veces seguidas**, NO sigas cambiando cosas al azar: escribe en
   `INFORME_VALIDACION.md` la sección "Bloqueos" con el error exacto y el paso, y continúa con el
   siguiente paso **independiente** si existe (marca el bloqueado como PENDIENTE). Nunca borres
   archivos del scaffold para "empezar de cero".
4. **Prueba con datos sintéticos antes que con hardware.** Los pasos de la capa 1 y 3 se validan sin
   ESP32 ni captura real usando el generador sintético (Paso 4). El hardware entra al final.
5. **Idempotencia.** Todos los scripts deben poder re-ejecutarse sin romper (usa INSERT OR REPLACE,
   `CREATE TABLE IF NOT EXISTS`, etc.).
6. **No instales dependencias en la máquina de diseño.** La instalación (Paso 0) es en la laptop
   Ubuntu de ejecución.

## Orden de dependencias (mapa mental)

```
Paso 0 (entorno) ─► Paso 1 (DB) ─► Paso 2 (flow_aggregator) ─► Paso 3 (tests sintéticos capa1)
                                                                     │
Paso 4 (datos sintéticos end-to-end capa3) ◄── Paso 5 (ae_model ya está) ── Paso 6 (train) ─► Paso 7 (evaluate)
                                                                     │
Paso 8 (service+dashboard con datos sintéticos) ─► Paso 9 (captura real) ─► Paso 10 (ataques) ─►
Paso 11 (dataset real + re-train) ─► Paso 12 (demo en vivo) ─► Paso 13 (INFORME_VALIDACION)
```
Los pasos 1-8 NO requieren ESP32 ni red: se hacen en cualquier máquina con Python. Los pasos 9-12
requieren el ESP32 y la red del laboratorio.

---

## FASE A — Núcleo software sin hardware (pasos 0–8)

### Paso 0 — Entorno (en la laptop Ubuntu)
- **Hacer:** `pip install -r requirements.txt` y `sudo apt install tshark nmap hping3 apache2-utils`.
- **HECHO si:** `python -c "import torch, sklearn, scapy, flask, numpy, pandas; print('ok')"` imprime `ok`.
- **Escape:** si falla torch, instalar rueda CPU: `pip install torch --index-url https://download.pytorch.org/whl/cpu`.

### Paso 1 — Base de datos
- **Hacer:** `sqlite3 01_lab_dataset/traffic.db < 01_lab_dataset/db_schema.sql`.
- **HECHO si:** `sqlite3 01_lab_dataset/traffic.db ".tables"` lista `attack_windows  events  flows`.

### Paso 2 — flow_aggregator.py (lógica de flujos)
- **Hacer:** implementar los `TODO` de `flow_key`, `add_packet`, `pop_expired`, `_finalize`.
- **HECHO si:** `python 01_lab_dataset/flow_aggregator.py` imprime `[OK] flow_aggregator...` sin
  AssertionError (el autotest interno valida un flujo TCP de 3 paquetes).
- **Escape:** si el autotest falla, revisa la convención de sentido forward/backward; el test espera
  1 solo flujo con las 11 features presentes.

### Paso 3 — Test sintético de la capa 1
- **Hacer:** crear `01_lab_dataset/test_synthetic.py` que fabrique ~20 PacketView (mezcla de un flujo
  normal lento y una ráfaga tipo flood), los pase por FlowAggregator y verifique que la ráfaga
  produce `pkts_per_s` alto y el normal bajo.
- **HECHO si:** el test imprime OK y muestra que el flujo "flood" tiene pkts_per_s >> normal.
- **Por qué:** confirma que las features SEPARAN antes de meter red real. Si no separan aquí, no
  separarán con el ESP32.

### Paso 4 — Generador de dataset sintético (desbloquea toda la capa 3 sin hardware)
- **Hacer:** crear `01_lab_dataset/make_synthetic_dataset.py` que escriba `dataset_normal.csv` y
  `dataset_test.csv` con el esquema del contrato: normal = flujos de bajo volumen; ataques =
  synflood (pkts_per_s alto, tcp_flags SYN), httpflood (muchos flujos HTTP), portscan (in_pkts≈1 a
  puertos distintos). ~5000 normal, ~1500 test mixto.
- **HECHO si:** ambos CSV existen, tienen las columnas de `EXPORT_COLS`, y
  `dataset_test.csv` tiene `label` con 0 y 1.
- **Nota:** este dataset sintético es ANDAMIO para probar el pipeline ML; se reemplaza por el real
  en el Paso 11. Déjalo marcado como sintético en el informe.

### Paso 5 — ae_model.py
- **Hacer:** nada (va completo). Solo verifica.
- **HECHO si:** `python -c "import sys; sys.path.insert(0,'03_realtime_ae'); import ae_model; m=ae_model.build_model(11); print(sum(p.numel() for p in m.parameters()))"` imprime un número (~pocos miles).

### Paso 6 — train_ae.py
- **Hacer:** implementar los `TODO` (load_normal, fit_scaler, train, pick_threshold).
- **HECHO si:** `python 03_realtime_ae/train_ae.py` crea `artifacts/{modelo.pt, scaler.pkl,
  umbral.json, meta.json}` e imprime el umbral. `umbral.json` tiene un `valor` numérico > 0.
- **Escape:** si la pérdida es NaN, baja LR o revisa que log1p no recibe negativos.

### Paso 7 — evaluate_ae.py
- **Hacer:** implementar los `TODO`.
- **HECHO si:** `python 03_realtime_ae/evaluate_ae.py` imprime AUC-ROC y una tabla por familia, y
  crea `evaluate_report.json`. Con el dataset sintético, **AUC-ROC debe ser > 0.85** (si no, el
  pipeline tiene un bug, no el modelo).

### Paso 8 — service_flask.py + dashboard (con datos sintéticos)
- **Hacer:** implementar los `TODO` de `service_flask.py`.
- **HECHO si:**
  1. `python 03_realtime_ae/service_flask.py` arranca sin error y `/health` devuelve
     `model_loaded:true` (`curl -s 127.0.0.1:8080/health`).
  2. Un `POST /predict` con un flujo de ataque sintético devuelve `"anomaly": true`; con uno normal,
     `false`. (Crea `03_realtime_ae/test_predict.py` que mande ambos y lo compruebe.)
  3. Abrir `http://127.0.0.1:8080/` muestra el dashboard y, al enviar predicts, se dibujan puntos.
- **Escape:** si SSE no fluye, verifica `threaded=True` y que `/stream` está suscrito antes de enviar.

**Checkpoint de FASE A:** el sistema completo funciona con datos sintéticos, sin ESP32. No pases a
la Fase B hasta que el Paso 8 esté verde.

---

## FASE B — Testbed real con ESP32 (pasos 9–12)

### Paso 9 — Captura real
- **Prep:** ESP32 del L6 encendido y servido; poner su IP en `config.ESP32_IP` y la interfaz en
  `config.CAPTURE_IFACE`. Implementar los `TODO` de `capture_agent.py` y `scapy_to_view`.
- **Hacer:** en una terminal `python 01_lab_dataset/generate_normal.py --minutes 2` (implementa sus
  TODO antes); en otra `sudo python 01_lab_dataset/capture_agent.py --mode collect --duration 130`.
- **HECHO si:** `sqlite3 traffic.db "SELECT count(*) FROM flows"` devuelve > 0 y las features no son
  todas cero.
- **Escape:** si `sniff` no captura, revisa permisos (`sudo` o `setcap`), interfaz correcta, y que
  el filtro BPF `host <ip>` coincide con la IP real.

### Paso 10 — Recolección con ataques
- **Hacer:** implementar `TODO` de `simulate_attacks.py`. Con `generate_normal` corriendo y la
  captura en `collect`, lanzar `python 01_lab_dataset/simulate_attacks.py --attack all`.
- **HECHO si:** `attack_windows` tiene 3 filas (una por familia) y hay flujos nuevos en `flows`.
- **Cuidado:** intensidad moderada (ya fijada). Si el ESP32 se reinicia, baja `-c`/sube `-i`.

### Paso 11 — Dataset real + etiquetado + re-entrenamiento
- **Hacer:** `python 01_lab_dataset/label_flows.py` → `python 01_lab_dataset/export_dataset.py` →
  `python 03_realtime_ae/train_ae.py` (ahora sobre el CSV real) → `python 03_realtime_ae/evaluate_ae.py`.
- **HECHO si:** `evaluate_report.json` con datos REALES muestra AUC-ROC y tabla por familia. Reporta
  el número aunque sea modesto (es un hallazgo, no un fallo).
- **Regla honesta:** NO recalibres el umbral mirando el test. El umbral sale del normal de validación.

### Paso 12 — Demo en vivo
- **Hacer:** arrancar `service_flask.py`; en otra terminal
  `sudo python 01_lab_dataset/capture_agent.py --mode live`; abrir el dashboard; lanzar
  `simulate_attacks.py --attack synflood`.
- **HECHO si:** en el dashboard el score cruza el umbral durante el ataque y vuelve a bajar después.
  Captura de pantalla para el informe.

---

## FASE C — Cierre (paso 13)

### Paso 13 — Informe de validación
- **Hacer:** rellenar `INFORME_VALIDACION.md` con la plantilla (`INFORME_VALIDACION_TEMPLATE.md`):
  qué pasos pasaron, comandos ejecutados, AUC-ROC y tabla por familia (sintético y real), capturas
  del dashboard, y la sección "Bloqueos" si hubo. Este informe es lo que el revisor usa para validar
  el flujo de punta a punta.

---

## Anti-estancamiento — qué hacer cuando te trabes (resumen operativo)

- **No repitas el mismo intento.** Si un comando falla igual dos veces, registra el error textual en
  el informe y salta al siguiente paso independiente (la Fase A tiene varios).
- **No toques el contrato** (`config.FEATURE_COLS`, firmas, esquema SQL). El 90% de los bloqueos de
  agente vienen de "arreglar" el contrato y desincronizar capas.
- **Verifica con el comando de HECHO, no por inspección visual.** Cada paso tiene uno.
- **Sintético antes que real.** Si algo falla en la Fase B, comprueba que el mismo paso pasaba en la
  Fase A con datos sintéticos: aísla si el problema es de ML o de red/hardware.
- **Deja rastro.** Cada script imprime un resumen; cópialo al informe. El revisor valida por esos
  rastros.
