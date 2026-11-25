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


class AlertManager:
    def __init__(self, ntfy_topic: str, repeat_s: int, send=None):
        self.topic = ntfy_topic
        self.repeat_s = repeat_s
        self.last_sent: dict[str, float] = {}
        self._send = send or self._send_ntfy

    def _send_ntfy(self, title: str, text: str, priority: str) -> None:
        requests.post(f"https://ntfy.sh/{self.topic}", data=text.encode("utf-8"),
                      headers={"Title": title, "Priority": priority, "Tags": "teddy_bear"},
                      timeout=10)

    def maybe_notify(self, alert: str, mode: str | None = None, now: float | None = None,
                     detail: str = "") -> bool:
        """Send at most one notification per alert type per repeat_s. Returns True if sent."""
        if not alert:
            return False
        now = now or time.time()
        if alert not in INFO_ALERTS and now - self.last_sent.get(alert, 0) < self.repeat_s:
            return False
        self.last_sent[alert] = now
        text = ALERT_TEXT.get(alert, f"Alert: {alert}")
        if detail:
            text = f"{text} ({detail})"
        if alert in INFO_ALERTS:
            priority = "default"
        else:
            # In play mode the bear does not buzz, so the phone is the only warning.
            priority = "urgent" if (alert == "co_high" or mode == "play") else "high"
        self._send("Guardian Bear", text, priority)
        return True
