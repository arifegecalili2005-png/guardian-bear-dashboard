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
