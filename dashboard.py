"""Guardian Bear - operations console (Streamlit).

Run on the laptop (next to bridge.py):   streamlit run dashboard.py
On Streamlit Community Cloud the bridge starts inside this app (see conf.py).
Demo without Azure:        GB_DEMO=1 streamlit run dashboard.py
   (fills a separate demo.db with simulated data and fakes the device twin, so
    the console can be shown even when the hub or Wi-Fi is not available)
"""
import math
import os
import random
import time
from datetime import datetime

import altair as alt
import pandas as pd
import streamlit as st

import storage

DEMO = os.environ.get("GB_DEMO") == "1"
if DEMO:
    class S:  # noqa: N801  (stand-in for settings.py)
        IOTHUB_HOST, DEVICE_ID = "guardian-bear-hub.azure-devices.net", "guardian-bear-01"
        OFFLINE_AFTER_S, DB_PATH = 120, "demo.db"
else:
    from conf import S
    from iothub_service import IoTHubService

# Same limits as the firmware (sketch / config.h)
CO_ALERT, TEMP_LOW, TEMP_HIGH = 35.0, 16.0, 28.0
HUM_LOW, HUM_HIGH = 30.0, 60.0
DAILY_QUOTA = 8000          # IoT Hub F1 free tier

ALERT_LABEL = {"co_high": "CO LEVEL HIGH", "temp_high": "ROOM TOO WARM",
               "temp_low": "ROOM TOO COLD", "offline": "DEVICE OFFLINE"}

st.set_page_config(page_title="Guardian Bear · Ops", page_icon="🧸", layout="wide")

# ----------------------------------------------------------------- styling
st.markdown("""
<style>
:root { --bg:#0b1016; --panel:#121a23; --line:#1f2b38; --txt:#d7e1ea; --mute:#7f91a3;
        --ok:#2ecc71; --warn:#f5a524; --bad:#ff4d4f; --info:#3fa7ff; }
.stApp { background: var(--bg); color: var(--txt); }
header[data-testid="stHeader"] { background: transparent; }
.block-container { padding-top: 1.2rem; max-width: 1500px; }
.mono { font-family: "JetBrains Mono", ui-monospace, Consolas, monospace; }

.topbar { display:flex; align-items:center; justify-content:space-between; gap:16px;
          border:1px solid var(--line); background:var(--panel); border-radius:10px;
          padding:12px 18px; margin-bottom:12px; flex-wrap:wrap; }
.brand { font-weight:700; letter-spacing:.08em; font-size:15px; color:var(--txt); }
.brand small { color:var(--mute); font-weight:500; letter-spacing:.04em; margin-left:10px; }
.pills { display:flex; gap:8px; flex-wrap:wrap; }
.pill { border:1px solid var(--line); border-radius:999px; padding:4px 12px; font-size:12px;
        letter-spacing:.06em; text-transform:uppercase; color:var(--txt); background:#0e151d; }
.dot { display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:6px; }

.banner { border-radius:10px; padding:12px 18px; margin-bottom:14px; font-weight:700;
          letter-spacing:.08em; display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap; }
.banner.ok  { background:rgba(46,204,113,.10); border:1px solid rgba(46,204,113,.45); color:var(--ok); }
.banner.bad { background:rgba(255,77,79,.14); border:1px solid rgba(255,77,79,.6); color:var(--bad);
              animation: pulse 1.2s ease-in-out infinite; }
.banner.off { background:rgba(127,145,163,.10); border:1px solid var(--line); color:var(--mute); }
@keyframes pulse { 50% { box-shadow:0 0 0 4px rgba(255,77,79,.15); } }
.banner span { font-weight:500; letter-spacing:.02em; font-size:13px; opacity:.85; }

.kpi { border:1px solid var(--line); background:var(--panel); border-radius:10px;
       padding:14px 16px; height:118px; position:relative; overflow:hidden; }
.kpi:before { content:""; position:absolute; left:0; top:0; bottom:0; width:4px; background:var(--c); }
.kpi .lbl { color:var(--mute); font-size:11px; letter-spacing:.12em; text-transform:uppercase; }
.kpi .val { font-size:32px; font-weight:700; margin-top:6px; color:var(--txt); }
.kpi .val small { font-size:14px; color:var(--mute); font-weight:500; margin-left:4px; }
.kpi .sub { font-size:12px; color:var(--c); margin-top:4px; letter-spacing:.04em; }

.panel { border:1px solid var(--line); background:var(--panel); border-radius:10px; padding:14px 16px; margin-bottom:12px; color:var(--txt); }
.ptitle { color:var(--mute); font-size:11px; letter-spacing:.14em; text-transform:uppercase; margin-bottom:10px; }
.kv { display:flex; justify-content:space-between; gap:10px; padding:5px 0; border-bottom:1px dashed var(--line); font-size:13px; color:var(--txt); }
.kv:last-child { border-bottom:none; }
.kv .k { color:var(--mute); }
.bar { height:6px; background:#0e151d; border-radius:4px; overflow:hidden; margin-top:6px; }
.bar > div { height:100%; background:var(--info); }

.log { font-size:12px; }
.log .row { display:grid; grid-template-columns:64px 62px 1fr; gap:8px; padding:5px 0; border-bottom:1px solid var(--line); }
.log .row:last-child { border-bottom:none; }
.tag { font-size:10px; padding:1px 6px; border-radius:4px; text-transform:uppercase; letter-spacing:.06em; text-align:center; }
.tag.alert { background:rgba(255,77,79,.18); color:var(--bad); }
.tag.offline { background:rgba(245,165,36,.18); color:var(--warn); }
.tag.online, .tag.cmd { background:rgba(63,167,255,.16); color:var(--info); }

div.stButton > button { width:100%; background:#0e151d; color:var(--txt); border:1px solid var(--line);
                        border-radius:8px; font-weight:600; letter-spacing:.04em; }
div.stButton > button:hover { border-color:var(--info); color:var(--info); }
div.stButton > button[kind="primary"] { background:var(--info); color:#04101c; border-color:var(--info); }
[data-testid="stSidebar"] { display:none; }

/* ---- phone / narrow screens: stack columns, smaller numbers ---- */
@media (max-width: 760px) {
  .block-container { padding: .6rem .7rem 2rem; }
  div[data-testid="stHorizontalBlock"] { flex-direction: column !important; gap: .5rem !important; }
  div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"],
  div[data-testid="stHorizontalBlock"] > div[data-testid="column"] { width:100% !important; flex: 1 1 100% !important; min-width:100% !important; }
  .kpi { height:auto; min-height:88px; padding:10px 14px; }
  .kpi .val { font-size:26px; }
  .topbar { padding:10px 12px; }
  .brand small { display:block; margin-left:0; margin-top:2px; }
  .banner { font-size:13px; padding:10px 12px; }
  .log .row { grid-template-columns:54px 56px 1fr; }
  div.stButton > button { min-height:46px; font-size:15px; }
}
</style>
""", unsafe_allow_html=True)


