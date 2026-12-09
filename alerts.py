"""Alert rules + phone notification (ntfy.sh). Kept separate so it can be tested."""
import os
import time

import requests

ALERT_TEXT = {
    "co_high": "CO level is high near the bear. Check the room now.",
    "co2_high": "CO2 is high in the room (stuffy air). Open a window.",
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


def _env(name):
    v = os.environ.get(name) or _setting(name) or ""
    return str(v).strip().strip('"')


def _log_event(kind, text):
    try:
        import storage
        storage.insert_event(storage.connect(_setting("DB_PATH") or "telemetry.db"), kind, text)
    except Exception:  # noqa: BLE001
        pass


class AlertManager:
    """Phone notification channels (all free, chosen with environment variables):
       ntfy     : NTFY_TOPIC (+ optional NTFY_TOKEN)
       discord  : DISCORD_WEBHOOK_URL   (Discord app on the phone)
       telegram : TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID
    NOTIFY_CHANNEL=ntfy,discord,telegram picks which ones; default = every channel
    that is configured. NOTIFY_CHANNEL=homelab: this copy sends nothing (the bridge on
    the homelab sends from the home IP, because ntfy.sh limits Render's shared IP). A notification counts as sent if at least one channel worked.
    """

    def __init__(self, ntfy_topic: str, repeat_s: int, send=None):
        self.topic = ntfy_topic
        self.repeat_s = repeat_s
        self.last_sent: dict[str, float] = {}
        self.pause_until: dict[str, float] = {}
        self.backoff_s: dict[str, int] = {}
        self._send = send or self._send_all

    # ---------------------------------------------------------------- channels
    def _channels(self):
        want = (_env("NOTIFY_CHANNEL") or "").lower()
        have = {"ntfy": bool(self.topic),
                "discord": bool(_env("DISCORD_WEBHOOK_URL")),
                "telegram": bool(_env("TELEGRAM_BOT_TOKEN") and _env("TELEGRAM_CHAT_ID"))}
        names = [c.strip() for c in want.split(",") if c.strip()] if want else list(have)
        return [c for c in names if have.get(c)]

    def _post(self, channel, title, text, priority):
        if channel == "ntfy":
            headers = {"Title": title, "Priority": priority, "Tags": "teddy_bear"}
            token = _env("NTFY_TOKEN")
            if token:
                headers["Authorization"] = f"Bearer {token}"
            return requests.post(f"https://ntfy.sh/{self.topic}", data=text.encode("utf-8"),
                                 headers=headers, timeout=10)
        icon = "🚨" if priority == "urgent" else ("⚠️" if priority == "high" else "ℹ️")
        if channel == "discord":
            return requests.post(_env("DISCORD_WEBHOOK_URL"), timeout=10,
                                 json={"username": "Guardian Bear", "content": f"{icon} **{title}**: {text}"})
        if channel == "telegram":
            return requests.post(f"https://api.telegram.org/bot{_env('TELEGRAM_BOT_TOKEN')}/sendMessage",
                                 timeout=10, json={"chat_id": _env("TELEGRAM_CHAT_ID"),
                                                   "text": f"{icon} {title}: {text}"})
        raise ValueError(channel)

    def _send_all(self, title: str, text: str, priority: str) -> bool:
        """True if at least one channel accepted it. Every result is printed (Render ->
        Logs) and written to the dashboard event log, so problems are visible on screen."""
        if (_env("NOTIFY_CHANNEL") or "").lower() in ("homelab", "off", "none"):
            return False      # another bridge (e.g. on the homelab) sends the phone alerts
        chans = self._channels()
        if not chans:
            _log_event("alert", "No notification channel configured")
            return False
        any_ok, now = False, time.time()
        for ch in chans:
            if now < self.pause_until.get(ch, 0):     # back-off after an error: no spam
                continue
            try:
                r = self._post(ch, title, text, priority)
                ok, info = r.ok, f"{ch} {r.status_code}" + ("" if r.ok else f": {r.text[:80]}")
            except Exception as e:  # noqa: BLE001  (no internet / DNS / timeout)
                ok, info = False, f"{ch} FAILED: {str(e)[:80]}"
            if ok:
                self.backoff_s[ch] = 0
                any_ok = True
                _log_event("ntfy", f"Phone notified via {ch} ({priority})")
            else:   # 1 min, 2, 4 ... max 10 min between tries
                self.backoff_s[ch] = min(600, max(60, self.backoff_s.get(ch, 0) * 2))
                self.pause_until[ch] = now + self.backoff_s[ch]
                info += f" (next try in {self.backoff_s[ch] // 60} min)"
                _log_event("alert", info)
            print(f"[NOTIFY] {info} prio={priority}", flush=True)
        return any_ok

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
