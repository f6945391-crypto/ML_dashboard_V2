# INFORME DE VALIDACIÓN — IoT AE-IDS (a rellenar por el agente)

> Copia este archivo a `INFORME_VALIDACION.md` y complétalo a medida que ejecutas `PLAN_MINIMAX.md`.
> El objetivo es que un revisor externo valide el flujo end-to-end SIN tener que re-ejecutar todo:
> por eso pega comandos, salidas reales y capturas. Sé honesto con lo que NO pasó.

## 0. Metadatos
- Fecha de ejecución:
- Máquina de ejecución (CPU/RAM/GPU, SO):
- Versión de Python y de paquetes clave (`pip freeze | grep -E "torch|scikit|scapy|flask"`):
- IP del ESP32 usada / interfaz de captura:

## 1. Estado de los pasos (marca cada uno)

| Paso | Descripción | Estado (OK / PENDIENTE / BLOQUEADO) | Comando de HECHO ejecutado | Resultado |
|---|---|---|---|---|
| 0 | Entorno | | | |
| 1 | Base de datos | | | |
| 2 | flow_aggregator | | | |
| 3 | Test sintético capa 1 | | | |
| 4 | Dataset sintético | | | |
| 5 | ae_model | | | |
| 6 | train_ae | | | |
| 7 | evaluate_ae (sintético) | | | |
| 8 | service + dashboard (sintético) | | | |
| 9 | Captura real | | | |
| 10 | Ataques reales | | | |
| 11 | Dataset real + re-train + eval | | | |
| 12 | Demo en vivo | | | |

## 2. Resultados con datos SINTÉTICOS (Fase A)
- AUC-ROC (Paso 7): 
- ¿El POST /predict distinguió normal vs ataque? (Paso 8): 
- Pega aquí la salida de `evaluate_report.json` (sintético):

```
(pegar)
```

## 3. Resultados con datos REALES del ESP32 (Fase B)
- Nº de flujos capturados (total / benigno / ataque):
- % de duplicados reportado por export_dataset:
- AUC-ROC (real):
- Tabla de detección por familia (pegar de evaluate_report.json):

```
(pegar: benign=FPR, synflood, httpflood, portscan = tasa de detección)
```

- Umbral usado (método y valor, de `umbral.json`):

## 4. Demo en vivo (Paso 12)
- ¿El score cruzó el umbral durante el ataque y bajó después? (sí/no):
- Captura(s) de pantalla del dashboard (adjuntar archivo / ruta):
- (Opcional) ¿`/metrics` del ESP32 mostró caída de heap durante el flood?

## 5. Bloqueos y desviaciones (SÉ HONESTO)
> Cualquier paso BLOQUEADO: pega el error textual, el comando, y qué intentaste. Si estructuraste
> algo distinto al scaffold (pero con los mismos frameworks), explícalo aquí para que el revisor lo
> valide.

- 

## 6. Autoevaluación del flujo
- ¿El pipeline corre end-to-end (captura → flujo → AE → veredicto → dashboard)? 
- ¿El AE se entrenó SOLO con tráfico normal (sin fuga de ataques)? 
- ¿El umbral se fijó sin mirar el test? 
- ¿Qué ataque se detecta peor y por qué (hipótesis)? 
- Limitaciones observadas (volumen de datos, realismo del tráfico normal, sesgo de una sola red):
