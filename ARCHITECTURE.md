# Arquitectura de Software — IoT AE-IDS (detección de anomalías con Autoencoder)

> Sistema de detección de anomalías de red para un nodo IoT (ESP32 HTTP del lab L6), con un
> Autoencoder entrenado **solo con tráfico normal propio** y servido fuera de banda desde la laptop.
> Este documento define la arquitectura; `PLAN_MINIMAX.md` define los pasos de implementación.

## 1. Decisiones fijadas (contrato — NO cambiar sin avisar)

| Decisión | Valor | Razón |
|---|---|---|
| Detector | **Autoencoder (AE)** entrenado solo en tráfico normal | Menor latencia por flujo, simple de servir en vivo |
| Paradigma | **IDS pasivo (out-of-band)**, NO cortafuegos inline | El ESP32 no puede ejecutar ML; inline lo saturaría (ver §6) |
| Dónde corre el AE | **Laptop** (host sensor + servicio) | ESP32 solo es el nodo víctima HTTP |
| Dataset | **Generado propio** por captura, no NetFlow | El entorno no es el de NF-ToN-IoT; se aprende esta red |
| Almacenamiento | **SQLite** en operación, export a **CSV** para entrenar | Consultable y con escritura continua; CSV = foto reproducible |
| Dashboard | **Flask + SSE + Chart.js** | Un solo servicio Python, sin Node, ligero en la Pavilion |
| Ataques de la demo | **SYN flood, HTTP GET flood, port scan** (volumétricos, fáciles) | Son los detectables con más facilidad y los típicos en IoT |
| Fuera de alcance | slowloris, fuerza bruta lenta | Baja señal en features agregadas; se documentan como límite |

## 2. Las tres capas (separación estricta)

```
┌──────────────────────────────────────────────────────────────────────────┐
│  CAPA 1 — LABORATORIO / DATASET            (01_lab_dataset/)               │
│  Genera y etiqueta el tráfico. Produce el CSV/SQLite de entrenamiento.     │
│                                                                            │
│   [tráfico normal]  curl/navegador ─┐                                      │
│   [ataques]  nmap/hping3/ab ────────┤                                      │
│                                     ▼                                      │
│   capture_agent.py  (sniff pasivo, Scapy) ── paquetes                      │
│                                     ▼                                      │
│   flow_aggregator.py  (5-tupla + timeout) ── flujos                        │
│                                     ▼                                      │
│   SQLite: tabla flows  ──  label_flows.py (cruza attack_windows) ── etiqueta│
│                                     ▼                                      │
│   export_dataset.py ──► dataset_normal.csv  (solo benigno, para entrenar)  │
│                    └──► dataset_test.csv    (benigno+ataque, para validar) │
└──────────────────────────────────────────────────────────────────────────┘
                                     │  dataset_normal.csv
                                     ▼
┌──────────────────────────────────────────────────────────────────────────┐
│  CAPA 3 — AE EN TIEMPO REAL + DASHBOARD    (03_realtime_ae/)               │
│                                                                            │
│   train_ae.py  (offline) ─► artifacts/{modelo.pt, scaler.pkl, umbral.json} │
│                                     ▼                                      │
│   service_flask.py                                                         │
│     • POST /predict   (features de flujo → {anomaly, score})               │
│     • GET  /stream    (SSE: empuja cada evento al dashboard)               │
│     • GET  /          (sirve templates/dashboard.html)                     │
│     • escribe cada veredicto en SQLite: tabla events                       │
│                                     ▼                                      │
│   dashboard.html (Chart.js): error de reconstrucción vs umbral en vivo     │
└──────────────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────────────┐
│  CAPA 2 — INTEGRACIÓN ESP32                (02_esp32_integration/)         │
│  Nodo víctima HTTP (lab L6). SOLO se edita main.c. No ejecuta ML.          │
│  Aporta superficie de ataque realista + endpoint /metrics opcional.        │
└──────────────────────────────────────────────────────────────────────────┘
```

Las capas se comunican por **archivos/DB y HTTP**, nunca por estado compartido en memoria:
capa 1 → capa 3 vía `dataset_normal.csv`; agente de captura en vivo → servicio vía `POST /predict`;
servicio → dashboard vía SSE. Esto permite que MiniMax implemente y pruebe cada capa por separado.

