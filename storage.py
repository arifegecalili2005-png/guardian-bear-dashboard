"""Small SQLite store shared by bridge.py (writer) and dashboard.py (reader).

Dec 2026: the arduino firmware sends more values (co2, eyes, buzzer..),
so the table got extra columns. Old telemetry.db files get them added
automatically (ALTER TABLE) so nothing has to be deleted.
"""
import json
import sqlite3
import time

# every value the bear sends (same names as in the firmware json)
COLUMNS = [
    ("device", "TEXT"), ("seq", "INTEGER"), ("co_ppm", "REAL"), ("temp_c", "REAL"),
    ("hum_pct", "REAL"), ("press_hpa", "REAL"), ("motion", "INTEGER"), ("mode", "TEXT"),
    ("alert", "TEXT"),
    # new in the arduino version
    ("co2_ppm", "REAL"),
    ("eyes", "TEXT"), ("buzzer", "INTEGER"), ("rssi", "INTEGER"),
    ("uptime_s", "INTEGER"), ("fw", "TEXT"),
]
NAMES = [c for c, _ in COLUMNS]

SCHEMA = """
CREATE TABLE IF NOT EXISTS telemetry (ts REAL, device TEXT, seq INTEGER, co_ppm REAL, temp_c REAL,
    hum_pct REAL, press_hpa REAL, motion INTEGER, mode TEXT, alert TEXT, raw TEXT);
CREATE TABLE IF NOT EXISTS events (ts REAL, kind TEXT, text TEXT);
"""


def connect(path: str) -> sqlite3.Connection:
    con = sqlite3.connect(path, check_same_thread=False)
    con.executescript(SCHEMA)
    have = {r[1] for r in con.execute("PRAGMA table_info(telemetry)")}
    for name, typ in COLUMNS:
        if name not in have:
            con.execute(f"ALTER TABLE telemetry ADD COLUMN {name} {typ}")
    con.commit()
    return con


def insert_telemetry(con, msg: dict, ts: float | None = None) -> None:
    values = [msg.get(c) for c in NAMES]
    values[NAMES.index("alert")] = msg.get("alert") or None
    cols = ", ".join(["ts"] + NAMES + ["raw"])
    marks = ", ".join("?" * (len(NAMES) + 2))
    con.execute(f"INSERT INTO telemetry ({cols}) VALUES ({marks})",
                [ts or time.time()] + values + [json.dumps(msg)])
    con.commit()


def insert_event(con, kind: str, text: str) -> None:
    con.execute("INSERT INTO events VALUES (?,?,?)", (time.time(), kind, text))
    con.commit()