# ----------------------------------------------------------------- demo data
class FakeHub:
    """Pretends to be IoT Hub for GB_DEMO=1 (keeps the mode in the session)."""
    def get_twin(self):
        m = st.session_state.setdefault("demo_mode", "babysitter")
        return {"properties": {"desired": {"mode": m}, "reported": {"mode": m}}}

    def set_mode(self, mode):
        st.session_state["demo_mode"] = mode

    def call_method(self, name, payload=None):
        if name == "getStatus":
            return {"status": 200, "payload": {"mode": st.session_state.get("demo_mode"),
                                               "uptime_s": int(time.time()) % 86400}}
        return {"status": 200, "payload": {"result": "blinking"}}


def demo_tick(con):
    """Write one fake telemetry row per 2 s (CO spike every ~3 minutes)."""
    now = time.time()
    if now - st.session_state.get("demo_last", 0) < 2:
        return
    seq = st.session_state.get("demo_seq", 0)
    if seq == 0:   # back-fill 10 minutes so the charts are not empty
        for i in range(300, 0, -1):
            _demo_row(con, now - i * 2, seq)
            seq += 1
    _demo_row(con, now, seq)
    st.session_state["demo_seq"] = seq + 1
    st.session_state["demo_last"] = now


def _demo_row(con, ts, seq):
    phase = (ts % 180) / 180
    co = 4 + 2 * math.sin(ts / 40) + random.uniform(-0.6, 0.6) + (48 if 0.80 < phase < 0.88 else 0)
    t = 21.5 + 0.8 * math.sin(ts / 300) + random.uniform(-0.1, 0.1)
    alert = "co_high" if co >= CO_ALERT else ""
    msg = {"device": "bear01", "seq": seq, "co_ppm": round(co, 1), "temp_c": round(t, 1),
           "hum_pct": round(44 + 3 * math.sin(ts / 200), 1),
           "press_hpa": round(1013 + 0.6 * math.sin(ts / 500), 1),
           "motion": int(random.random() < 0.12), "alert": alert,
           "mode": st.session_state.get("demo_mode", "babysitter")}
    storage.insert_telemetry(con, msg, ts=ts)
    if alert and not st.session_state.get("demo_prev_alert"):   # log only when it starts
        con.execute("INSERT INTO events VALUES (?,?,?)", (ts, "alert", alert))
        con.commit()
    st.session_state["demo_prev_alert"] = alert


