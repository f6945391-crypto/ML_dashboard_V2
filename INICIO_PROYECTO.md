# INICIO DEL PROYECTO en Ubuntu + cambios aplicados (revisión de Claude)

> Documento para MiniMax. Resume el estado tras la Fase A, los cambios que aplicó Claude en esta
> revisión, las dos correcciones pendientes, y CÓMO arrancar el proyecto desde cero en la máquina
> Ubuntu. Todo se ejecuta en Ubuntu; el ESP32 ya está listo.

---

## 1. Estado actual (qué está hecho y qué falta)

**Fase A (pasos 0–8) — IMPLEMENTADA y verificada con datos sintéticos.** Existen los artifacts
(`03_realtime_ae/artifacts/modelo.pt, scaler.pkl, umbral.json`) y `evaluate_report.json`.
Archivos ya implementados: `flow_aggregator.py`, `ae_model.py`, `train_ae.py`, `evaluate_ae.py`,
`service_flask.py`, `test_predict.py`, `make_synthetic_dataset.py`, `test_synthetic.py`.

**Fase B (pasos 9–12) — PENDIENTE.** Estos archivos siguen con `raise NotImplementedError` en sus
funciones (hay que implementarlas para capturar y etiquetar tráfico REAL):
- `01_lab_dataset/capture_agent.py` → `scapy_to_view`, `write_flows_sqlite`, `post_predict`
- `01_lab_dataset/generate_normal.py` → `one_request`, `run`
- `01_lab_dataset/simulate_attacks.py` → `record_window`, `launch`
- `01_lab_dataset/label_flows.py` → `label`
- `01_lab_dataset/export_dataset.py` → `export`

**ESP32 — LISTO.** IP `192.168.156.137` (ya puesta en `config.py`), `ping` y `curl` verificados por
el usuario. No requiere cambios de firmware. `CAPTURE_IFACE` está en `wlan0`: confírmalo con `ip a`.

---

## 2. Cambios aplicados por Claude en esta revisión (ya hechos)

1. **`flow_aggregator._finalize`: piso de duración a 50 ms para `pkts_per_s`.** Antes usaba
   `EPS=1e-9`, así que un flujo de 1 paquete (p. ej. un port scan, duración ~0) daba
   `pkts_per_s ≈ 1e9`. Eso (a) hacía el portscan "detectable" por un artefacto de división, no por
   aprendizaje, y (b) dispararía **falsos positivos** en tráfico real ante cualquier flujo cortísimo
   legítimo. Ahora `pkts_per_s = total_pkts / max(duration_s, 0.05)`.
   → **Acción MiniMax:** re-corre `~/iot-venv/bin/python 01_lab_dataset/flow_aggregator.py` y
   confirma que el autotest imprime `[OK]` (Claude no pudo ejecutarlo por un desfase de montaje, no
   por un problema del archivo).
2. **`requirements.txt`: añadido `requests`** (lo usan `capture_agent.py` en modo live y
   `test_predict.py`).

---

## 3. Correcciones que MiniMax DEBE aplicar en la Fase B

**Held-out del benigno (anti-fuga en datos reales) — IMPORTANTE.** En el sintético,
`make_synthetic_dataset.py` reusó los MISMOS 5000 benignos para entrenamiento y para test
(`normal_df = df[label==0]`; `test_df = df.copy()`). Por eso el FPR (0.7%) y el AUC (0.9996) están
medidos parcialmente sobre datos de entrenamiento — aceptable en sintético (es plomería), pero **NO
debe repetirse con datos reales.** Al implementar `export_dataset.py`:
- `dataset_normal.csv` (para entrenar) y los benignos de `dataset_test.csv` (para evaluar) deben ser
  **disjuntos**.
- Forma limpia: separa por TIEMPO. La ventana de captura SOLO-normal (Paso 9) → `dataset_normal.csv`.
  La ventana con ataques (Paso 10), que incluye su propio tráfico benigno de fondo, → `dataset_test.csv`.
  Así el benigno de test es de una franja temporal distinta a la de entrenamiento. Nunca reuses filas.

---

## 4. Cómo iniciar el proyecto DESDE CERO en Ubuntu

