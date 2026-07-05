# Capa 2 — Integración ESP32 (solo `main.c`)

## Qué es y qué NO es

El ESP32 es el **nodo víctima HTTP** del lab L6. **No ejecuta ML** (no cabe el AE; ver
`ARCHITECTURE.md` §6-7). Su único rol es servir los recursos HTTP para que la laptop genere tráfico
normal contra ellos y lance ataques, mientras captura pasivamente.

**Importante (restricción de Franco):** esto es un proyecto **ESP-IDF**, no se genera como cualquier
framework. Aquí se entrega **solo `main.c`** como esqueleto; el resto del proyecto (CMakeLists,
`idf_component.yml`, sdkconfig, componente `protocol_examples_common`) es el que **ya tienes del
L6** y no se toca.

## Cómo integrarlo

1. Parte del proyecto ESP-IDF del L6 que ya compila y conecta por WiFi.
2. Sustituye/mergea el `main/main.c` con el esqueleto de esta carpeta (`main.c`). El esqueleto
   conserva los handlers del L6 (`/info`, `/status`, `/wot`, `/hello`, `/echo`, `/ctrl`) y añade,
   **opcionalmente**, un handler `/metrics` que ayuda a la demo (ver abajo).
3. Ajusta WiFi en `menuconfig` (SSID/clave) como en el L6.
4. `idf.py build flash monitor`. Anota la IP que reporta `/status` → ponla en `config.py` (`ESP32_IP`).

## Lo único nuevo respecto al L6: endpoint `/metrics` (OPCIONAL pero recomendado)

Expone en JSON el heap libre y el nº de sockets/conexiones activas del propio ESP32. Sirve para
**evidenciar la saturación** durante el ataque desde el lado del nodo (correlaciona con lo que ve el
AE): cuando lanzas el SYN/HTTP flood, el heap cae y las conexiones se agotan. Es una fuente extra de
validación para el informe (el nodo "sufre" y el AE lo "ve" a la vez).

> Si `/metrics` complica la compilación, es descartable: el sistema funciona sin él porque la señal
> principal la aporta la captura pasiva en la laptop. Márcalo como mejora, no como bloqueante.

## Ataques que recibirá (desde la laptop, no desde aquí)

`synflood` (hping3), `httpflood` (ab sobre `/info`), `portscan` (nmap). El firmware no hace nada
especial ante ellos: simplemente responde hasta saturarse, y esa saturación es parte del fenómeno.

## Límites conocidos

`CONFIG_LWIP_MAX_SOCKETS=10` por defecto → el nodo se satura con floods moderados. Es esperado.
Mantén intensidades moderadas (ver `simulate_attacks.py`) para no forzar reinicios.
