"""Talk to the bear from the cloud side via the IoT Hub REST API.

Uses only `requests` (no heavy SDK). Source: Microsoft Learn, "Control access to
IoT Hub with shared access signatures" and the IoT Hub service REST API
(twins / direct methods), api-version 2021-04-12.
"""
import base64
import hashlib
import hmac
import time
import urllib.parse

import requests

API = "2021-04-12"


def make_sas_token(host: str, key_b64: str, policy: str, ttl_s: int = 3600) -> str:
    """Build a SharedAccessSignature for the hub (HMAC-SHA256 over uri + expiry)."""
    uri = urllib.parse.quote(host, safe="").lower()
    expiry = int(time.time()) + ttl_s
    to_sign = f"{uri}\n{expiry}".encode()
    sig = base64.b64encode(
        hmac.new(base64.b64decode(key_b64), to_sign, hashlib.sha256).digest()
    ).decode()
    return (
        f"SharedAccessSignature sr={uri}&sig={urllib.parse.quote(sig, safe='')}"
        f"&se={expiry}&skn={policy}"
    )


class IoTHubService:
    def __init__(self, host: str, device_id: str, policy: str, key_b64: str):
        self.host, self.device_id = host, device_id
        self.policy, self.key = policy, key_b64

    def _headers(self) -> dict:
        return {
            "Authorization": make_sas_token(self.host, self.key, self.policy),
            "Content-Type": "application/json",
        }

    def _url(self, path: str) -> str:
        return f"https://{self.host}/twins/{self.device_id}{path}?api-version={API}"

    def get_twin(self) -> dict:
        r = requests.get(self._url(""), headers=self._headers(), timeout=10)
        r.raise_for_status()
        return r.json()

    def set_mode(self, mode: str) -> dict:
        """Desired property: works even if the bear is offline right now;
        the bear reads it when it reconnects."""
        if mode not in ("babysitter", "play"):
            raise ValueError("mode must be babysitter or play")
        body = {"properties": {"desired": {"mode": mode}}}
        r = requests.patch(self._url(""), json=body, headers=self._headers(), timeout=10)
        r.raise_for_status()
        return r.json()

    def call_method(self, name: str, payload: dict | None = None, timeout_s: int = 10) -> dict:
        """Direct method: instant command, fails if the bear is offline."""
        body = {"methodName": name, "responseTimeoutInSeconds": timeout_s,
                "payload": payload or {}}
        r = requests.post(self._url("/methods"), json=body, headers=self._headers(),
                          timeout=timeout_s + 5)
        r.raise_for_status()
        return r.json()   # {"status": 200, "payload": {...}}