con = storage.connect(S.DB_PATH)


@st.cache_resource
def _start_embedded_bridge():
    """Cloud host: run bridge.py's loop in a background thread (once per server)."""
    import threading
    from bridge import run_bridge
    t = threading.Thread(target=run_bridge, daemon=True, name="bridge")
    t.start()
    return t


if not DEMO and S.EMBED_BRIDGE:
    _start_embedded_bridge()

hub = FakeHub() if DEMO else IoTHubService(S.IOTHUB_HOST, S.DEVICE_ID,
                                           S.SERVICE_POLICY_NAME, S.SERVICE_POLICY_KEY)


def log_cmd(text):
    storage.insert_event(con, "cmd", text)


# ----------------------------------------------------------------- helpers
def is_missing(v):
    return v is None or (isinstance(v, float) and math.isnan(v))


def level(value, lo=None, hi=None, warn_margin=0.15):
    """CSS colour + label for a value against its limits."""
    if is_missing(value):
        return "var(--mute)", "NO DATA"
    if (hi is not None and value >= hi) or (lo is not None and value <= lo):
        return "var(--bad)", "OUT OF RANGE"
    if hi is not None and value >= hi * (1 - warn_margin):
        return "var(--warn)", "NEAR LIMIT"
    return "var(--ok)", "NORMAL"


def kpi(col, label, value, unit, color, sub):
    v = "—" if is_missing(value) else (f"{value:.1f}" if isinstance(value, float) else value)
    col.markdown(f"""<div class="kpi" style="--c:{color}">
        <div class="lbl">{label}</div>
        <div class="val mono">{v}<small>{unit}</small></div>
        <div class="sub">{sub}</div></div>""", unsafe_allow_html=True)


def chart(df, field, title, color, lo=None, hi=None):
    axis = dict(labelColor="#7f91a3", titleColor="#7f91a3", gridColor="#1f2b38", domainColor="#1f2b38")
    base = alt.Chart(df).encode(x=alt.X("time:T", title=None, axis=alt.Axis(format="%H:%M", **axis)))
    area = base.mark_line(color=color, strokeWidth=2).encode(
        y=alt.Y(f"{field}:Q", title=None, scale=alt.Scale(zero=False), axis=alt.Axis(**axis)),
        tooltip=[alt.Tooltip("time:T", format="%H:%M:%S"), alt.Tooltip(f"{field}:Q", format=".1f")])
    layers = [area]
    for v in (lo, hi):
        if v is not None:
            layers.append(alt.Chart(pd.DataFrame({"y": [v]})).mark_rule(
                color="#ff4d4f", strokeDash=[4, 4], opacity=0.8).encode(y="y:Q"))
    return (alt.layer(*layers)
            .properties(height=170, title=alt.TitleParams(title, color="#7f91a3", fontSize=11,
                                                          anchor="start", fontWeight=500))
            .configure_view(strokeWidth=0).configure(background="#121a23"))


