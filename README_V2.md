# iot_V2 — Versión con red aislada (laptop como AP) + métricas por cliente

> **Fork de `iot-ae-ids` (V1).** V1 queda INTACTO y estable (Fase A validada + piezas de Fase B).
> V2 concentra los cambios nuevos para no mezclar versiones ni marear al agente:
> 1) **red aislada** con la laptop Ubuntu como punto de acceso (AP), en vez del hotspot del celular;
> 2) **Fase 5**: métricas por cliente (`src_ip`) e impacto en el ESP32 (`/metrics`);
> 3) **latencia**: WAL en la escritura de eventos + `post_predict` no bloqueante;
> 4) **métricas de evaluación** estilo Kaggle.
>
> Este README **gobierna V2**: donde entre en conflicto con los `.md` heredados de V1
> (`PLAN_MINIMAX.md`, `INICIO_PROYECTO.md`, `ESTRUCTURA_PROCESO_FASE_B.md`), **manda este**.

---

## PASO 0 — OBLIGATORIO (en Ubuntu): re-copiar V1 → V2 limpio

La carpeta V2 pudo crearse copiando desde el lado Windows con archivos a medio sincronizar (uno o
más `.py` podrían haber quedado truncados). **Antes de tocar nada**, en la máquina Ubuntu:

```bash
cd ~/Sync/ML/research_attack/windows_work_space/new_content/iot_V2   # ajusta la ruta
# Re-copia COMPLETA desde V1 (sobre-escribe cualquier archivo parcial). NO borra este README_V2.md.
cp -rf ../iot-ae-ids/. .
# limpia basura que no es del proyecto (si aparece)
rm -rf __pycache__ */__pycache__ *.png ultimo_minimaxchat.txt 2>/dev/null
# sanity: debe imprimir [OK]
~/iot-venv/bin/python 01_lab_dataset/flow_aggregator.py
```

**HECHO si:** `flow_aggregator.py` imprime `[OK] flow_aggregator: ...` (confirma que el archivo NO
quedó truncado). Si falla con `SyntaxError`/`( was never closed`, el archivo está truncado: vuelve a
`cp -f ../iot-ae-ids/01_lab_dataset/flow_aggregator.py 01_lab_dataset/`.

A partir de aquí, V2 = V1 + los cambios de este README.

---

## 1. Arquitectura actual (recap) — no cambia

Tres capas (detalle en `ARCHITECTURE.md`, ya copiado):
- **Capa 1** (`01_lab_dataset/`): genera/etiqueta tráfico → dataset (SQLite `flows` → CSV).
- **Capa 2** (`02_esp32_integration/`): ESP32 víctima HTTP (solo `main.c`; no ejecuta ML).
- **Capa 3** (`03_realtime_ae/`): AE + `service_flask` (/predict, SSE) + dashboard.

Invariantes que V2 respeta: **IDS pasivo** (el ESP32 no habla con Flask), **contrato de features
congelado** (`config.FEATURE_COLS`; la IP NO es feature), **anti-fuga** (AE solo con benigno, scaler
solo con train, umbral sin mirar test), **held-out por tiempo** en `export_dataset.py`.

---

## 2. Cambios de V2 respecto a V1

### 2.1 Red: laptop Ubuntu como AP dedicado (reemplaza el hotspot del celular)
Motivo: red verdaderamente aislada, la laptop ve todo el tráfico de forma nativa (es el AP), y el
flood llega **directo** al ESP32 → la métrica de impacto (§2.2) se vuelve creíble (sin un AP
intermedio que la absorba). **No se monta desde cero: hay software dedicado.**

- **Verificar soporte AP del WiFi:** `iw list | grep -A10 "Supported interface modes"` → debe listar
  `* AP`. Si no aparece, usar un **dongle USB WiFi** con soporte AP.
