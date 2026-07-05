# IOT_merge — IoT AE-IDS (detección de anomalías en un ESP32 con Autoencoder)

Este proyecto detecta ataques contra un nodo IoT HTTP (ESP32) usando un **Autoencoder entrenado
solo con tráfico normal**. La laptop actúa como Access Point, captura el tráfico del ESP32, lo
convierte en flujos estilo NetFlow, calcula el error de reconstrucción del AE y marca como anomalía
todo lo que supera un umbral. Un dashboard en vivo muestra los scores por cliente y el impacto de
un ataque sobre el throughput del cliente normal.

`IOT_merge` es la versión validada `iot_V2` (entrenamiento y partición correctos) más el dashboard
rico de 3 paneles y la figura de throughput. El detalle de qué vino de dónde está en
`MERGE_NOTES.md`.

---

## Cómo funciona (arquitectura en 3 capas)

El proyecto se divide en tres capas que se comunican por archivos, base de datos y HTTP — nunca por
estado en memoria. El contrato de datos (`config.FEATURE_COLS`, 11 features en orden fijo) y el
esquema SQL están congelados.

**Capa 1 — construir el dataset (`01_lab_dataset/`).** `capture_agent.py` hace sniff pasivo con
Scapy sobre la interfaz del AP y filtra el tráfico del ESP32. `flow_aggregator.py` agrupa los
paquetes en flujos por 5-tupla con timeout y deriva las 11 features (puertos, protocolo, duración,
bytes/paquetes por sentido, flags TCP, `pkts_per_s`, `bytes_per_pkt`). `simulate_attacks.py` lanza
los ataques (synflood, httpflood, portscan) y registra la ventana temporal exacta de cada uno.
`label_flows.py` etiqueta cada flujo por solape temporal con esas ventanas (ground truth por
construcción). `export_dataset.py` exporta dos CSV con **held-out por tiempo**: el benigno anterior
al primer ataque va a entrenamiento (split 70/30), y los ataques más el benigno posterior van a
test; así el AE nunca ve ataques ni reusa filas (`leak_attack_in_train = 0`).

**Capa 2 — el nodo víctima (`02_esp32_integration/`).** Solo el firmware del ESP32 (endpoints
`/info`, `/status`, `/wot`). No ejecuta ML; es el objetivo de los ataques.

**Capa 3 — modelo y servicio (`03_realtime_ae/`).** `train_ae.py` entrena el AE **solo con
`dataset_normal.csv`**, ajusta el `StandardScaler` solo con ese train y fija el umbral τ (P99 del
error de reconstrucción sobre una validación benigna, sin mirar el test). `evaluate_ae.py` reporta
AUC-ROC (métrica titular), AUC-PR con baseline y lift, y la detección por familia. `service_flask.py`
carga los artifacts una vez, expone `POST /predict` (calcula el score de un flujo), `GET /stream`
(SSE en vivo), `GET /metrics/by_client` (agregado por `src_ip`) y sirve el dashboard.

**Análisis (`04_analysis/`).** `throughput_figure.py` genera, desde `traffic.db`, la figura de dos
usuarios: durante el ataque la curva del atacante sube y la del cliente normal cae (atenuación).

El AE es diminuto (11→32→16→**4**→16→32→11, ~1967 parámetros): entrena en segundos en CPU, apto
para el escenario edge.

---

## El modelo, y su relación con el notebook de Kaggle

El mismo Autoencoder existe en dos lugares, con el mismo contrato de features y la misma lógica
anti-fuga:

- **Aquí (`iot_V2` / `IOT_merge`)** es el sistema **en vivo y real**: entrena con el tráfico
  capturado del ESP32 y sirve la inferencia en tiempo real por Flask.
- **En Kaggle (`AE_ESP32_paper_style.ipynb`, en la carpeta del proyecto)** es la **reproducción
  offline estilo paper** (Sharmila & Nagapadma 2023): toma los mismos `dataset_normal.csv` (127) y
  `dataset_test.csv` (6055), reentrena el AE bajo el mismo protocolo y genera las tablas y figuras
  del informe (Tabla 5-like de error por feature, Tabla 7-like de umbral × métrica, scatter en
  escala log, desglose por familia, estudio de varianza con 5 semillas).

Números reales de esa corrida (de los CSV en `ouput_kaggle/results (3)/AE_ESP32_output/`, que son
la fuente de verdad — no citar de memoria):

- **AUC-ROC = 0.8725** con el score MSE (el MAE es peor, 0.80); **0.876 ± 0.006** entre 5 semillas —
  la métrica titular, estable.
- Detección por familia al umbral de operación de la corrida, **τ = 1.286** (P99 de la validación
  benigna): **synflood 99.9 %, portscan 100 %, httpflood 31.3 %** [IC 29.5–33.3], y FPR benigno
  9.8 % (6/61).
- En la fila del umbral **desplegado τ = 1.882**: TPR global 62.6 %, **FPR 4.9 %** (3/61), MCC 0.395.
- **httpflood es muy sensible al umbral**: entre semillas su recall va de 29 % a 69 % (por eso no se
  reporta un solo número, sino el rango). Es la familia difícil por diseño (imita tráfico legítimo).

Dos advertencias que dejan los CSV para el informe: `ae_history.csv` muestra que el **AE quedó
infra-entrenado** (la pérdida solo baja de 8.28 a 7.89 en 60 épocas, sin activar el early stopping),
y `tabla5_like_re_por_feature.csv` muestra que `dst_port` y `tcp_flags` (casi constantes en benigno)
concentran ratios de error de 10⁴–10⁸ → posible atajo por puertos, pendiente la ablación sin esas
features. Los paneles del dashboard usan el mismo formato visual que las figuras del notebook
(escala logarítmica), para que lo que se ve en vivo y lo que va al informe sean coherentes.

