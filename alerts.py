"""Alert rules + phone notification (ntfy.sh). Kept separate so it can be tested."""
import time

import requests

ALERT_TEXT = {
    "co_high": "CO level is high near the bear. Check the room now.",
    "temp_high": "The room is too warm.",
    "temp_low": "The room is too cold.",
    "offline": "The bear has not sent data for a while (offline?).",
    "online": "The bear is back online and sending data again.",
    "cleared": "All clear: readings are back to normal.",
}
INFO_ALERTS = {"online", "cleared"}   # good news: low priority, never throttled away


def _setting(name):
    try:
        from conf import S
        return getattr(S, name, None)
    except Exception:  # noqa: BLE001
        return None


def _log_event(kind, text):
    try:
        import storage
        storage.insert_event(storage.connect(_setting("DB_PATH") or "telemetry.db"), kind, text)
    except Exception:  # noqa: BLE001
        pass


class AlertManager:
    def __init__(self, ntfy_topic: str, repeat_s: int, send=None):
        self.topic = ntfy_topic
        self.repeat_s = repeat_s
        self.last_sent: dict[str, float] = {}
        self._send = send or self._send_ntfy

    def _send_ntfy(self, title: str, text: str, priority: str) -> bool:
        """Returns True only if ntfy accepted it. The result is printed (Render -> Logs)
        and also written to the dashboard event log, so problems are visible on screen."""
        headers = {"Title": title, "Priority": priority, "Tags": "teddy_bear"}
        token = _setting("NTFY_TOKEN")       # optional: free ntfy.sh account token
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            r = requests.post(f"https://ntfy.sh/{self.topic}", data=text.encode("utf-8"),
                              headers=headers, timeout=10)
            ok, info = r.ok, f"ntfy {r.status_code}" + ("" if r.ok else f": {r.text[:100]}")
        except Exception as e:  # noqa: BLE001  (no internet / DNS / timeout)
            ok, info = False, f"ntfy FAILED: {str(e)[:100]}"
        print(f"[NTFY] {info} topic={self.topic!r} prio={priority}", flush=True)
        _log_event("ntfy" if ok else "alert", info if not ok else f"Phone notified ({priority})")
        return ok

    def maybe_notify(self, alert: str, mode: str | None = None, now: float | None = None,
                     detail: str = "") -> bool:
        """Send at most one notification per alert type per repeat_s. Returns True if sent."""
        if not alert:
            return False
        now = now or time.time()
        if alert not in INFO_ALERTS and now - self.last_sent.get(alert, 0) < self.repeat_s:
            return False
        text = ALERT_TEXT.get(alert, f"Alert: {alert}")
        if detail:
            text = f"{text} ({detail})"
        if alert in INFO_ALERTS:
            priority = "default"
        else:
            # In play mode the bear does not buzz, so the phone is the only warning.
            priority = "urgent" if (alert == "co_high" or mode == "play") else "high"
        if self._send("Guardian Bear", text, priority) is False:
            return False          # not sent -> not throttled, next message tries again
        self.last_sent[alert] = now
        return True