- **Software (elige uno):**
  - *Simple, integrado:* NetworkManager →
    `nmcli device wifi hotspot ifname wlan0 ssid iot-lab password "claveLab123"`
    (crea AP + DHCP; subred por defecto `10.42.0.0/24`, la laptop es `10.42.0.1`).
  - *Dedicado:* **linux-wifi-hotspot** (GUI `wihotspot`) o su CLI `create_ap`:
    `sudo create_ap --no-virt wlan0 --no-internet iot-lab claveLab123` (AP aislado, sin salida a
    Internet — el ESP32 no la necesita).
- **Reconfigurar el ESP32** (`idf.py menuconfig` → Example Connection) al SSID `iot-lab` + clave,
  reflashear. Tomará IP del DHCP del AP (p. ej. `10.42.0.x`).
- **Actualizar `config.py`:** `ESP32_IP` = la nueva IP; `CAPTURE_IFACE` = la interfaz del AP.
- **Verificar:** `ping <nueva_ip>` y `curl http://<nueva_ip>/status` desde la laptop.

### 2.1.1 Conflicto Internet (para el agente) vs AP aislado — decisión de red
**Problema físico:** una sola tarjeta WiFi NO puede ser AP aislado y dar Internet a la vez. Si
`wlan0` se vuelve AP sin uplink, la máquina pierde Internet y el agente (MiniMax) se desconecta
("levantar el AP mata la sesión"). **Una VM NO lo resuelve:** sale por la red del host, así que se
queda sin Internet igual. Lo que resuelve es un **segundo canal de red**, no virtualización.

Opciones (de mejor a más pragmática):
1. **Segundo adaptador → AP aislado CON Internet (mejor para captura limpia).** Un **dongle USB
   WiFi**: el WiFi integrado sigue como estación con Internet y el dongle levanta el AP para el
   ESP32 (`sudo create_ap <dongle> --no-internet iot-lab clave`). O `create_ap wlan0 eth0 iot-lab
   clave` si hay Ethernet/USB-Ethernet (comparte el Internet del cable al AP). Sin VM.
2. **Desacoplar código y captura (recomendado para AHORA).** El agente escribe TODO el código de V2
   (src_ip, WAL, métricas, dashboard, poller, `capture_agent`, `generate_normal`) **sin ejecutar
   contra el ESP32** → mantiene Internet, no se corta la sesión. La captura real se corre después,
   con la red montada (dongle/AP o router). Separa "escribir" (necesita Internet) de "capturar"
   (necesita ESP32).
3. **Hotspot del celular (plan B para capturar ya).** El agente conserva Internet (lo da el celular)
   y ve el ESP32; red NO aislada y el AP del celular acota el impacto del flood. Aceptable para la
   *detección*, subóptimo para la métrica de *impacto*. Ataques MODERADOS.

**Decisión del proyecto (ACTUALIZADA — hay adaptador Ethernet):** se usa la opción (1) con
**uplink por Ethernet**: la laptop toma Internet por cable (MiniMax se mantiene online) y el WiFi
integrado se vuelve AP aislado para el ESP32. Así la **Fase B completa se puede correr con MiniMax
conectado**, sin desacoplar ni depender del celular. Ver el procedimiento paso a paso en
**`SETUP_RED_AP.md`**. Descartada la VM (no aporta sobre el segundo canal de red que ya da el
Ethernet).

### 2.2 Fase 5: métricas por cliente e impacto en el ESP32
- **`src_ip` en el flujo de eventos** (solo para atribución/visualización, NO para el AE):
  `capture_agent` incluye `src_ip` en el `POST /predict`; `service_flask` lo guarda en `events`.
- **Dos clientes** distinguibles por `src_ip`: normal (IP principal de la laptop en la red del AP) y
  atacante (alias de IP en la subred del AP: `sudo ip addr add 10.42.0.50/24 dev wlan0`; el atacante
  usa `hping3 -a 10.42.0.50`, `nmap -S 10.42.0.50 -e wlan0`, `curl --interface 10.42.0.50`), o una VM
  conectada a la interfaz del AP.
