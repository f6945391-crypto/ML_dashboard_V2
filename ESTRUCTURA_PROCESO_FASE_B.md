# Estructura del proceso — Fase B (captura real, entrenamiento, operación y análisis por cliente)

> Documento de proceso para MiniMax y para el informe. Integra los 5 puntos acordados con Fran,
> la regla de la IP (atribución, no feature), el enriquecimiento de métricas estilo Kaggle, el
> segundo cliente (VM en Ubuntu) y las consideraciones de latencia de Flask. Complementa
> `INICIO_PROYECTO.md` (comandos) y `ARCHITECTURE.md` (diseño).

---

## 0. Principio rector (no romperlo)

Hay dos planos que NO se mezclan:
- **Detección** = lo que hace el AE, decidiendo por el *comportamiento del flujo*. **Nunca** usa la IP.
- **Atribución e impacto** = análisis por cliente (`src_ip`) y salud del ESP32. Es capa de
  visualización y medición, **encima** del AE, no dentro de él.

Si `src_ip` entrara como feature, el AE aprendería "IP del atacante = malo" y no generalizaría a un
atacante nuevo — la fuga que venimos evitando. La IP se guarda en `flows`, pero no está en
`config.FEATURE_COLS`.

---

## 1. Las cinco fases

### Fase 1 — Captura (crudo → SQLite), con dos clientes
Dos ventanas temporales (el held-out por tiempo depende de esto):
- **Ventana A — solo normal:** `generate_normal` corriendo, SIN ataques. Todo lo capturado es
  benigno → irá a `dataset_normal.csv` (train).
- **Ventana B — normal + ataques:** `generate_normal` de fondo (con volumen suficiente, ver §3) +
  `simulate_attacks`. Va a `dataset_test.csv` (test).

Dos clientes distinguibles por `src_ip`:
- **Cliente normal:** la laptop (su IP en la red del ESP32), tráfico legítimo (`curl`/navegador).
- **Cliente atacante:** una **VM en Ubuntu** (ver §5) con su propia IP, que lanza los ataques (y,
  si quieres, algo de tráfico benigno propio para el caso "cliente mixto").

Ambos golpean al mismo ESP32 (192.168.156.137). La captura pasiva de la laptop ve todo porque es
endpoint del tráfico. Se guarda **crudo** en `flows` (incluida `src_ip`, `dst_ip`).

### Fase 2 — Preprocesado determinista (al exportar/entrenar)
Regla dura: se guarda crudo; el preprocesado se aplica **al vuelo** y es **idéntico** en
entrenamiento e inferencia.
- Quitar del vector del modelo: `flow_id`, `ts_start`, IPs, `label`, `attack_family` (metadatos).
- `log1p` sobre `config.LOG_FEATURES` (colas largas).
- `StandardScaler` **ajustado SOLO con el train** y **reutilizado** en vivo (ya está: el scaler se
  serializa en `artifacts/scaler.pkl` y `service_flask.featurize` lo reusa). **Nunca** re-ajustar
  la normalización con datos de test o en vivo → sería fuga.
- Split **held-out por tiempo** (ya implementado en `export_dataset.py`): frontera = primer ataque.

### Fase 3 — Entrenamiento + MÉTRICAS (estilo Kaggle)
`train_ae.py` deja los `artifacts/`. `evaluate_ae.py` debe reportar, además del AUC-ROC:
- **Tabla de umbrales** (percentil P95/P99, μ+kσ, Q3+k·IQR) como el notebook AE — reusar esa lógica.
- **Curva ROC y PR** con baseline de prevalencia + lift.
- **Distribución del error de reconstrucción** normal vs ataque (histograma con la línea de τ).
- **Detección por familia** (synflood/httpflood/portscan) + matriz de confusión al τ operativo.
- **MCC, F2, balanced accuracy, FPR** (ya presentes).
El umbral se fija sobre validación benigna, **nunca** mirando el test.

### Fase 4 — Deploy de los pesos + operación
`service_flask.py` carga `artifacts/` UNA vez al arrancar (modelo **congelado**) y solo infiere.
El `capture_agent --mode live` cierra flujos y hace `POST /predict`. El modelo no se re-entrena en
vivo. Actualizar = re-entrenar offline y reemplazar `artifacts/` + reiniciar el servicio.

### Fase 5 — Análisis por cliente + impacto en el ESP32 (dashboard)
- **Por cliente (`src_ip`):** nº de anomalías, score medio, tasa de anomalía — agrupado por IP.
  Requiere que `capture_agent` incluya `src_ip` en el `POST /predict` y que `events` lo guarde
  (añadir columna `src_ip` a `events` y al INSERT).
- **Impacto en el ESP32:** un **poller** aparte consulta `GET /metrics` del ESP32 cada ~1-2 s y
  guarda heap libre / (des)conexión. Durante un flood el heap cae y/o el ESP32 deja de responder
  (timeout) — ese timeout **es** señal de saturación. Alternativa/complemento: medir latencia y
  tasa de éxito **desde cada cliente** (el propio `generate_normal`/atacante registra su RTT).
- **Dashboard:** dos series de score/anomalías (una por cliente) + una serie de "salud del ESP32"
  (heap o latencia). Así se ve el atacante disparando anomalías *y* degradando al nodo, mientras el
  cliente normal se mantiene bajo el umbral.

---

## 2. Consideraciones de LATENCIA de Flask (¿daña el flujo?)

**Respuesta corta: el entrenamiento NO corre riesgo.** `train_ae.py` es un proceso offline separado;
no toca Flask. La latencia del servicio solo puede afectar la *inferencia en vivo*, no el
entrenamiento. Son procesos y momentos distintos.

