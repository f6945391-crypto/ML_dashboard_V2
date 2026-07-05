# SETUP_RED_AP — Red aislada para el ESP32 con la laptop como AP (uplink por Ethernet)

> Resuelve el conflicto "levantar el AP mata Internet": la laptop toma **Internet por Ethernet** y
> usa el **WiFi integrado como AP** para el ESP32. Así MiniMax se mantiene online durante toda la
> Fase B, y la red del ESP32 queda controlada por la laptop (el flood llega directo al nodo → la
> métrica de impacto es creíble). Complementa `README_V2.md §2.1`.

## 0. Idea en una línea

```
Internet  ──(cable)──►  eth0 (laptop)  ──NAT──►  wlan0 en modo AP  ──WiFi──►  ESP32
                         (MiniMax vive)          (captura aquí)
```

## 1. Requisitos y verificación previa

```bash
# 1) Ethernet conectado y con Internet (debe ser la ruta por defecto)
ip route | grep default            # -> default via ... dev eth0/enpXsX
ping -c2 8.8.8.8                    # Internet OK por cable

# 2) El WiFi soporta modo AP
iw list | grep -A10 "Supported interface modes"   # debe listar  * AP

# 3) Nombre real de las interfaces
ip -brief link                     # anota el nombre WiFi (wlan0/wlp2s0) y Ethernet (eth0/enpXsX)
```
Si `iw list` NO muestra `* AP`, el WiFi integrado no sirve como AP → usar un dongle USB WiFi que sí
lo soporte (mismo procedimiento, cambiando el nombre de interfaz).

## 2. Levantar el AP (elige UNA vía)

### Vía A — NetworkManager (recomendada, sin instalar nada)
```bash
nmcli device wifi hotspot ifname wlan0 ssid iot-lab password "claveLab123"
# El AP queda en 10.42.0.1/24 y comparte el Internet del cable. El ESP32 tomará 10.42.0.x por DHCP.
nmcli connection show --active       # verifica que 'Hotspot' está activo y eth0 sigue conectado
```
Para bajar el AP luego: `nmcli connection down Hotspot` (o `nmcli radio wifi off/on`).

### Vía B — create_ap (paquete linux-wifi-hotspot), más control
```bash
sudo apt install -y linux-wifi-hotspot
# AP compartiendo el Internet del cable (ESP32 con Internet, no molesta):
sudo create_ap --no-virt wlan0 eth0 iot-lab claveLab123
#   --no-virt  = usa wlan0 directo (la captura será en wlan0, no en una interfaz virtual)
# Alternativa AP SIN Internet para el ESP32 (más aislado; la laptop igual mantiene Internet por eth):
#   sudo create_ap --no-virt --no-internet wlan0 iot-lab claveLab123
```

> Nota: NetworkManager puede pelearse con `create_ap` por el control de wlan0. Si create_ap avisa,
> marca la interfaz como no gestionada (`nmcli device set wlan0 managed no`) y reintenta. Con la
> Vía A esto no aplica.

## 3. Conectar el ESP32 a la nueva red

1. `idf.py menuconfig` → *Example Connection Configuration* → SSID `iot-lab`, contraseña `claveLab123`.
2. `idf.py build flash monitor`. En el log, anota la **IP** que le asigna el AP (o consúltala con
   `curl http://<ip>/status`). Con la Vía A será `10.42.0.x`; con create_ap, `192.168.12.x` por
   defecto.
3. Confirma alcance desde la laptop:
   ```bash
   ping -c2 <IP_ESP32>
   curl -s http://<IP_ESP32>/status
   ```

## 4. Actualizar `config.py`

```python
ESP32_IP      = "10.42.0.x"   # la IP real que tomó el ESP32 en el AP
CAPTURE_IFACE = "wlan0"       # la interfaz del AP (la que ve el tráfico del ESP32)
```

## 5. Segundo cliente (métricas por `src_ip`, Fase 5)

Alias de IP en la interfaz del AP, en la MISMA subred que dé el AP:
```bash
sudo ip addr add 10.42.0.50/24 dev wlan0     # ajusta a la subred real del AP
# cliente normal  -> IP principal (curl normal)
# cliente atacante-> fuerza esa IP de origen:
#   sudo hping3 -a 10.42.0.50 -S -p 80 -i u2000 -c 3000 <IP_ESP32>
#   nmap -S 10.42.0.50 -e wlan0 -sT -p 1-1024 <IP_ESP32>
#   curl --interface 10.42.0.50 http://<IP_ESP32>/info
```
Las métricas por cliente salen de agrupar `flows.src_ip` / `events.src_ip`. (La IP NO es feature del AE.)

## 6. Verificación de que TODO coexiste (antes de capturar)

```bash
ping -c2 8.8.8.8            # (1) Internet por cable sigue OK  -> MiniMax vive
curl -s http://<IP_ESP32>/status   # (2) ESP32 alcanzable por el AP
sudo tcpdump -i wlan0 host <IP_ESP32> -c 5   # (3) la captura ve tráfico del ESP32
```
Si los tres pasan, corre la Fase B (captura → ataques → etiquetado → re-train → demo) con MiniMax
online por Ethernet. El flood llega directo al ESP32 (sin AP intermedio que lo absorba).

## 7. Errores comunes

- **Se cae Internet al levantar el AP:** el default route quedó por WiFi. Verifica `ip route`; debe
  ser por `eth0`. Reconecta el cable / prioriza la métrica de eth.
- **El ESP32 no toma IP:** revisa SSID/clave en menuconfig; mira los leases del AP
  (`journalctl -u NetworkManager` o la salida de create_ap).
- **La captura no ve nada:** confirma `CAPTURE_IFACE` = interfaz del AP y permisos de captura
  (`sudo` o `setcap cap_net_raw+ep $(readlink -f $(which python3))`).
- **`iw list` sin `* AP`:** el chip no soporta AP → dongle USB WiFi.
