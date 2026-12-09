"""Bridge: IoT Hub -> SQLite + phone alerts + offline watchdog.

Laptop:  python bridge.py              (keep it running while the bear is on)
Cloud:   started automatically inside dashboard.py (EMBED_BRIDGE)
Reads the hub's built-in Event Hub-compatible endpoint with azure-eventhub,
over AMQP-over-WebSocket (port 443, passes most firewalls).
Source: Microsoft Learn quickstart "Send telemetry ... read with Python".
"""
import threading
import time

from azure.eventhub import EventHubConsumerClient, TransportType

import storage
from alerts import AlertManager
from conf import S


def _detail(msg: dict) -> str:
    parts = []
    if msg.get("co2_ppm") is not None:
        parts.append(f"CO2 {msg['co2_ppm']} ppm")
    if msg.get("co_ppm") is not None:
        parts.append(f"CO {msg['co_ppm']} ppm")
    if msg.get("temp_c") is not None:
        parts.append(f"{msg['temp_c']} °C")
    if msg.get("hum_pct") is not None:
        parts.append(f"{msg['hum_pct']} %RH")
    return ", ".join(parts)


def run_bridge(stop: threading.Event | None = None) -> None:
    con = storage.connect(S.DB_PATH)
    alerts = AlertManager(S.NTFY_TOPIC, S.ALERT_REPEAT_S)
    last_seen = {"t": time.time(), "offline_sent": False, "alert": ""}
    lock = threading.Lock()

    def on_event(partition_context, event):
        if event is None:
            return
        try:
            msg = event.body_as_json()
        except Exception:  # noqa: BLE001
            print("Skipping non-JSON message")
            return
        props = {k.decode() if isinstance(k, bytes) else k:
                 v.decode() if isinstance(v, bytes) else v
                 for k, v in (event.properties or {}).items()}
        alert = props.get("alert") or msg.get("alert") or ""
        with lock:
            storage.insert_telemetry(con, msg)
            last_seen["t"] = time.time()
            if last_seen["offline_sent"]:
                storage.insert_event(con, "online", "Bear is back online")
                alerts.maybe_notify("online")
                last_seen["offline_sent"] = False
            if alert and alerts.maybe_notify(alert, msg.get("mode"), detail=_detail(msg)):
                storage.insert_event(con, "alert", alert)
            if last_seen["alert"] and not alert:
                storage.insert_event(con, "online", "Alarm cleared")
                alerts.maybe_notify("cleared", detail=_detail(msg))
            last_seen["alert"] = alert
        print(f"seq={msg.get('seq')} co2={msg.get('co2_ppm')} co={msg.get('co_ppm')} t={msg.get('temp_c')} alert={alert or '-'}")

    def watchdog():
        """Cloud watchdog: if the bear goes silent, tell the parents once."""
        while not (stop and stop.is_set()):
            time.sleep(10)
            with lock:
                silent = time.time() - last_seen["t"]
                if silent > S.OFFLINE_AFTER_S and not last_seen["offline_sent"]:
                    alerts.maybe_notify("offline")
                    storage.insert_event(con, "offline", f"No data for {int(silent)} s")
                    last_seen["offline_sent"] = True

    threading.Thread(target=watchdog, daemon=True).start()
    while not (stop and stop.is_set()):
        try:
            client = EventHubConsumerClient.from_connection_string(
                S.EVENTHUB_CONN_STR, consumer_group=S.CONSUMER_GROUP,
                transport_type=TransportType.AmqpOverWebsocket)
            print("Listening for Guardian Bear telemetry...")
            with client:
                client.receive(on_event=on_event, starting_position="@latest")
        except Exception as e:  # noqa: BLE001
            print(f"Bridge error, retrying in 10 s: {e}")
            time.sleep(10)


if __name__ == "__main__":
    run_bridge()