## 3. Contrato de datos (esquema único de features — congelado)

Toda la tubería usa exactamente estas columnas, en este orden. Es el análogo directo a las 10
features de NF-ToN-IoT, para reutilizar los notebooks AE/VAE del proyecto.

```
flow_id            TEXT   (hash de 5-tupla + t_inicio)   [no entra al modelo]
ts_start           REAL   epoch segundos                 [no entra al modelo]
src_port           INT
dst_port           INT
protocol           INT    (6=TCP,17=UDP,1=ICMP)
duration_ms        REAL
in_bytes           INT
out_bytes          INT
in_pkts            INT
out_pkts           INT
tcp_flags          INT    (OR acumulado)
pkts_per_s         REAL   (derivada)
bytes_per_pkt      REAL   (derivada)
iat_mean_ms        REAL   (derivada)
label              INT    (0=normal, 1=ataque)           [solo test; ground truth]
attack_family      TEXT   ('benign','synflood','httpflood','portscan')
```

Las 11 columnas entre `src_port` y `iat_mean_ms` son el **vector de entrada del AE** (`FEATURE_COLS`
en `config.py`). `flow_id`, `ts_start`, `label`, `attack_family` son metadatos.

## 4. Contrato de API del servicio (capa 3)

```
POST /predict
  body:  {"features": {"src_port":..., ..., "iat_mean_ms":...}}   # 11 claves de FEATURE_COLS
  resp:  {"anomaly": true|false, "score": <float>, "threshold": <float>, "flow_id": "..."}

GET /stream        → text/event-stream; cada evento: {"ts",score,threshold,anomaly,attack_family?}
GET /              → dashboard.html
GET /health        → {"status":"ok","model_loaded":true}
```

## 5. Artefactos del modelo (capa 3, generados por train_ae.py)

```
artifacts/modelo.pt      state_dict del AE (PyTorch)
artifacts/scaler.pkl     StandardScaler ajustado SOLO con tráfico normal
artifacts/umbral.json    {"metodo":"P99"|"mu+ksigma", "valor":<float>, "features":[...]}
artifacts/meta.json      {"latent_dim","epochs","train_rows","fecha","seed"}
```

## 6. Por qué IDS pasivo y no cortafuegos inline (justificación de diseño)

Un cortafuegos/IPS inline exigiría que el ESP32 espere el veredicto del AE antes de procesar cada
paquete. Es inviable: (a) el ESP32 no puede ejecutar el AE; (b) un ida-y-vuelta a la laptop por
paquete añade latencia y crea dependencia dura (si la laptop cae, el nodo se bloquea); (c) ese propio
camino es un punto de saturación que un DoS explota. Por eso el AE observa **fuera de banda** (sniff
pasivo) y, si se quiere acción, ésta se toma a nivel de red (bloquear IP en la laptop/router), nunca
dentro del endpoint. El sistema es un **IDS** (detecta), no un **IPS** (bloquea inline).

## 7. Nota de saturación del ESP32 (afecta la capa 1)

El `esp_http_server` corre sobre LWIP con `CONFIG_LWIP_MAX_SOCKETS=10` por defecto (~7 sockets útiles
para el httpd). Los ataques volumétricos lo saturan rápido — eso es esperado y **es la señal**. La
captura NO se ve afectada porque es pasiva (la laptop ve los paquetes aunque el ESP32 no responda).
Controlar la intensidad (rate-limit) para no reiniciar el nodo y tener ventana de captura suficiente.

## 8. Stack y dónde se instala

- **Laptop de ejecución (Ubuntu, la "otra computadora"):** Python 3.10+, PyTorch (CPU), scikit-learn,
  scapy/pyshark, Flask, numpy/pandas. `tshark`, `nmap`, `hping3`, `apache2-utils` (ab) por apt.
- **Este scaffold (Pavilion):** solo estructura y archivos; **no se instala nada aquí**.
- **ESP32:** ESP-IDF (proyecto del L6 ya existente); solo se edita `main.c`.
