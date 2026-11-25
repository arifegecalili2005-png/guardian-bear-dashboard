"""Small SQLite store shared by bridge.py (writer) and dashboard.py (reader)."""
import json
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS telemetry (
    ts REAL, device TEXT, seq INTEGER, co_ppm REAL, temp_c REAL,
    hum_pct REAL, press_hpa REAL, motion INTEGER, mode TEXT, alert TEXT, raw TEXT
);
CREATE TABLE IF NOT EXISTS events (ts REAL, kind TEXT, text TEXT);
"""


def connect(path: str) -> sqlite3.Connection:
    con = sqlite3.connect(path, check_same_thread=False)
    con.executescript(SCHEMA)
    return con


def insert_telemetry(con, msg: dict, ts: float | None = None) -> None:
    con.execute(
        "INSERT INTO telemetry VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (ts or time.time(), msg.get("device"), msg.get("seq"), msg.get("co_ppm"),
         msg.get("temp_c"), msg.get("hum_pct"), msg.get("press_hpa"), msg.get("motion"), msg.get("mode"),
         msg.get("alert") or None, json.dumps(msg)),
    )
    con.commit()


def insert_event(con, kind: str, text: str) -> None:
    con.execute("INSERT INTO events VALUES (?,?,?)", (time.time(), kind, text))
    con.commit()
