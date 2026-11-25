# Guardian Bear dashboard

Operations console for the Guardian Bear (smart teddy bear, ESP32, Group 2 THUAS ACS Q2).

- `dashboard.py` - Streamlit console: live values, charts, device-twin mode switch, direct methods
- `bridge.py` - reads Azure IoT Hub telemetry (Event Hub-compatible endpoint), stores it, sends ntfy phone alerts, offline watchdog
- On Streamlit Community Cloud the bridge runs inside the dashboard (`conf.py`). Keys go in the app's **Secrets**, never in Git.
- Offline demo with fake data: `GB_DEMO=1 streamlit run dashboard.py`
