#!/usr/bin/env bash
# run_demo.sh — DEMO en vivo con UN solo comando (evita las dos terminales manuales).
#
# Lanza en background: servicio Flask + captura live + tráfico normal, y opcionalmente un ataque.
# Al terminar (Ctrl+C o fin del tiempo) limpia todos los procesos.
#
# Uso:
#   ./run_demo.sh                 # 60 s de demo con tráfico normal (abre nada, tú abres el navegador)
#   ./run_demo.sh 90 synflood     # 90 s y lanza un synflood a mitad de camino
#   ./run_demo.sh 90 httpflood
#
# Requisitos: artifacts entrenados (03_realtime_ae/artifacts/), AP activo, ESP32 asociado,
#             venv activado y setcap aplicado (captura sin sudo). Ver README.md §Requisitos.
set -u
cd "$(dirname "$0")"

DUR="${1:-60}"
ATAQUE="${2:-}"

export no_proxy="127.0.0.1,localhost,10.42.0.0/24"
export NO_PROXY="$no_proxy"

PIDS=()
cleanup() {
  echo; echo "[demo] limpiando procesos…"
  for p in "${PIDS[@]:-}"; do kill "$p" 2>/dev/null; done
  pkill -f "service_flask.py" 2>/dev/null
  pkill -f "capture_agent.py" 2>/dev/null
  pkill -f "generate_normal.py" 2>/dev/null
  echo "[demo] listo."
}
trap cleanup EXIT INT TERM

echo "[demo] 1/3 servicio Flask + dashboard  ->  http://127.0.0.1:8080/"
python3 03_realtime_ae/service_flask.py > /tmp/demo_service.log 2>&1 &
PIDS+=($!)
sleep 3
curl -s 127.0.0.1:8080/health && echo

echo "[demo] 2/3 captura live (sniff -> /predict)"
python3 01_lab_dataset/capture_agent.py --mode live > /tmp/demo_capture.log 2>&1 &
PIDS+=($!)
sleep 1

echo "[demo] 3/3 tráfico normal de fondo"
python3 01_lab_dataset/generate_normal.py --minutes "$(echo "$DUR/60" | bc -l)" > /tmp/demo_normal.log 2>&1 &
PIDS+=($!)

echo "[demo] Abre http://127.0.0.1:8080/  —  corriendo ${DUR}s"
if [ -n "$ATAQUE" ]; then
  sleep "$(( DUR / 3 ))"
  echo "[demo] lanzando ataque: $ATAQUE"
  python3 01_lab_dataset/simulate_attacks.py --attack "$ATAQUE"
  sleep "$(( DUR - DUR / 3 ))"
else
  sleep "$DUR"
fi
# cleanup lo dispara el trap EXIT
