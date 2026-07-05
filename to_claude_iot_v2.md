## ✅ Setup V2 listo para Fase B

| Cosa | Estado |
|---|---|
| AP `iot-lab` levantado en `wlo1` | ✅ `10.42.0.1/24` |
| Internet por Ethernet `enx00e04c6826b1` | ✅ `192.168.1.92/24` (default route, metric 100) |
| ESP32 conectado al AP | ✅ IP `10.42.0.98`, MAC `34:86:5d:3a:ec:4c`, RSSI `-33 dBm` |
| `config.py` V2 actualizado | ✅ `ESP32_IP=10.42.0.98`, `CAPTURE_IFACE=wlo1` |
| HTTP `/status`, `/info`, `/wot`, `/hello` | ✅ responden 200 |
| `/metrics` | ⚠️ 404 (endpoint no implementado en el firmware — opcional según README_V2 §3 colisión 5) |
| Proxy HTTP de la laptop | ⚠️ Bloquea `curl` por defecto — usar `--noproxy '*'` o añadir `10.42.0.0/24` a `no_proxy` |
| MiniMax (esta sesión) sigue viva | ✅ Internet OK |

**Detalle:** la laptop tiene un proxy HTTP configurado (`no_proxy=127.0.0.1,localhost,::1`) que hace que `curl` y `requests` salgan a Internet aunque llames a `10.42.0.98`. Voy a tener que usar `--noproxy '*'` o actualizar `no_proxy` para que el `capture_agent` y el `poller` funcionen bien.

## Próximos pasos del plan V2 (README_V2 §4)

- **Paso 3** — Implementar `capture_agent.py` (scapy_to_view, write_flows_sqlite, post_predict no bloqueante) + `generate_normal.py`.
- **Paso 4** — Migraciones: `src_ip` en `events`, WAL, payload `/predict`.
- **Paso 5** — Captura real (Ventana A solo-normal + Ventana B con ataques).
- **Paso 6** — Re-entrenar AE con datos reales + métricas Kaggle.
- **Paso 7** — Poller `/metrics` + dashboard por cliente.
- **Paso 8** — Demo en vivo + capturas.

Es mucho trabajo. ¿Sigo con todo el plan completo, o querés que vaya paso por paso con tu confirmación entre cada uno?
