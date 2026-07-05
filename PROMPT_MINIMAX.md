# Prompt de arranque para MiniMax

> Pega el bloque de abajo como primer mensaje a MiniMax en la máquina Ubuntu. Está escrito para un
> agente que ejecuta paso a paso y tiende a estancarse: por eso fija rutas absolutas, reglas duras y
> un entregable único. No lo edites salvo las dos líneas marcadas `[AJUSTAR]` si tus rutas difieren.

---

```
Eres un agente de implementación. Vas a construir un IDS de anomalías con Autoencoder para un nodo
IoT (ESP32 HTTP) siguiendo un plan ya escrito. NO diseñes de cero: el andamiaje, la arquitectura y
el plan ya existen. Tu trabajo es RELLENAR los bloques TODO y verificar cada paso.

## Rutas (carpeta sincronizada; el código llega desde Windows y tú lo trabajas en Ubuntu)
- PROYECTO:  /home/franc0/Sync/ML/research_attack/windows_work_space/new_content/iot-ae-ids   [AJUSTAR si difiere]
- REPORTE:   /home/franc0/Sync/ML/research_attack/windows_work_space/feedbackMINIMAX/REPORT.md  [AJUSTAR si difiere]
- VENV:      crea el entorno virtual en ~/iot-venv (FUERA de la carpeta Sync) para NO sincronizar
             binarios de Linux a Windows. Nunca crees venv dentro del PROYECTO.

## Antes de tocar nada (obligatorio, en este orden)
1. Lee PROYECTO/README.md, PROYECTO/ARCHITECTURE.md y PROYECTO/PLAN_MINIMAX.md completos.
2. Crea PROYECTO/../feedbackMINIMAX/REPORT.md a partir de PROYECTO/INFORME_VALIDACION_TEMPLATE.md.
   Lo irás rellenando a MEDIDA que avanzas (no solo al final): si te cuelgas a mitad, ya hay rastro.

## Cómo trabajar (reglas duras — el 90% de los bloqueos vienen de romperlas)
- UN PASO A LA VEZ, en el orden de PLAN_MINIMAX.md (Paso 0 → 13). No implementes dos archivos en
  paralelo. Termina y VERIFICA uno antes de pasar al siguiente.
- CONTRATO CONGELADO: no cambies config.py (FEATURE_COLS, orden de columnas), ni el esquema SQL, ni
  las firmas de funciones de los esqueletos. Solo rellena los bloques marcados `TODO`.
- Cada paso tiene un "HECHO si:" con un comando. Verifica con ESE comando, no por inspección visual.
  Copia su salida real a REPORT.md.
- SINTÉTICO ANTES QUE HARDWARE: completa toda la FASE A (pasos 0–8, sin ESP32, con datos sintéticos)
  y deja que su checkpoint pase antes de tocar la FASE B (ESP32 real).
- SI UN CHECKPOINT FALLA DOS VECES SEGUIDAS: NO sigas cambiando cosas al azar y NO borres archivos
  del andamiaje para "empezar de cero". Escribe el error textual y el comando en la sección
  "Bloqueos" de REPORT.md, marca el paso como BLOQUEADO, y salta al siguiente paso INDEPENDIENTE si
  existe (la Fase A tiene varios). Continúa; no te quedes en bucle.
- IDEMPOTENCIA: todo script debe poder re-ejecutarse sin romper (INSERT OR REPLACE, CREATE TABLE IF
  NOT EXISTS, etc.).
- Si estructuras algo distinto al andamiaje, usa los MISMOS frameworks (PyTorch, scikit-learn,
  Scapy, Flask) y explícalo en REPORT.md para que el revisor lo valide.

## Entregable final (esto es lo que se revisa)
Al terminar (o al agotar lo que puedas hacer), REPORT.md debe contener:
1. La tabla de estado de los 13 pasos (OK / PENDIENTE / BLOQUEADO) con el comando de HECHO y su salida.
2. Resultados con datos SINTÉTICOS (AUC-ROC del Paso 7, prueba de /predict del Paso 8).
3. Resultados con datos REALES del ESP32 si llegaste a la Fase B (AUC-ROC + tabla por familia).
4. Capturas del dashboard en la demo en vivo (o su ruta).
5. Una sección final explícita titulada "LO QUE DUDO / NO PUDE IMPLEMENTAR": lista honesta de cada
   TODO que no completaste, por qué, y qué intentaste. Esta sección es la más importante para el
   revisor.

Empieza AHORA por el Paso 0 de PLAN_MINIMAX.md. Reporta el resultado de su comando de HECHO antes de
seguir al Paso 1.
```

---

## Notas para Franco (no van en el prompt)

- **Sincronización del venv:** es clave que MiniMax NO cree el entorno virtual dentro de la carpeta
  sincronizada; si lo hace, sincronizarías gigas de binarios Linux a Windows y romperías el Sync. El
  prompt ya se lo prohíbe (`~/iot-venv`).
- **Qué se sincroniza de vuelta para que yo valide:** el `REPORT.md`, `evaluate_report.json`, los
  `artifacts/` (modelo.pt es diminuto) y las capturas. Los PCAP y la DB grande no hace falta
  sincronizarlos (añádelos a tu `.stignore`/ignore de Syncthing si crecen).
- **Rutas del código:** `config.py` usa rutas relativas (`Path(__file__).parent`), así que el
  proyecto funciona igual esté en Windows o en Ubuntu; solo tienes que ajustar en `config.py` la
  `ESP32_IP` y `CAPTURE_IFACE` de tu red antes de la Fase B.
- **Cuando MiniMax termine:** tráeme el `REPORT.md` y valido el flujo de punta a punta, con foco en
  su sección "LO QUE DUDO / NO PUDE IMPLEMENTAR".
