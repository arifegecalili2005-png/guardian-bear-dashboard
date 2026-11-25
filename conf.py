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
    import streamlit as st
    for k, v in st.secrets.items():
        setattr(S, k, v)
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