```bash
# 1. Ubicar el proyecto (carpeta sincronizada; ajusta la ruta a tu Sync en Ubuntu)
cd ~/Sync/ML/research_attack/windows_work_space/new_content/iot-ae-ids

# 2. Entorno virtual FUERA de la carpeta Sync (para no sincronizar binarios a Windows)
python3 -m venv ~/iot-venv
~/iot-venv/bin/pip install --upgrade pip
~/iot-venv/bin/pip install -r requirements.txt
sudo apt install -y tshark nmap hping3 apache2-utils     # paquetes de sistema

# 3. Base de datos (si empiezas limpio o borraste traffic.db)
~/iot-venv/bin/python -c "import sqlite3; \
  sqlite3.connect('01_lab_dataset/traffic.db').executescript(open('01_lab_dataset/db_schema.sql').read()); \
  print('DB lista')"

# 4. Sanity de la Fase A (sintético, sin ESP32) — confirma que todo el ML corre
~/iot-venv/bin/python 01_lab_dataset/flow_aggregator.py        # autotest (verifica el fix de pkts_per_s)
~/iot-venv/bin/python 01_lab_dataset/make_synthetic_dataset.py # regenera CSV sintéticos
~/iot-venv/bin/python 03_realtime_ae/train_ae.py               # reentrena artifacts
~/iot-venv/bin/python 03_realtime_ae/evaluate_ae.py            # AUC sintético (plomería, NO resultado)

# 5. Servicio + dashboard (dos terminales)
~/iot-venv/bin/python 03_realtime_ae/service_flask.py          # terminal A
curl -s 127.0.0.1:8080/health                                  # terminal B -> model_loaded:true
~/iot-venv/bin/python 03_realtime_ae/test_predict.py           # normal->false, synflood->true
# abrir http://127.0.0.1:8080/ en el navegador para ver el dashboard
```

Si el Paso 4/5 pasa, el pipeline ML está sano y puedes ir a la Fase B (datos reales).

---

## 5. Fase B — capturar datos REALES del ESP32 (implementar TODOs y correr)

Orden estricto (implementa el TODO de cada archivo antes de correrlo). `sudo` en captura por permisos.

```bash
# A. Ventana SOLO-normal (para entrenar el AE)
~/iot-venv/bin/python 01_lab_dataset/generate_normal.py --minutes 3   # terminal A (tráfico benigno)
sudo ~/iot-venv/bin/python 01_lab_dataset/capture_agent.py --mode collect --duration 200  # terminal B

# B. Ventana con ATAQUES (para el test; con generate_normal de fondo)
~/iot-venv/bin/python 01_lab_dataset/generate_normal.py --minutes 3   # terminal A
sudo ~/iot-venv/bin/python 01_lab_dataset/capture_agent.py --mode collect --duration 200  # terminal B
~/iot-venv/bin/python 01_lab_dataset/simulate_attacks.py --attack all # terminal C (intensidad moderada)

# C. Etiquetar, exportar (CON held-out §3), reentrenar y evaluar con datos REALES
~/iot-venv/bin/python 01_lab_dataset/label_flows.py
~/iot-venv/bin/python 01_lab_dataset/export_dataset.py      # dataset_normal (train) + dataset_test (disjunto)
~/iot-venv/bin/python 03_realtime_ae/train_ae.py
~/iot-venv/bin/python 03_realtime_ae/evaluate_ae.py         # ESTE es el AUC real (probablemente < sintético)

# D. Demo en vivo
~/iot-venv/bin/python 03_realtime_ae/service_flask.py                     # terminal A
sudo ~/iot-venv/bin/python 01_lab_dataset/capture_agent.py --mode live    # terminal B
# abrir dashboard y lanzar:
~/iot-venv/bin/python 01_lab_dataset/simulate_attacks.py --attack synflood
# ESPERADO: el score cruza el umbral durante el ataque y baja al parar -> captura de pantalla
```

---

## 6. Verificación de conectividad (los 4 eslabones — el ESP32 NO habla con Flask)

Recuerda: el ESP32 solo responde HTTP; la laptop sniffea y llama al Flask. Comprueba cada eslabón:
1. **ESP32 vivo:** `curl http://192.168.156.137/status` devuelve JSON (y `/metrics` si lo añadiste).
2. **Captura ve tráfico:** el agente imprime flujos; en paralelo `tshark -i wlan0 host 192.168.156.137`.
3. **Agente→Flask:** `curl 127.0.0.1:8080/health` = ok; `SELECT count(*) FROM events` crece.
4. **Dashboard:** aparecen puntos por SSE; el pico cruza el umbral durante el ataque.

---

## 7. Recordatorios (no romper el rigor)

- El AUC 0.9996 es **plomería sobre datos sintéticos**, NO un resultado. El resultado honesto es el de
  la Fase B, y probablemente será más bajo — eso es correcto, no un fallo.
- El umbral se fija sobre validación benigna, **nunca** mirando el test.
- Intensidad de ataques MODERADA (ya fijada en `simulate_attacks.py`) para no reiniciar el ESP32.
- `venv` fuera de la carpeta Sync; PCAP/DB grandes tampoco deben sincronizarse a Windows.
- Rellena la sección "LO QUE DUDO / NO PUDE IMPLEMENTAR" del REPORT con lo que quede pendiente.
