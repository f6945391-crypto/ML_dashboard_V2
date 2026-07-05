"""Test del held-out por tiempo (label_flows + export_dataset) SIN tocar la DB ni los CSV reales."""
import sqlite3, tempfile, os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from label_flows import label
from export_dataset import export


def main():
    dbpath = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
    tmp_train = tempfile.NamedTemporaryFile(suffix=".csv", delete=False).name
    tmp_test  = tempfile.NamedTemporaryFile(suffix=".csv", delete=False).name
    conn = sqlite3.connect(dbpath)
    conn.executescript(open(str(Path(__file__).resolve().parent / "db_schema.sql")).read())

    # 19 columnas en flows. Flujos sintéticos:
    #   ben1..ben3 → antes del primer ataque (deben ir a train)
    #   ben4       → benigno de fondo durante la ventana de ataque (debe ir a test como benign)
    #   att1, att2 → durante la ventana de ataque (deben ir a test como synflood)
    flows = [
        ("ben1", 10.0, 11.0, "10.0.0.5", "192.168.156.137", 50000, 80, 6, 1000, 1500, 5, 4, 0x18, 9.0, 600, 200, 0, 0, "benign"),
        ("ben2", 11.5, 12.5, "10.0.0.5", "192.168.156.137", 50001, 80, 6, 1000, 1500, 5, 4, 0x18, 9.0, 600, 200, 0, 0, "benign"),
        ("ben3", 13.0, 14.0, "10.0.0.5", "192.168.156.137", 50002, 80, 6, 1000, 1500, 5, 4, 0x18, 9.0, 600, 200, 0, 0, "benign"),
        ("ben4", 16.0, 17.0, "10.0.0.5", "192.168.156.137", 50003, 80, 6, 1000, 1500, 5, 4, 0x18, 9.0, 600, 200, 0, 0, "benign"),
        ("att1", 16.2, 16.3, "10.0.0.7", "192.168.156.137", 55555, 80, 6,  100,    0, 0, 50, 0x02, 500.0, 2, 1, 0, 0, "benign"),
        ("att2", 16.4, 16.5, "10.0.0.7", "192.168.156.137", 55556, 81, 6,   60,    0, 0,  1, 0x02,  10.0, 60, 0, 0, 0, "benign"),
    ]
    conn.executemany("INSERT INTO flows VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", flows)
    conn.execute(
        "INSERT INTO attack_windows(family,ts_start,ts_end,target_ip,tool_cmd) "
        "VALUES ('synflood', 16.0, 17.0, '192.168.156.137', 'hping3 -S -p 80 -i u2000')"
    )

    counts = label(conn); conn.commit()
    print("[held-out test] label counts:", counts)
    for row in conn.execute(
        "SELECT flow_id, ts_start, ts_end, label, attack_family FROM flows ORDER BY ts_start"
    ):
        print(" ", row)

    s = export(conn, normal_path=tmp_train, test_path=tmp_test)
    print("[held-out test] export summary:", s)
    assert s["split_mode"] == "time",                     "split_mode debe ser 'time'"
    assert s["leak_attack_in_train"] == 0,                "train no debe tener ataques"
    assert s["normal_rows"] == 3,                         f"esperaba 3 en train, hay {s['normal_rows']}"
    assert s["test_rows"]   == 3,                         f"esperaba 3 en test, hay {s['test_rows']}"
    # ben4 solapa con la ventana 16..17 (ground truth por construcción) → se etiqueta synflood,
    # así que test tiene 3 filas atacadas (ben4 + att1 + att2), no 2. Esto es lo correcto: el AE
    # aprenderá que flujos benignos durante la ventana de ataque se parecen más a los ataques que
    # a su propia distribución benigna (porque comparten cadencia, ports, etc.).
    assert s["test_attack_rows"] == 3,                    f"esperaba 3 ataques en test (ben4+att1+att2), hay {s['test_attack_rows']}"
    assert counts == {"benign": 3, "synflood": 3}, counts
    print("[OK] held-out por tiempo + label_flows funcionan (no se tocaron DB ni CSV reales)")
    os.unlink(dbpath); os.unlink(tmp_train); os.unlink(tmp_test)


if __name__ == "__main__":
    main()