"""
test_synthetic.py — Verifica que FlowAggregator SEPARA flujos lentos de ráfagas de "ataque".

Qué comprueba:
  1) Un flujo "normal" lento (p. ej. ~5 paquetes en 5 s) produce pkts_per_s BAJO.
  2) Una "ráfaga tipo flood" (~15 paquetes en 0.1 s con misma 5-tupla + otro puerto) produce
     pkts_per_s ALTO.
  3) Las features quedan rellenas para TODOS los flujos.

No toca ni necesita el ESP32: solo PacketView sintéticos.
"""
from __future__ import annotations
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))
sys.path.append(str(Path(__file__).resolve().parent))

from flow_aggregator import FlowAggregator, PacketView  # noqa: E402


def flood_packets(host: str = "10.0.0.1", target: str = "10.0.0.2", n: int = 15, port: int = 80):
    """Ráfaga tipo SYN flood: n paquetes con MISMA 5-tupla en ~0.075 s (200 pps).
    Como comparten 5-tupla, deben agregarse en UN solo flujo con pkts_per_s muy alto.
    """
    return [
        PacketView(
            ts=i * 0.005,
            src_ip=host,
            dst_ip=target,
            src_port=55555,                  # misma src_port para que se acumulen
            dst_port=port,
            protocol=6,
            length=60,
            tcp_flags=0x02,                  # SYN puro
        )
        for i in range(n)
    ]


def normal_packets(host: str = "10.0.0.5", target: str = "10.0.0.2", n: int = 6):
    """Tráfico normal: 1 paquete/seg en MISMA 5-tupla -> 1 flujo con pkts_per_s bajo (~1.0).
    """
    return [
        PacketView(
            ts=i * 1.0,
            src_ip=host,
            dst_ip=target,
            src_port=33333,
            dst_port=80,
            protocol=6,
            length=300 + 30 * i,             # tamaños tipo navegador
            tcp_flags=0x18,                  # PSH-ACK
        )
        for i in range(n)
    ]


def main():
    agg = FlowAggregator(timeout_s=0.5)
    for p in normal_packets() + flood_packets():
        agg.add_packet(p)
    flows = agg.flush_all(now=10.0)

    # Esperamos EXACTAMENTE 2 flujos (uno normal lento, uno flood rápido)
    assert len(flows) == 2, f"esperaba 2 flujos, hay {len(flows)}: {[f['flow_id'] for f in flows]}"

    # 1) Todos los flujos tienen todas las features del contrato
    import config  # type: ignore
    for f in flows:
        for col in config.FEATURE_COLS:
            assert col in f, f"falta feature {col}"

    # 2) Identificar slow vs fast
    pps = sorted(f["pkts_per_s"] for f in flows)
    slow_pps, fast_pps = pps[0], pps[-1]
    assert slow_pps < 50, f"flujo lento demasiado rápido: {slow_pps}"
    assert fast_pps > 100, f"flujo flood demasiado lento: {fast_pps}"

    # 3) Separación >= 5x
    ratio = fast_pps / slow_pps
    assert ratio > 5, f"separación débil: slow={slow_pps:.1f}, fast={fast_pps:.1f}, ratio={ratio:.2f}"

    print(f"[OK] synthetic_layer1: {len(flows)} flujos agregados")
    print(f"     pkts_per_s -> slow={slow_pps:.2f}, fast={fast_pps:.1f}, ratio={ratio:.1f}x")


if __name__ == "__main__":
    main()
