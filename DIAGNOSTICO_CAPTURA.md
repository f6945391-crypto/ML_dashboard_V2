# Diagnóstico — synflood missing + prevalencia alta del test (CHECKPOINT 2)

> Causa raíz CONFIRMADA leyendo `capture_agent.py`. Lo guardado NO se malogra (DB, código y `.md`
> persisten en disco/sync). Los flujos synflood simplemente nunca se escribieron; se recuperan
> re-capturando con los arreglos de abajo. Retomar desde aquí.

## Causa raíz (confirmada en el código)

`capture_agent.run()` escribe flujos a la DB SOLO en dos momentos:
1. `pop_expired()` — cuando un flujo supera `config.FLOW_TIMEOUT_S = 60 s` de inactividad.
2. `flush_all()` — al terminar el `sniff` normalmente (por `duration` o Ctrl-C).

Y el `try/except` solo captura `KeyboardInterrupt`, **NO `SIGTERM`**. Por tanto:
- El synflood dura ~6-8 s, pero sus flujos quedan **abiertos** (esperando el timeout de 60 s).
- Si el proceso muere por `kill`/`pkill`/zombie (SIGTERM), **no llega a `flush_all`** → todos los
  flujos abiertos (synflood + benigno de esa ventana) **se pierden**.
- Eso explica "la captura dejó de escribir durante httpflood" y el synflood ausente.

## Arreglos (código pequeño, en este orden)

1. **Manejar señales en `capture_agent`** → flush antes de salir. Al inicio de `run()`:
   ```python
   import signal
   def _graceful(*_):
       raise KeyboardInterrupt   # reusa el flush_all que ya existe tras el sniff
   signal.signal(signal.SIGTERM, _graceful)
   signal.signal(signal.SIGINT,  _graceful)
   ```
   (o mover el `flush_all` a un `finally`). Así `kill`/`pkill` cierran con flush, sin perder flujos.

2. **Timeout de flujo corto para captura de ataques.** `config.FLOW_TIMEOUT_S = 60` es demasiado
   para ventanas de ~1 min. Bajar a **10-15 s** (o pasarlo por flag) para que los flujos de ataque
   cierren solos y se escriban aunque el proceso termine poco después.

3. **Flush periódico (opcional, robustez extra).** Cada ~10 s, forzar `pop_expired(now)` o escribir
   parciales, para no depender del final.

4. **Un solo `capture_agent` a la vez.** Antes de cada corrida: `pkill -f capture_agent; sleep 1`;
   verificar `pgrep -f capture_agent` = vacío. Con el arreglo #1, el pkill flushea antes de morir.

5. **Capturar cada ataque en su PROPIA ventana corta y aislada** (portscan / httpflood -c5 /
   synflood), en vez de una secuencia larga donde un ataque mata al siguiente. Patrón por familia:
   matar zombies → arrancar captura (`--duration 40`) → lanzar 1 ataque → esperar → la captura cierra
   sola con flush.

## Arreglo del split (prevalencia alta del test)

Hoy el held-out por tiempo manda TODO el benigno de la Ventana A a train; solo el benigno de fondo
durante los ataques va a test (por eso 18 benignos → prevalencia 98.56 %). Mejor:
- En `export_dataset.py`, dividir el benigno de la Ventana A **temporalmente**: p. ej. primer 70 % →
  train, último 30 % → test (sigue siendo held-out: el benigno de test es posterior al de train).
  Todos los ataques → test. Así el test tiene una masa sana de benigno sin depender del tráfico de
  fondo. Mantener `split_mode="time"` y `leak_attack_in_train==0`.

## Recomendación sobre las 3 opciones del CHECKPOINT 2

- **Opción 1 (avanzar con lo que hay): NO como resultado final.** 18 benignos en test hacen el FPR
  puro ruido, y falta el synflood (la familia más volumétrica). Sirve solo para confirmar que el
  BLOQUE 3 corre end-to-end, no para el informe.
- **Opción 2 (corrida solo synflood): parche.** Recupera synflood pero no arregla la prevalencia ni
  la causa raíz; se repetiría el problema.
- **Opción 3 (diagnosticar/arreglar): SÍ, y es rápido** porque la causa ya está identificada arriba.
  Aplicar arreglos #1 y #2 (pocas líneas), re-capturar las 3 familias en **ventanas aisladas** (#5),
  y arreglar el split. Con eso el dataset queda completo (3 familias + benigno suficiente) y
  defendible → BLOQUE 3.

## Estado que persiste (no se pierde)
- `traffic.db`: 344 benign (train, limpios) + test parcial (portscan/httpflood). Reutilizable.
- Todo el código de V2 y los `.md`. Config con la red del AP.
- Los flujos synflood NO existían en disco (se perdieron en memoria) → nada que recuperar, solo
  re-capturar.

## Al retomar
1. `pkill -f capture_agent; pgrep -f capture_agent` (que quede vacío).
2. Aplicar arreglos #1 y #2, y el del split.
3. Re-capturar Ventana A (si querés más volumen) + las 3 familias en ventanas aisladas.
4. CHECKPOINT 2: 3 familias presentes, prevalencia razonable, leak=0, src_ip atacante distinto.