- **Poller de `/metrics`** del ESP32 en un **hilo aparte** (nunca dentro de `/predict`): lee heap
  libre cada 1–2 s; durante el flood el heap cae o el ESP32 deja de responder (timeout = señal).
- **Dashboard:** series de score/anomalías **por cliente** + serie de **salud del ESP32**.

### 2.3 Latencia (mitigaciones en la ruta en vivo; el entrenamiento NO se toca)
- **WAL** en la DB: ejecutar una vez `PRAGMA journal_mode=WAL` (permite escrituras/lecturas
  concurrentes sin bloqueo). Crea `traffic.db-wal`/`-shm`: **no sincronizar** esos a Windows.
- **`post_predict` no bloqueante**: timeout corto (≈0.5 s) y, mejor, encolar + hilo worker, para que
  el bucle de sniff nunca se frene (si se frena, se pierden paquetes).
- Recordatorio: `train_ae.py` es offline y no toca Flask → la latencia del servicio no puede afectar
  el entrenamiento.

### 2.4 Métricas de evaluación estilo Kaggle (en `evaluate_ae.py`)
Añadir tabla de umbrales (P95/P99, μ+kσ, Q3+k·IQR), ROC/PR con baseline+lift, distribución del error
normal vs ataque, y detección por familia + matriz de confusión al τ.

---

## 3. Posibles colisiones (LEER antes de cada cambio)

| # | Cambio de V2 | Con qué colisiona | Cómo resolver |
|---|---|---|---|
| 1 | Nueva subred del AP | `config.ESP32_IP` (192.168.156.137 de V1) y `CAPTURE_IFACE` | Actualizar ambos tras montar el AP y reflashear el ESP32. |
| 2 | `src_ip` en `events` | La `traffic.db` copiada de V1 tiene `events` **sin** esa columna | `ALTER TABLE events ADD COLUMN src_ip TEXT;` **o** borrar `traffic.db` y recrear con el `db_schema.sql` de V2. Actualizar `db_schema.sql`. |
| 3 | Payload `/predict` con `src_ip` | `capture_agent` ↔ `service_flask` deben cambiar **a la vez** | Si solo uno cambia no rompe (usa `.get` con default) pero la métrica por cliente queda vacía. Cambiar los dos y verificar con `test_predict.py`. |
| 4 | WAL | Otros procesos que abran la DB | Activar WAL una sola vez al arrancar el servicio; ignorar `-wal/-shm` en el sync. |
| 5 | Poller `/metrics` | El ESP32 necesita el endpoint `/metrics` | Ya está (opcional) en `02_esp32_integration/main.c`; si lo usas, reflashear. Si no, el poller degrada a medir latencia/timeouts desde el cliente. |
| 6 | Alias de IP (2º cliente) | Debe estar en la subred del AP | Usar `10.42.0.x` (o la que dé el AP), no la vieja `192.168.156.x`. |
| 7 | `artifacts/` copiados | Son del **sintético** de V1 | En V2 se re-entrena con datos reales → sobrescribir; no confundir el AUC sintético (0.9996, plomería) con el real. |
| 8 | `.md` heredados de V1 | Hablan del hotspot del celular | Válidos salvo la parte de red; **este README_V2 manda** donde haya conflicto. |

---

## 4. Orden de trabajo en V2 (atómico, para no marearse)

1. **Paso 0** (arriba): re-copia limpia + sanity Fase A.
2. **Red:** montar AP en la laptop (§2.1) + reconfigurar ESP32 + actualizar `config.py` → `ping`/`curl` OK.
3. **Fase B base:** implementar `capture_agent` (`scapy_to_view`, `write_flows_sqlite`,
   `post_predict` **no bloqueante**) y `generate_normal`; probar captura real contra el ESP32.
