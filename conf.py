"""Settings loader.

Local laptop : settings.py (copy of settings.example.py, never pushed to Git)
Cloud host   : Streamlit Community Cloud "Secrets" (same names, TOML format)
"""
import os


class _Conf:
    pass


S = _Conf()
try:
    import settings as _local                      # noqa: F401
    for k in dir(_local):
        if k.isupper():
            setattr(S, k, getattr(_local, k))
    S.FROM_SECRETS = False
except ImportError:
    # Streamlit Cloud "Secrets" (st.secrets) or plain environment variables
    # (Hugging Face Spaces / Render / Docker put secrets in the environment).
    try:
        import streamlit as st
        for k, v in st.secrets.items():
            setattr(S, k, v)
    except Exception:  # noqa: BLE001  (no secrets.toml)
        pass
    for k, v in os.environ.items():
        if k.isupper() and not hasattr(S, k) and (k.startswith(("IOTHUB", "DEVICE", "SERVICE", "EVENTHUB", "CONSUMER", "NTFY", "OFFLINE", "ALERT", "DB_"))):
            setattr(S, k, int(v) if v.isdigit() else v)
    S.FROM_SECRETS = True

# defaults
for k, v in {"CONSUMER_GROUP": "dashboard", "OFFLINE_AFTER_S": 120, "ALERT_REPEAT_S": 300,
             "DB_PATH": "/tmp/telemetry.db" if S.FROM_SECRETS else "telemetry.db",
             "SERVICE_POLICY_NAME": "service"}.items():
    if not hasattr(S, k):
        setattr(S, k, v)
# On a cloud host the bridge runs inside the dashboard process (one app).
if not hasattr(S, "EMBED_BRIDGE"):
    S.EMBED_BRIDGE = S.FROM_SECRETS or os.environ.get("GB_EMBED_BRIDGE") == "1"
