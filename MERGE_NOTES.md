# IOT_merge — notas del merge (2026-07-05)

Esta carpeta es **`iot_V2` (validado end-to-end con datos reales del ESP32) como base**, más las
mejoras gráficas que faltaban. Se hizo **sin correr entrenamiento** (los artifacts validados de V2
se conservan tal cual). Solo se verificó estructura/sintaxis del código.

## Qué es la base (copiado de iot_V2, SIN modificar)

Todo el pipeline validado de V2, incluyendo lo que lo hace correcto y que **no se tocó**:

- **Entrenamiento y partición** (los puntos que V2 ya tenía bien y que las otras plantillas no):
  - `01_lab_dataset/export_dataset.py`: **held-out por tiempo** (frontera = primer
    `attack_windows.ts_start`) + split **70/30** del benigno, `leak_attack_in_train=0`.
    (La plantilla `iot-ae-ids_V3` usaba un split 90/10 aleatorio; **se descartó** en favor del de V2.)
  - `03_realtime_ae/train_ae.py`: AE solo-normal, `StandardScaler` solo-train, umbral P99 sobre
    validación benigna. **No se re-entrenó** — se conservan `artifacts/{modelo.pt, scaler.pkl,
    umbral.json (τ=1.882), meta.json}` y `evaluate_report.json` de V2.
- **Servicio y datos**: `service_flask.py` con WAL, `/predict` con `src_ip`, `/metrics/by_client`;
  `db_schema.sql` con `events.src_ip` + índice; `capture_agent.py` con handlers SIGTERM/`_PredictWorker`;
  `flow_aggregator.py` con piso `MIN_DUR_S`; `config.py` (ESP32 10.42.0.98, `wlo1`, timeout 12 s).
- CSVs reales (`dataset_normal.csv` 127, `dataset_test.csv` 6055), `traffic.db`, tests y toda la
  documentación de V2.

## Qué se modificó (solo 1 archivo de V2)

**`03_realtime_ae/templates/dashboard.html`** — se conservó el diseño V2 (series por `src_ip` con
paleta azul/rojo/verde + tabla `by_client` vía `/metrics/by_client`) y se corrigió solo la
visualización, que en V2 seguía en escala lineal:

| Cambio | Antes (V2) | Ahora (IOT_merge) | Por qué |
|---|---|---|---|
| Eje Y | `beginAtZero: true` (lineal) | `type: 'logarithmic'` | Scores normales (~0.4–1.8) vs ataque (63–1500) se veían como "rayas" pegadas a 0 |
| Ventana | `maxPoints = 200` | `800` | Ver un ataque completo sin que se recorte |
| Render | `chart.update()` | `chart.update('none')` | No re-animar en cada evento SSE (fluidez bajo flood) |
| Score en log | `s.data.push(ev.score)` | `Math.max(ev.score, 1e-3)` | El eje log no admite 0/negativos |

Nada más de V2 fue tocado (ni `train_ae`, ni `export_dataset`, ni el AE, ni el esquema).

## Qué se agregó (código nuevo, no modifica nada de V2)

**`04_analysis/throughput_figure.py`** — portado de la plantilla `iot-ae-ids_V3`. V2 no lo tenía y
calculaba el throughput con SQL manual (ver `FLUJO_END_TO_END.md` §1.6 y problema #18). Lee la
tabla `flows` (que V2 sí tiene: `src_ip`, `in/out_pkts`, `in/out_bytes`, `ts_*`) y `attack_windows`;
genera la figura de dos usuarios (atacante sube / cliente normal cae) con las ventanas de ataque
sombreadas. Uso:

```bash
python3 04_analysis/throughput_figure.py --db 01_lab_dataset/traffic.db --win 5
# -> 04_analysis/throughput_clientes.png
```

## Verificación hecha (sin ejecutar entrenamiento)

- Sintaxis OK en los 16 `.py` (todos parsean; cero `NotImplementedError`).
- Dashboard: `logarithmic` presente, `beginAtZero` eliminado de las opciones, `maxPoints=800`,
  `update('none')`, y la paleta por `src_ip` + `/metrics/by_client` intactos.
- `throughput_figure.py` solo consulta tablas que existen en el esquema de V2.

## Pendientes conocidos (heredados de V2, no resueltos aquí)

1. **AE posiblemente infra-entrenado** (pérdida casi plana en 60 épocas): no se tocó porque pediste
   no re-entrenar. Si se quiere, comparar el AUC contra el baseline trivial ‖x_std‖².
2. **Outliers del ESP32** con score ~10⁸ en `events` (flujos de respuesta muy cortos): se marcan
   como anomalía; documentado como caveat, no filtrado.
3. **`events.pkts_per_s`**: el dashboard V2 no la usa; el panel de throughput vive en post-hoc
   (`throughput_figure.py` sobre `flows`), así que no hace falta el `ALTER TABLE`.

## Números validados de V2 (referencia, no re-calculados)

AUC-ROC 0.869 · AUC-PR 0.9985 (baseline 0.9899, lift 1.01×) · τ=1.882 (P99) · portscan 100% ·
synflood 99.9% · httpflood 4.7% · FPR 4.9% (n=61) · train_rows 127.