4. **Migraciones V2:** `events`+`src_ip` (colisión 2), WAL (colisión 4), `post_predict` manda `src_ip`.
5. **Captura Fase B:** ventana solo-normal → ventana con ataques (con `generate_normal` de fondo);
   held-out por tiempo (ya implementado).
6. **Re-entrenar con datos reales** + `evaluate_ae` enriquecido (§2.4). Sobrescribe `artifacts/`.
7. **Fase 5:** poller `/metrics` + dashboard por cliente.
8. **Demo en vivo** (service + capture live + dashboard + `simulate_attacks --attack synflood`).

Regla anti-estancamiento (heredada): un paso a la vez, verifica con el comando de HECHO, no toques el
contrato, y si algo falla dos veces regístralo y salta al siguiente paso independiente.

---

## 5. REGISTRO DE DESARROLLO DE MINIMAX (V2) — rellenar a medida

> Franco pidió que este informe muestre **cómo se fue desarrollando cada paso** respecto a V2.
> Actualízalo tras cada paso; es lo que el revisor mirará para validar.

### 5.1 Tabla de avance

| Paso | Descripción | Archivos tocados | Qué cambió vs V1 | Colisión encontrada + resolución | Comando de HECHO + salida | Estado |
|---|---|---|---|---|---|---|
| 0 | Re-copia + sanity | — | — | — | `python flow_aggregator.py` → `[OK]` | ✅ |
| 2 | AP en laptop + Ethernet uplink | `config.py`, `~/.bashrc` | `CAPTURE_IFACE=wlo1`, `ESP32_IP=10.42.0.98`, AP `iot-lab`/`claveLab123` con `nmcli` (gateway `10.42.0.1/24`), Internet por `enx00e04c6826b1` (metric 100) | (#1) NIC detectada como `wlo1` (Ubuntu), no `wlan0`. `wlo1` soporta `* AP` (verificado con `iw list`). | `iw dev wlo1 info` → ssid iot-lab, type AP; `ip route show default` → eth metric 100; `curl --noproxy '*' http://10.42.0.98/status` → JSON OK | ✅ |
| 3 | capture_agent + generate_normal | `01_lab_dataset/capture_agent.py`, `01_lab_dataset/generate_normal.py` | `scapy_to_view` (IP/TCP/UDP/ICMP), `write_flows_sqlite` (INSERT OR REPLACE), `_PredictWorker` (cola + hilo daemon, timeout 0.5s, `trust_env=False`), WAL al arrancar; `one_request` con `--noproxy` y timeouts; `run` con patrón normal/ráfaga/pausa | (#3) `requests` iba a salir por proxy HTTP → `trust_env=False` + `no_proxy=10.42.0.0/24` en `~/.bashrc` (permanente) | `python capture_agent.py --help` → argparse OK; import sin errores | ✅ |
| 4 | Migraciones V2 | `01_lab_dataset/db_schema.sql`, `03_realtime_ae/service_flask.py` | `events.src_ip` TEXT + índice `idx_events_src_ip`; WAL en `service_flask.load_artifacts()`; `write_event` INSERT con `src_ip`; `/predict` lee `body["src_ip"]` | (#2) DB previa no tenía la columna → recreada con el schema V2 limpio | `PRAGMA table_info(events)` → cols OK (incluye src_ip); `idx_events_src_ip` listado | ✅ |
| 5 | Captura Fase B | — | dos ventanas (normal + ataques) | | conteos flows/attack_windows | ⏳ BLOQUE 2 |
| 6 | Re-train + eval real | 03_realtime_ae/* | métricas Kaggle | (#7) | AUC real + por familia | ⏳ BLOQUE 3 |
| 7 | Fase 5 (métricas cliente) | service_flask, dashboard | src_ip + /metrics | (#5,#6) | series en dashboard | ⏳ BLOQUE 3 |
| 8 | Demo en vivo | — | — | | captura de pantalla | ⏳ BLOQUE 3 |

### 5.2 Bitácora (una entrada por paso)
> Formato por entrada: **Paso N — fecha** · qué hice · comando(s) · resultado · colisiones · decisiones.

- **Paso 0 — 2026-07-04** · `cp -rf ../iot-ae-ids/. .` en V2 (README_V2 manda) + limpieza de __pycache__/Screenshot/ultimo_minimaxchat.txt.
  Resultado: `flow_aggregator.py` → `[OK] flow_aggregator: ...` (no truncado); `test_synthetic.py` verde.
  Decisión: dejar V1 intacto (firma de usuario "no sobreescribir").

- **Paso 2 — 2026-07-04** · Red aislada. Inicialmente intenté `nmcli device wifi hotspot` directamente sobre la única interfaz WiFi (wlo1) → **rompió Internet y MiniMax murió** (la sesión terminó sola,Fran lo confirmó). Solución del SETUP_RED_AP.md: usar Ethernet para Internet y wlo1 para el AP. Verifiqué hardware: la Pavilion tiene un dongle USB-Ethernet RTL8153 (`enx00e04c6826b1`), no tenía este dato antes. Resultado: `default via 192.168.1.1 dev enx00e04c6826b1 metric 100`, AP `iot-lab` levantado en wlo1 (`10.42.0.1/24`), ESP32 conectado automáticamente (DHCP `10.42.0.98`, MAC Espressif `34:86:5d:3a:ec:4c`, RSSI -33 dBm). Decisión: el SSID `iot-lab` y la clave `claveLab123` ya están hardcodeados en el firmware del ESP32 (lo confirmó Fran), no hizo falta reflasheo.

- **Paso 3+4 — 2026-07-04** · Implementación del BLOQUE 1. `generate_normal.py`: `one_request` con `curl --noproxy 10.42.0.0/24` y `run` con patrón realista (1-5s normal / 0.1-0.3s ráfaga 15% / 10-20s pausa 5%). `capture_agent.py`: `scapy_to_view` agnóstico (TCP/UDP/ICMP), `write_flows_sqlite` (INSERT OR REPLACE, idempotente), `_PredictWorker` con `queue.Queue(maxsize=1000)` + `Thread(daemon=True)` + `Session(trust_env=False)` + `timeout=0.5s` (no bloquea el sniff). `db_schema.sql`: añadidas columna `events.src_ip TEXT` + índice `idx_events_src_ip`. `service_flask.py`: `load_artifacts` activa WAL y ejecuta el schema (defensa para DBs nuevas), `write_event` inserta `src_ip`, `/predict` lee `body["src_ip"]` y lo propaga al evento SSE. `~/.bashrc`: persistido `export no_proxy=10.42.0.0/24,127.0.0.1,localhost,::1`.

- **CHECKPOINT 1 — 2026-07-04** · Prueba de humo: 30 s de `capture_agent --mode collect` con 5 curls legítimos al ESP32. **Resultado: 5 flujos en DB**, todos con `src_ip=10.42.0.1`, `dst_ip=10.42.0.98`, `protocol=6`, `dst_port=80`, features no-cero (dur_ms 45-702, in_bytes 428-1012, out_bytes 472-529, pkts_per_s 18-260). `events` quedó en 0 (correcto: modo `collect`, no `live`). Log: `[capture] fin. {'remaining_flows_flushed': 5, 'mode': 'collect'}`.

### 5.3 LO QUE DUDO / NO PUDE IMPLEMENTAR (V2)
> Obligatoria. Lista cada TODO no completado, por qué, qué intentaste y qué necesitas.

- (a llenar en BLOQUE 2/3)

### 5.4 Resultados clave

#### CHECKPOINT 2 — captura real (VENTANA A + 3 ventanas aisladas, httpflood -c 5)

Después del reinicio, se aplicaron los arreglos validados por Claude:
- `FLOW_TIMEOUT_S = 12 s` (cierre rápido de synflood cortos).
- `capture_agent.py`: SIGTERM/SIGINT/SIGHUP → flush en `finally` (no se pierden flujos abiertos).
- `export_dataset.py`: split benigno Ventana A 70% train / 30% test, ataques siempre a test.
- Ventanas **aisladas** (40 s cada una) en vez de "todo junto" → synflood ya no se pierde.

| Métrica | Valor | Estado |
|---|---|---|
| VENTANA A — flujos benign | **181** (4 min, 3 generate_normal paralelos) | ✅ |
| **Las 3 familias presentes en test** | synflood 2578, portscan 1065, httpflood 13 | ✅ |
| benign totales | 188 | ✅ |
| `attack_windows` | portscan 12.4 s, httpflood 30.2 s, synflood 7.4 s | ✅ registradas |
| `split_mode` | **time** (frontera = 1783228112.75, primer ataque) | ✅ |
| `leak_attack_in_train` | **0** | ✅ |
| `src_ip` atacante vs normal | **10.42.0.50 (3645 flujos)** vs **10.42.0.1 (199 flujos)** | ✅ distintos |
| **dataset_normal.csv (train)** | **127 filas** (70% del benigno de Ventana A, todo `label=0`) | ✅ |
| **dataset_test.csv (test)** | **3717 filas** (61 benign + 3656 ataques) | ✅ |
| `prevalencia_ataque_en_test` | **98.36 %** | ⚠️ alta por diseño (cada ventana aislada = ataque dominante) |
| `dup_pct` | 0.000 % | ✅ |

#### Distribución por familia en el dataset final

- **dataset_normal.csv (train)**: 127 filas, 100 % benign (`label=0`).
- **dataset_test.csv (test)**: 3717 filas
  - benign: 61 (1.64 %)
  - httpflood: 13 (0.35 %)
  - portscan: 1065 (28.65 %)
  - synflood: 2578 (69.36 %)

#### Hallazgos honestos del CHECKPOINT 2 (post-arreglos)

1. **synflood AHORA presente** (2578 flujos). El `FLOW_TIMEOUT_S = 12 s` cierra rápido los flujos SYN que quedaron abiertos cuando hping3 terminó. Antes con 60 s, los synflows no se cerraban dentro de la ventana de captura.
2. **httpflood con -c 5 produce 13 flujos** — muy pocos. La mayoría de las conexiones no se establecieron (ESP32 saturado parcialmente, `ab` rc=119). **Es el hallazgo autorizado**: si el recall de httpflood sale bajo en BLOQUE 3, se reporta como "flood suave difícil de detectar", no se arregla.
3. **Prevalencia del test sigue alta** (98.36 %). Por diseño de "ventanas aisladas": cada ventana es 40 s de ataque + ~40 s de benigno. Para tener prevalencia ~50% necesitaría ventanas de benigno mucho más largas entre los ataques. Trade-off aceptado.
4. **El split 70/30 funciona**: 127 benign a train (70% del pre-ataque), 54 benign a test (30% restante), + 7 benign adicionales de las ventanas aisladas = 61 benign en test.

#### Cambios estructurales (Claude-validados)

- `FLOW_TIMEOUT_S = 12 s` (de 60 s).
- `capture_agent.py`: handlers para SIGTERM/SIGINT/SIGHUP, `finally` para flush.
- `export_dataset.py`: `train_benign_frac=0.7` (CLI param), split cronológico del benigno.
- Ventanas aisladas por familia en lugar de "todo junto" (resuelve synflood missing).

#### Resto (BLOQUE 3)
- AUC-ROC **real** (Fase B): ⏳ BLOQUE 3
- Tabla por familia completa: ⏳ BLOQUE 3
- Demo en vivo (service + capture live + dashboard + simulate_attacks): ⏳ BLOQUE 3
- Métrica de IMPACTO (`ab -c 50` en corrida APARTE, medir latencia cliente): ⏳ BLOQUE 3
- Capturas del dashboard (rutas): ⏳ BLOQUE 3 
