"""Offline tests for the dashboard side (no Azure needed): python -m pytest -q"""
import base64
import urllib.parse

from alerts import AlertManager
from iothub_service import make_sas_token
import storage


def test_sas_token_format():
    key = base64.b64encode(b"0123456789abcdef").decode()
    tok = make_sas_token("hub.azure-devices.net", key, "service", ttl_s=60)
    assert tok.startswith("SharedAccessSignature sr=hub.azure-devices.net&sig=")
    assert tok.endswith("&skn=service")
    sig = urllib.parse.unquote(tok.split("sig=")[1].split("&")[0])
    assert len(base64.b64decode(sig)) == 32       # HMAC-SHA256


def test_alert_rate_limit_and_priority():
    sent = []
    am = AlertManager("t", repeat_s=300, send=lambda t, x, p: sent.append(p))
    assert am.maybe_notify("co_high", "babysitter", now=1000)
    assert not am.maybe_notify("co_high", "babysitter", now=1100)   # too soon
    assert am.maybe_notify("temp_high", "play", now=1100)           # other type
    assert am.maybe_notify("co_high", "babysitter", now=1400)       # after repeat
    assert not am.maybe_notify("", "play", now=2000)
    assert sent == ["urgent", "urgent", "urgent"]


def test_storage_roundtrip(tmp_path):
    con = storage.connect(str(tmp_path / "t.db"))
    storage.insert_telemetry(con, {"device": "b", "seq": 1, "co_ppm": 3.2, "alert": ""})
    row = con.execute("SELECT seq, co_ppm, alert FROM telemetry").fetchone()
    assert row == (1, 3.2, None)


def test_failed_send_is_retried():
    calls = []
    am = AlertManager("t", repeat_s=300, send=lambda t, x, p: calls.append(p) or False)
    assert not am.maybe_notify("co_high", "play", now=1000)
    assert not am.maybe_notify("co_high", "play", now=1015)     # tried again, not throttled
    assert len(calls) == 2


def test_storage_new_arduino_fields_and_old_db(tmp_path):
    import sqlite3
    path = str(tmp_path / "old.db")
    old = sqlite3.connect(path)   # db from the old version, without the new columns
    old.execute("CREATE TABLE telemetry (ts REAL, device TEXT, seq INTEGER, co_ppm REAL, temp_c REAL,"
                " hum_pct REAL, press_hpa REAL, motion INTEGER, mode TEXT, alert TEXT, raw TEXT)")
    old.commit(); old.close()
    con = storage.connect(path)
    storage.insert_telemetry(con, {"seq": 2, "co2_ppm": 812, "co_ppm": None, "rssi": -60,
                                   "eyes": "blue", "buzzer": 1, "alert": "co2_high"})
    row = con.execute("SELECT seq, co2_ppm, co_ppm, rssi, eyes, buzzer, alert FROM telemetry").fetchone()
    assert row == (2, 812.0, None, -60, "blue", 1, "co2_high")