En resumen: el dashboard es la demostración *aplicada* del detector; el notebook de Kaggle es su
análisis *reproducible* con las métricas estilo paper. Son el mismo modelo sobre los mismos datos.

---

## Uso

### Requisitos (una vez)

Ubuntu con WiFi en modo AP, un ESP32 con el firmware del lab, y:

```bash
sudo apt install -y python-is-python3 python3-venv sqlite3 tshark nmap hping3 apache2-utils wireshark-common network-manager
cd IOT_merge && python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
sudo setcap cap_net_raw,cap_net_admin=eip $(readlink -f $(which python3))   # captura sin sudo
```

`config.py` debe tener `ESP32_IP = "10.42.0.98"` y `CAPTURE_IFACE = "wlo1"`.

### Levantar el AP y el ESP32

```bash
nmcli device wifi hotspot ifname wlo1 ssid iot-lab password "claveLab123"
sudo ip addr add 10.42.0.50/24 dev wlo1                 # alias IP para el atacante
curl --noproxy '*' -s http://10.42.0.98/status          # el ESP32 responde JSON
```

### En cada terminal nueva

```bash
cd IOT_merge && source .venv/bin/activate
export no_proxy="127.0.0.1,localhost,10.42.0.0/24"; export NO_PROXY="$no_proxy"
```

### Construir el dataset (capa 1) — usa dos terminales, ver la nota más abajo

```bash
sqlite3 01_lab_dataset/traffic.db < 01_lab_dataset/db_schema.sql   # crear la BD (una vez)

# Terminal A (captura):
python 01_lab_dataset/capture_agent.py --mode collect --duration 300
# Terminal B (tráfico normal, y luego los ataques):
python 01_lab_dataset/generate_normal.py --minutes 5
python 01_lab_dataset/simulate_attacks.py --attack all

python 01_lab_dataset/label_flows.py
python 01_lab_dataset/export_dataset.py         # -> dataset_normal.csv + dataset_test.csv
```

### Entrenar y evaluar (capa 3)

```bash
python 03_realtime_ae/train_ae.py      # -> artifacts/{modelo.pt, scaler.pkl, umbral.json, meta.json}
python 03_realtime_ae/evaluate_ae.py   # -> evaluate_report.json
```

### Demo en vivo — UN solo comando

En lugar de abrir el servicio, la captura y el tráfico en tres terminales, usa el orquestador:

```bash
chmod +x run_demo.sh
./run_demo.sh 90 synflood     # 90 s: servicio + captura + tráfico normal + synflood a mitad
./run_demo.sh                 # 60 s solo con tráfico normal
```

Abre `http://127.0.0.1:8080/`. El script deja logs en `/tmp/demo_*.log` y limpia todos los procesos
al terminar. (Equivalente manual: `service_flask.py`, `capture_agent.py --mode live` y
`generate_normal.py` cada uno en su terminal.)

### Figura de throughput para el informe

```bash
python 04_analysis/throughput_figure.py --db 01_lab_dataset/traffic.db --win 5
# -> 04_analysis/throughput_clientes.png
```

---

## Sobre las "dos terminales" (confirmación)

Sí: capturar y generar tráfico son **dos procesos concurrentes** — `capture_agent` es un sniffer
pasivo que escucha en bucle, y `generate_normal` / `simulate_attacks` producen el tráfico que ese
sniffer debe ver. Por eso el flujo manual usa dos terminales. No es un defecto, es la naturaleza de
un sniffer. Lo que sí se puede es **lanzarlos juntos desde un comando** mandando procesos al fondo
con `&`: eso es exactamente lo que hace `run_demo.sh` para la demo. Para construir el dataset (capa 1)
conviene mantenerlos separados solo por control fino de las ventanas de ataque, pero también podría
automatizarse con un `run_phase_b.py` (esquema propuesto en `FLUJO_END_TO_END.md`).

---

## Qué muestra el dashboard

- **Panel 1 — score por flujo vs umbral (escala log):** normal en azul bajo la línea τ, anomalías
  en naranja muy por encima. La escala logarítmica es clave: en lineal, los scores normales (~1) y
  los de ataque (~1000) se aplastan y se ven como "rayas".
- **Panel 2 — histograma de log10(score):** separación de las poblaciones normal vs anomalía con τ
  marcado (el mismo diagnóstico de las figuras del notebook de Kaggle).
- **Panel 3 — throughput por cliente:** pkts/s por `src_ip` en ventanas de 5 s; durante el ataque la
  curva del atacante sube y la del cliente normal cae.
- **Tabla por cliente:** eventos, anomalías, tasa y score medio agregados por `src_ip`.

---

## Limitaciones (declararlas en el informe)

Prueba de concepto: 127 flujos benignos de entrenamiento, 61 benignos de test, una sola red. El
umbral es una estimación con incertidumbre ancha (FPR entre 4.9 % y 9.8 % según el τ; n = 61) y el
recall de httpflood oscila 29–69 % entre semillas. El HTTP flood suave es difícil por diseño (imita
tráfico legítimo); synflood y portscan se detectan casi perfecto. Reportar **por familia** con
**AUC-ROC** como métrica principal (0.876 ± 0.006), no el TPR global ni el MCC (distorsionados por la
prevalencia extrema del test, 98.99 %). Fuente de todos estos números: los CSV en
`ouput_kaggle/results (3)/AE_ESP32_output/`.