En el camino en vivo, el código actual (`service_flask.py`) es sano pero tiene **un punto a mejorar**:

1. **`write_event` abre una conexión SQLite nueva en CADA `/predict`** (`sqlite3.connect` + INSERT +
   commit por request). A tasa moderada va bien; bajo un **flood** (muchos flujos/seg) el I/O de
   disco por evento puede acumular latencia. Mitigaciones (elige una):
   - Activar **WAL** una vez al arrancar: `PRAGMA journal_mode=WAL` (permite lecturas/escrituras
     concurrentes sin bloqueo).
   - O una **cola de escritura + un hilo escritor** único (el `/predict` encola y responde; el hilo
     vacía a SQLite). Desacopla la respuesta del disco.
   - O **batch**: acumular N eventos y hacer un commit cada N o cada T segundos.
2. **El forward del AE es de microsegundos** (featurize + reconstruction_error en CPU) → despreciable.
3. **SSE `publish` es no bloqueante** (`put_nowait`, descarta si la cola llena) → no añade latencia.
4. **No hay escritor concurrente en la demo:** en `--mode live`, `capture_agent` hace `POST /predict`
   (NO escribe la tabla `flows`); solo el servicio escribe `events`. Así se evita el clásico
   "database is locked". (Si además corrieras captura en `collect` sobre la misma DB, activa WAL.)
5. **El que SÍ puede romper el flujo de captura:** si `capture_agent.post_predict` hace el POST
   **de forma síncrona dentro del callback de sniff**, un `/predict` lento **frena la captura** y se
   pierden paquetes. Regla al implementar `capture_agent` (aún TODO): `post_predict` con **timeout
   corto** (p. ej. 0.5 s) y, mejor, **desacoplado** (encolar el flujo y postear desde un hilo
   worker) para que el bucle de sniff nunca bloquee.
6. **El poller de `/metrics` (Fase 5) va en un hilo aparte**, nunca dentro de `/predict`, y con
   timeout corto (durante el flood el ESP32 puede no responder; trata el timeout como dato, no error).
7. **Servidor de desarrollo:** `app.run(threaded=True)` de Werkzeug basta para el testbed (1-2
   dashboards, carga moderada). No es "producción"; documentarlo así en el informe.

**Conclusión:** con WAL (o cola de escritura) y un `post_predict` no bloqueante, la inferencia en
vivo se sostiene sin dañar ni la captura ni —por diseño— el entrenamiento.

---

## 3. Segundo cliente (VM en Ubuntu) — cómo lograr dos `src_ip`

El requisito es que **ambos clientes aparezcan con IP distinta en la captura**. Opciones, de más
realista a más simple:

1. **VM con red en puente (bridged):** la VM obtiene su propia IP en la misma red del ESP32 → es un
   cliente independiente. **Caveat WiFi:** muchos adaptadores WiFi no permiten *bridging* de VM (el
   AP asocia una MAC por estación). Pruébalo; si la VM no obtiene IP en la subred 192.168.156.x, usa
   la opción 2.
2. **Alias de IP en la laptop (fallback robusto, siempre funciona):**
   `sudo ip addr add 192.168.156.200/24 dev wlan0`. Luego:
   - cliente normal → IP principal; tráfico con `curl` normal.
   - cliente atacante → fuerza la IP de origen: `hping3 -a 192.168.156.200 ...`,
     `nmap -S 192.168.156.200 -e wlan0 ...`, `curl --interface 192.168.156.200 ...`.
   Así tienes dos `src_ip` sin depender del bridging.
3. **Segundo equipo físico** si lo tienes: lo más limpio, sin caveats.

Sea cual sea, la métrica por cliente sale de agrupar `flows.src_ip` / `events.src_ip`.

**Nota de volumen (importante para que el test sea válido):** durante la Ventana B, mantén
`generate_normal` con suficiente tráfico benigno; si el test queda casi 100% ataques, la ROC/FPR
pierden sentido (necesitas una masa sana de benigno en el test).

---

## 4. Consideraciones insignia (recordatorios que no se negocian)

- **Anti-fuga:** el AE se entrena SOLO con benigno; el scaler se ajusta SOLO con train; el umbral se
  fija sin mirar el test; la IP no es feature.
- **El AUC real bajará** respecto al 0.9996 sintético (que es plomería). Eso es honesto, no un fallo.
- **Intensidad moderada** en los ataques (ya fijada) para no reiniciar el ESP32 antes de capturar.
- **venv fuera del Sync**; PCAP/DB grandes no se sincronizan a Windows.
- **Modelo congelado** en operación; actualizar = re-entrenar y reemplazar artifacts.

---

## 5. Tareas concretas derivadas (para MiniMax)

1. Implementar `capture_agent` (`scapy_to_view`, `write_flows_sqlite`, `post_predict` **no
   bloqueante con timeout**) y `generate_normal` — y **probarlos contra el ESP32 real** (ya
   alcanzable; el bloqueo de hardware desapareció).
2. Añadir `src_ip` al `POST /predict`, a la tabla `events` y a su INSERT (Fase 5).
3. Activar **WAL** en `write_event` (o cola de escritura) para sostener el flood.
4. Poller de `/metrics` del ESP32 en hilo aparte → serie de salud en el dashboard.
5. Enriquecer `evaluate_ae` con las métricas estilo Kaggle (§Fase 3).
6. Añadir al dashboard las series por cliente (`src_ip`) y la de salud del ESP32.
7. Documentar en el REPORT: split_mode=time, prevalencia del test, AUC real y por familia, y las
   capturas del dashboard mostrando el atacante cruzando el umbral + el heap del ESP32 cayendo.