# ----------------------------------------------------------------- live console
@st.fragment(run_every="3s")
def console():
    if DEMO:
        demo_tick(con)
    df = pd.read_sql_query("SELECT * FROM telemetry ORDER BY ts DESC LIMIT 600", con)
    ev = pd.read_sql_query("SELECT * FROM events ORDER BY ts DESC LIMIT 12", con)
    now = time.time()

    last = df.iloc[0] if not df.empty else None
    age = now - last["ts"] if last is not None else None
    online = age is not None and age < S.OFFLINE_AFTER_S
    def text(f):   # NULL in SQLite comes back as NaN
        v = None if last is None else last[f]
        return v if isinstance(v, str) else ""
    mode = text("mode") or "-"
    alert = text("alert")

    conn_c = "var(--ok)" if online else "var(--bad)"
    seen = f"{int(age)} s ago" if age is not None else "never"
    st.markdown(f"""<div class="topbar">
      <div class="brand">🧸 GUARDIAN BEAR <small>OPERATIONS CONSOLE{' · DEMO DATA' if DEMO else ''}</small></div>
      <div class="pills">
        <div class="pill"><span class="dot" style="background:{conn_c}"></span><b>{'ONLINE' if online else 'OFFLINE'}</b> · last msg {seen}</div>
        <div class="pill">device <b class="mono">{S.DEVICE_ID}</b></div>
        <div class="pill">mode <b>{mode}</b></div>
        <div class="pill mono">{datetime.now().strftime('%H:%M:%S')}</div>
      </div></div>""", unsafe_allow_html=True)

    if last is None:
        st.markdown('<div class="banner off">WAITING FOR FIRST MESSAGE <span>Is bridge.py running and the bear online?</span></div>', unsafe_allow_html=True)
    elif not online:
        st.markdown(f'<div class="banner bad">⚠ DEVICE OFFLINE <span>No data for {int(age)} s · parents notified by the cloud watchdog</span></div>', unsafe_allow_html=True)
    elif alert:
        where = "buzzer + red eyes on the bear" if mode == "babysitter" else "bear stays silent (play mode), phone is the warning"
        st.markdown(f'<div class="banner bad">⚠ {ALERT_LABEL.get(alert, alert.upper())} <span>Phone notification sent · {where}</span></div>', unsafe_allow_html=True)
    else:
        st.markdown('<div class="banner ok">● ALL CLEAR <span>All readings within safe limits</span></div>', unsafe_allow_html=True)

    def g(f):
        return None if last is None or pd.isna(last[f]) else float(last[f])
    co, t, h, p = g("co_ppm"), g("temp_c"), g("hum_pct"), g("press_hpa")
    k = st.columns(5)
    c, s = level(co, hi=CO_ALERT)
    kpi(k[0], "Carbon monoxide", co, "ppm", c, f"{s} · alarm ≥ {CO_ALERT:.0f}")
    c, s = level(t, lo=TEMP_LOW, hi=TEMP_HIGH, warn_margin=0.05)
    kpi(k[1], "Temperature", t, "°C", c, f"{s} · {TEMP_LOW:.0f}–{TEMP_HIGH:.0f} °C")
    c, s = level(h, lo=HUM_LOW, hi=HUM_HIGH, warn_margin=0.05)
    kpi(k[2], "Humidity", h, "%", c, f"{s} · {HUM_LOW:.0f}–{HUM_HIGH:.0f} %")
    kpi(k[3], "Pressure", p if p and p > 0 else None, "hPa", "var(--info)", "BMP180 · GY-87")
    mv = None if last is None else ("YES" if last["motion"] else "no")
    kpi(k[4], "Motion", mv, "", "var(--warn)" if mv == "YES" else "var(--ok)", "MPU6050 · GY-87")

    st.write("")
    left, right = st.columns([2.2, 1])
    with left:
        if df.empty:
            st.info("No telemetry yet.")
        else:
            d = df.sort_values("ts").copy()
            d["time"] = (pd.to_datetime(d["ts"], unit="s", utc=True)
                         .dt.tz_convert("Europe/Amsterdam").dt.tz_localize(None))
            a, b = st.columns(2)
            a.altair_chart(chart(d, "co_ppm", "CARBON MONOXIDE (ppm)", "#ff6b6b", hi=CO_ALERT), width="stretch")
            b.altair_chart(chart(d, "temp_c", "TEMPERATURE (°C)", "#f5a524", lo=TEMP_LOW, hi=TEMP_HIGH), width="stretch")
            a.altair_chart(chart(d, "hum_pct", "HUMIDITY (%)", "#3fa7ff"), width="stretch")
            pd_ = d[d["press_hpa"].fillna(0) > 0]
            if not pd_.empty:
                b.altair_chart(chart(pd_, "press_hpa", "PRESSURE (hPa)", "#a78bfa"), width="stretch")

    with right:
        if not df.empty:
            seqs = df["seq"].dropna().astype(int).sort_values()
            lost = int((seqs.diff().fillna(1) - 1).clip(lower=0).sum())
            day = int(pd.read_sql_query("SELECT COUNT(*) n FROM telemetry WHERE ts > ?", con,
                                        params=(now - 86400,))["n"][0])
            rate = int((df["ts"] > now - 60).sum())
        else:
            lost, day, rate = 0, 0, 0
        used = min(100, day / DAILY_QUOTA * 100)
        st.markdown(f"""<div class="panel"><div class="ptitle">Link health</div>
          <div class="kv"><span class="k">Transport</span><span class="mono">MQTT · TLS :8883</span></div>
          <div class="kv"><span class="k">Messages / min</span><span class="mono">{rate}</span></div>
          <div class="kv"><span class="k">Lost (seq gaps)</span><span class="mono">{lost}</span></div>
          <div class="kv"><span class="k">Today / F1 quota</span><span class="mono">{day} / {DAILY_QUOTA}</span></div>
          <div class="bar"><div style="width:{used:.1f}%"></div></div></div>""", unsafe_allow_html=True)

        rows = ""
        for _, e in ev.iterrows():
            tm = datetime.fromtimestamp(e["ts"]).strftime("%H:%M:%S")
            txt = ALERT_LABEL.get(str(e["text"]), str(e["text"]))
            rows += (f'<div class="row"><span class="mono">{tm}</span>'
                     f'<span class="tag {e["kind"]}">{e["kind"]}</span><span>{txt}</span></div>')
        empty = "<span style='color:var(--mute)'>No events yet</span>"
        st.markdown(f'<div class="panel log"><div class="ptitle">Event log</div>{rows or empty}</div>',
                    unsafe_allow_html=True)


# ----------------------------------------------------------------- remote control
def control_panel():
    desired = None
    try:
        twin = hub.get_twin()
        desired = twin["properties"]["desired"].get("mode", "-")
        reported = twin["properties"]["reported"].get("mode", "-")
        ok = desired == reported
        st.markdown(f"""<div class="panel"><div class="ptitle">Remote control · device twin</div>
            <div class="kv"><span class="k">Requested mode</span><b>{desired}</b></div>
            <div class="kv"><span class="k">Mode on bear</span><b>{reported}</b></div>
            <div class="kv"><span class="k">State</span><b style="color:{'var(--ok)' if ok else 'var(--warn)'}">
            {'IN SYNC' if ok else 'WAITING FOR BEAR'}</b></div></div>""", unsafe_allow_html=True)
    except Exception as e:  # noqa: BLE001
        st.warning(f"Cannot read device twin: {e}")

    c1, c2 = st.columns(2)
    if c1.button("🌙 Babysitter", width="stretch", type="primary" if desired == "babysitter" else "secondary"):
        hub.set_mode("babysitter"); log_cmd("Mode → babysitter"); st.rerun()
    if c2.button("🎈 Play", width="stretch", type="primary" if desired == "play" else "secondary"):
        hub.set_mode("play"); log_cmd("Mode → play"); st.rerun()
    c3, c4 = st.columns(2)
    if c3.button("💡 Identify", width="stretch"):
        try:
            hub.call_method("identify"); log_cmd("Identify (eyes blink)"); st.toast("Bear is blinking")
        except Exception as e:  # noqa: BLE001
            st.error(f"Bear did not answer: {e}")
    if c4.button("📡 Ping", width="stretch"):
        try:
            st.session_state["status"] = hub.call_method("getStatus"); log_cmd("Ping (getStatus)")
        except Exception as e:  # noqa: BLE001
            st.error(f"Bear did not answer: {e}")
    if "status" in st.session_state:
        st.json(st.session_state["status"].get("payload", {}), expanded=False)


main, side = st.columns([3.2, 1])
with main:
    console()
with side:
    control_panel()
    st.markdown("""<div class="panel"><div class="ptitle">Alert routing</div>
      <div class="kv"><span class="k">Babysitter</span><span>buzzer + red eyes + phone</span></div>
      <div class="kv"><span class="k">Play</span><span>phone only, no buzzer</span></div>
      <div class="kv"><span class="k">Offline &gt; 2 min</span><span>phone (watchdog)</span></div>
      <div class="kv"><span class="k">Channel</span><span class="mono">ntfy push</span></div></div>""",
                unsafe_allow_html=True)
