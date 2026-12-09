"""Nanny Bear - dashboard (Streamlit).

Laptop:   streamlit run dashboard.py       (bridge.py next to it)
Render:   bridge runs inside this app (conf.py, EMBED_BRIDGE)
Demo:     GB_DEMO=1 streamlit run dashboard.py   (fake data, no azure needed)

Dec 2026 (Ege): rebuilt for the arduino firmware. It now shows the sensors the
bear really has (SCD30 CO2 + AHT20),
the eye colour + buzzer state, and has a Buzzer button (direct method "buzz").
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

# same limits as the firmware (config.h)
CO2_ALERT, CO_ALERT, TEMP_LOW, TEMP_HIGH = 1500.0, 35.0, 16.0, 28.0
HUM_LOW, HUM_HIGH = 30.0, 60.0
DAILY_QUOTA = 8000          # iot hub F1 free tier
BUZZ_SECONDS = 5

ALERT_LABEL = {"co_high": "CO LEVEL HIGH", "co2_high": "CO2 HIGH (STUFFY AIR)",
               "temp_high": "ROOM TOO WARM", "temp_low": "ROOM TOO COLD", "offline": "DEVICE OFFLINE"}
EYE_HEX = {"red": "#ff4d4f", "green": "#2ecc71", "blue": "#3fa7ff", "cyan": "#22d3ee",
           "yellow": "#facc15", "purple": "#a78bfa", "white": "#f1f5f9", "off": "#26313d"}

# sensors on the bear: (name, chip, where, field that shows it is alive)
SENSORS = [
    ("CO2", "SCD30", "I2C · 0x61", "co2_ppm"),
    ("Temperature + humidity", "AHT20", "I2C · 0x38", "temp_c"),
]

st.set_page_config(page_title="Nanny Bear · Dashboard", page_icon="🧸", layout="wide")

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

/* ---- dec 2026: bear card + sensor list ---- */
.bear { border:1px solid var(--line); background:var(--panel); border-radius:10px; padding:14px 16px;
        display:flex; flex-direction:column; align-items:center; gap:8px; height:100%; }
.face { width:150px; height:118px; position:relative; margin-top:4px; }
.face .ear { position:absolute; top:0; width:44px; height:44px; border-radius:50%; background:#8a5a3b; }
.face .ear.l { left:6px; } .face .ear.r { right:6px; }
.face .head { position:absolute; top:14px; left:15px; width:120px; height:100px; border-radius:50%; background:#a8714b; }
.face .eye { position:absolute; top:44px; width:22px; height:22px; border-radius:50%; background:var(--eye);
             box-shadow:0 0 14px 3px var(--glow); border:2px solid #3b2417; }
.face .eye.l { left:46px; } .face .eye.r { right:46px; }
.face .eye.blink { animation: blink 1s steps(2) infinite; }
@keyframes blink { 50% { background:#26313d; box-shadow:none; } }
.face .nose { position:absolute; top:74px; left:63px; width:24px; height:16px; border-radius:50%; background:#3b2417; }
.bear .state { width:100%; }
.sens { font-size:13px; }
.sens .row { display:grid; grid-template-columns:14px 1fr auto; gap:8px; align-items:center; padding:6px 0;
             border-bottom:1px dashed var(--line); }
.sens .row:last-child { border-bottom:none; }
.sens .chip { color:var(--mute); font-size:11px; }
.kpi.off { opacity:.45; }
</style>
""", unsafe_allow_html=True)

# ----------------------------------------------------------------- demo data
class FakeHub:
    """Pretends to be IoT Hub for GB_DEMO=1 (keeps mode + buzzer in the session)."""
    def get_twin(self):
        m = st.session_state.setdefault("demo_mode", "babysitter")
        return {"properties": {"desired": {"mode": m}, "reported": {"mode": m}}}

    def set_mode(self, mode):
        st.session_state["demo_mode"] = mode

    def call_method(self, name, payload=None):
        if name == "buzz":
            st.session_state["demo_buzz_until"] = time.time() + (payload or {}).get("seconds", 3)
            return {"status": 200, "payload": {"result": "buzzing"}}
        if name == "stopBuzz":
            st.session_state["demo_buzz_until"] = 0
            return {"status": 200, "payload": {"result": "stopped"}}
        if name == "getStatus":
            return {"status": 200, "payload": {"mode": st.session_state.get("demo_mode"),
                                               "uptime_s": int(time.time()) % 86400}}
        return {"status": 200, "payload": {"result": "blinking"}}


def demo_tick(con):
    """one fake row every 2 s (co2 goes up every ~3 min)"""
    now = time.time()
    if now - st.session_state.get("demo_last", 0) < 2:
        return
    seq = st.session_state.get("demo_seq", 0)
    if seq == 0:   # fill 10 min back so the charts are not empty
        for i in range(300, 0, -1):
            _demo_row(con, now - i * 2, seq)
            seq += 1
    _demo_row(con, now, seq)
    st.session_state["demo_seq"] = seq + 1
    st.session_state["demo_last"] = now


def _demo_row(con, ts, seq):
    phase = (ts % 180) / 180
    co2 = 650 + 120 * math.sin(ts / 60) + random.uniform(-15, 15) + (1100 if 0.80 < phase < 0.88 else 0)
    t = 21.5 + 0.8 * math.sin(ts / 300) + random.uniform(-0.1, 0.1)
    mode = st.session_state.get("demo_mode", "babysitter")
    alert = "co2_high" if co2 >= CO2_ALERT else ""
    buzz = time.time() < st.session_state.get("demo_buzz_until", 0) or (alert and mode == "babysitter")
    eyes = ("red" if alert else "blue") if mode == "babysitter" else random.choice(["green", "cyan", "yellow"])
    msg = {"device": "bear01", "seq": seq, "fw": "arduino-1.0", "mode": mode, "alert": alert,
           "co2_ppm": round(co2), "temp_c": round(t, 1), "hum_pct": round(44 + 3 * math.sin(ts / 200), 1),
           "eyes": eyes, "buzzer": int(bool(buzz)), "rssi": -58, "uptime_s": int(ts) % 86400}
    storage.insert_telemetry(con, msg, ts=ts)
    if alert and not st.session_state.get("demo_prev_alert"):   # only when it starts
        con.execute("INSERT INTO events VALUES (?,?,?)", (ts, "alert", alert))
        con.commit()
    st.session_state["demo_prev_alert"] = alert


con = storage.connect(S.DB_PATH)


@st.cache_resource
def _start_embedded_bridge():
    """Render: run bridge.py in a background thread (once per server)."""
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
    """colour + label for a value against its limits"""
    if is_missing(value):
        return "var(--mute)", "NOT CONNECTED"
    if (hi is not None and value >= hi) or (lo is not None and value <= lo):
        return "var(--bad)", "OUT OF RANGE"
    if hi is not None and value >= hi * (1 - warn_margin):
        return "var(--warn)", "NEAR LIMIT"
    return "var(--ok)", "NORMAL"


def kpi(col, label, value, unit, color, sub, decimals=1):
    if is_missing(value):
        v, off = "—", " off"
    else:
        v, off = (f"{value:.{decimals}f}" if isinstance(value, float) else value), ""
    col.markdown(f"""<div class="kpi{off}" style="--c:{color}">
        <div class="lbl">{label}</div>
        <div class="val mono">{v}<small>{unit}</small></div>
        <div class="sub">{sub}</div></div>""", unsafe_allow_html=True)


AXIS = dict(labelColor="#7f91a3", titleColor="#7f91a3", gridColor="#1f2b38", domainColor="#1f2b38")


def chart(df, fields, title, colors, lo=None, hi=None, height=190):
    """line chart for one or more fields, red dashed lines = limits"""
    d = df[["time"] + list(fields)].melt("time", var_name="series", value_name="v").dropna()
    lines = alt.Chart(d).mark_line(strokeWidth=2).encode(
        x=alt.X("time:T", title=None, axis=alt.Axis(format="%H:%M", **AXIS)),
        y=alt.Y("v:Q", title=None, scale=alt.Scale(zero=False), axis=alt.Axis(**AXIS)),
        color=alt.Color("series:N", scale=alt.Scale(domain=list(fields), range=list(colors)),
                        legend=alt.Legend(orient="top", title=None, labelColor="#7f91a3") if len(fields) > 1 else None),
        tooltip=[alt.Tooltip("time:T", format="%H:%M:%S"), "series:N", alt.Tooltip("v:Q", format=".1f")])
    layers = [lines]
    for v in (lo, hi):
        if v is not None:
            layers.append(alt.Chart(pd.DataFrame({"y": [v]})).mark_rule(
                color="#ff4d4f", strokeDash=[4, 4], opacity=0.8).encode(y="y:Q"))
    return (alt.layer(*layers)
            .properties(height=height, title=alt.TitleParams(title, color="#7f91a3", fontSize=11,
                                                             anchor="start", fontWeight=500))
            .configure_view(strokeWidth=0).configure(background="#121a23"))


def bear_card(last, alert):
    """little bear face, eyes in the colour the real bear shows now"""
    eyes = (last.get("eyes") if last is not None else None) or "off"
    if not isinstance(eyes, str):
        eyes = "off"
    mode = (last.get("mode") if last is not None else None) or "-"
    blink = " blink" if (alert and mode == "babysitter") else ""
    color = EYE_HEX.get(eyes, "#26313d")
    buzz = last is not None and not is_missing(last.get("buzzer")) and int(last.get("buzzer")) == 1
    st.markdown(f"""<div class="bear">
      <div class="ptitle" style="align-self:flex-start">The bear right now</div>
      <div class="face" style="--eye:{color}; --glow:{color}88">
        <div class="ear l"></div><div class="ear r"></div><div class="head"></div>
        <div class="eye l{blink}"></div><div class="eye r{blink}"></div><div class="nose"></div></div>
      <div class="state">
        <div class="kv"><span class="k">Eyes</span><b>{eyes}{' (blinking)' if blink else ''}</b></div>
        <div class="kv"><span class="k">Buzzer</span><b style="color:{'var(--bad)' if buzz else 'var(--ok)'}">{'🔔 BEEPING' if buzz else 'quiet'}</b></div>
        <div class="kv"><span class="k">Mode</span><b>{mode}</b></div>
      </div></div>""", unsafe_allow_html=True)


def sensor_list(last, online):
    """which sensors really send data (value not null in the last message)"""
    rows = ""
    for name, chip, where, field in SENSORS:
        alive = online and last is not None and not is_missing(last.get(field))
        dot = "var(--ok)" if alive else "var(--mute)"
        rows += (f'<div class="row"><span class="dot" style="background:{dot}"></span>'
                 f'<span>{name}<br><span class="chip mono">{chip} · {where}</span></span>'
                 f'<span style="color:{dot}">{"receiving" if alive else "no data"}</span></div>')
    st.markdown(f'<div class="panel sens"><div class="ptitle">Sensors on the bear</div>{rows}</div>',
                unsafe_allow_html=True)


# ----------------------------------------------------------------- live part
@st.fragment(run_every="3s")
def console():
    if DEMO:
        demo_tick(con)
    df = pd.read_sql_query("SELECT * FROM telemetry ORDER BY ts DESC LIMIT 600", con)
    ev = pd.read_sql_query("SELECT * FROM events ORDER BY ts DESC LIMIT 12", con)
    now = time.time()

    last = df.iloc[0].to_dict() if not df.empty else None
    age = now - last["ts"] if last is not None else None
    online = age is not None and age < S.OFFLINE_AFTER_S

    def text(f):   # NULL from sqlite comes back as NaN
        v = None if last is None else last.get(f)
        return v if isinstance(v, str) else ""

    def g(f):
        v = None if last is None else last.get(f)
        return None if is_missing(v) else float(v)
    mode, alert, fw = text("mode") or "-", text("alert"), text("fw") or "C/ESP-IDF"
    rssi = g("rssi")

    conn_c = "var(--ok)" if online else "var(--bad)"
    seen = f"{int(age)} s ago" if age is not None else "never"
    st.markdown(f"""<div class="topbar">
      <div class="brand">🧸 NANNY BEAR <small>LIVE DASHBOARD{' · DEMO DATA' if DEMO else ''}</small></div>
      <div class="pills">
        <div class="pill"><span class="dot" style="background:{conn_c}"></span><b>{'ONLINE' if online else 'OFFLINE'}</b> · last msg {seen}</div>
        <div class="pill">mode <b>{mode}</b></div>
        <div class="pill">wi-fi <b class="mono">{f'{rssi:.0f} dBm' if rssi else '—'}</b></div>
        <div class="pill">fw <b class="mono">{fw}</b></div>
        <div class="pill mono">{datetime.now().strftime('%H:%M:%S')}</div>
      </div></div>""", unsafe_allow_html=True)

    if last is None:
        st.markdown('<div class="banner off">WAITING FOR FIRST MESSAGE <span>Is the bear on and connected to Wi-Fi?</span></div>', unsafe_allow_html=True)
    elif not online:
        st.markdown(f'<div class="banner bad">⚠ DEVICE OFFLINE <span>No data for {int(age)} s</span></div>', unsafe_allow_html=True)
    elif alert:
        where = "buzzer + red eyes on the bear" if mode == "babysitter" else "play mode: bear stays quiet"
        st.markdown(f'<div class="banner bad">⚠ {ALERT_LABEL.get(alert, alert.upper())} <span>{where}</span></div>', unsafe_allow_html=True)
    else:
        st.markdown('<div class="banner ok">● ALL CLEAR <span>All readings within safe limits</span></div>', unsafe_allow_html=True)

    # ---- bear + numbers ----
    left, right = st.columns([1, 3])
    with left:
        bear_card(last, alert)
    with right:
        co2, t, h = g("co2_ppm"), g("temp_c"), g("hum_pct")
        r1 = st.columns(3)
        c, s = level(co2, hi=CO2_ALERT)
        kpi(r1[0], "CO₂ · SCD30", co2, "ppm", c, f"{s} · alarm ≥ {CO2_ALERT:.0f}", decimals=0)
        c, s = level(t, lo=TEMP_LOW, hi=TEMP_HIGH, warn_margin=0.05)
        kpi(r1[1], "Temperature · AHT20", t, "°C", c, f"{s} · {TEMP_LOW:.0f}–{TEMP_HIGH:.0f} °C")
        c, s = level(h, lo=HUM_LOW, hi=HUM_HIGH, warn_margin=0.05)
        kpi(r1[2], "Humidity · AHT20", h, "%", c, f"{s} · {HUM_LOW:.0f}–{HUM_HIGH:.0f} %")
        st.write("")
        r2 = st.columns(3)
        up = g("uptime_s")
        kpi(r2[0], "Wi-Fi signal", rssi, "dBm", "var(--info)",
            ("good" if rssi > -67 else "weak") if rssi else "NO DATA", decimals=0)
        kpi(r2[1], "Bear uptime", int(up // 60) if up else None, "min", "var(--info)", "since last restart")
        kpi(r2[2], "Messages sent", int(last["seq"]) + 1 if last is not None and not is_missing(last.get("seq")) else None,
            "", "var(--info)", "every 15 s + on alarm")

    st.write("")
    # ---- charts ----
    if df.empty:
        st.info("No telemetry yet.")
    else:
        d = df.sort_values("ts").copy()
        d["time"] = (pd.to_datetime(d["ts"], unit="s", utc=True)
                     .dt.tz_convert("Europe/Amsterdam").dt.tz_localize(None))
        d = d.rename(columns={"temp_c": "temp", "hum_pct": "hum", "co2_ppm": "CO2"})
        tab_air, tab_climate = st.tabs(["🌬 Air", "🌡 Climate"])
        with tab_air:
            if d["CO2"].notna().any():
                st.altair_chart(chart(d, ["CO2"], "CO₂ (ppm) · SCD30", ["#22d3ee"], hi=CO2_ALERT), width="stretch")
            else:
                st.info("No CO₂ data yet (SCD30).")
        with tab_climate:
            a, b = st.columns(2)
            a.altair_chart(chart(d, ["temp"], "TEMPERATURE (°C) · AHT20", ["#f5a524"],
                                 lo=TEMP_LOW, hi=TEMP_HIGH), width="stretch")
            b.altair_chart(chart(d, ["hum"], "HUMIDITY (%) · AHT20", ["#3fa7ff"]), width="stretch")

    # ---- bottom row: sensors, link, events ----
    s1, s2, s3 = st.columns([1.2, 1, 1.4])
    with s1:
        sensor_list(last, online)
    with s2:
        if not df.empty:
            seqs = df["seq"].dropna().astype(int).sort_values()
            lost = int((seqs.diff().fillna(1) - 1).clip(lower=0).sum())
            day = int(pd.read_sql_query("SELECT COUNT(*) n FROM telemetry WHERE ts > ?", con,
                                        params=(now - 86400,))["n"][0])
            rate = int((df["ts"] > now - 60).sum())
        else:
            lost, day, rate = 0, 0, 0
        used = min(100, day / DAILY_QUOTA * 100)
        up = g("uptime_s")
        st.markdown(f"""<div class="panel"><div class="ptitle">Connection</div>
          <div class="kv"><span class="k">Transport</span><span class="mono">MQTT · TLS :8883</span></div>
          <div class="kv"><span class="k">Wi-Fi signal</span><span class="mono">{f'{rssi:.0f} dBm' if rssi else '—'}</span></div>
          <div class="kv"><span class="k">Bear uptime</span><span class="mono">{f'{int(up // 60)} min' if up else '—'}</span></div>
          <div class="kv"><span class="k">Messages / min</span><span class="mono">{rate}</span></div>
          <div class="kv"><span class="k">Lost (seq gaps)</span><span class="mono">{lost}</span></div>
          <div class="kv"><span class="k">Today / F1 quota</span><span class="mono">{day} / {DAILY_QUOTA}</span></div>
          <div class="bar"><div style="width:{used:.1f}%"></div></div></div>""", unsafe_allow_html=True)
    with s3:
        rows = ""
        for _, e in ev.iterrows():
            tm = datetime.fromtimestamp(e["ts"]).strftime("%H:%M:%S")
            txt = ALERT_LABEL.get(str(e["text"]), str(e["text"]))
            rows += (f'<div class="row"><span class="mono">{tm}</span>'
                     f'<span class="tag {e["kind"]}">{e["kind"]}</span><span>{txt}</span></div>')
        empty = "<span style='color:var(--mute)'>No events yet</span>"
        st.markdown(f'<div class="panel log"><div class="ptitle">Event log</div>{rows or empty}</div>',
                    unsafe_allow_html=True)


# ----------------------------------------------------------------- buttons
def call(name, payload, ok_text, log_text):
    try:
        res = hub.call_method(name, payload)
        log_cmd(log_text)
        st.toast(ok_text)
        return res
    except Exception as e:  # noqa: BLE001
        st.error(f"Bear did not answer: {e}")
        return None


def control_panel():
    desired = None
    try:
        twin = hub.get_twin()
        desired = twin["properties"]["desired"].get("mode", "-")
        reported = twin["properties"]["reported"].get("mode", "-")
        ok = desired == reported
        st.markdown(f"""<div class="panel"><div class="ptitle">Mode · device twin</div>
            <div class="kv"><span class="k">Requested</span><b>{desired}</b></div>
            <div class="kv"><span class="k">On the bear</span><b>{reported}</b></div>
            <div class="kv"><span class="k">State</span><b style="color:{'var(--ok)' if ok else 'var(--warn)'}">
            {'IN SYNC' if ok else 'WAITING FOR BEAR'}</b></div></div>""", unsafe_allow_html=True)
    except Exception as e:  # noqa: BLE001
        st.warning(f"Cannot read device twin: {e}")

    c1, c2 = st.columns(2)
    if c1.button("🌙 Babysitter", width="stretch", type="primary" if desired == "babysitter" else "secondary"):
        hub.set_mode("babysitter"); log_cmd("Mode → babysitter"); st.rerun()
    if c2.button("🎈 Play", width="stretch", type="primary" if desired == "play" else "secondary"):
        hub.set_mode("play"); log_cmd("Mode → play"); st.rerun()

    st.markdown('<div class="ptitle" style="margin-top:10px">Buzzer</div>', unsafe_allow_html=True)
    b1, b2 = st.columns(2)
    if b1.button(f"🔔 Beep {BUZZ_SECONDS} s", width="stretch"):
        call("buzz", {"seconds": BUZZ_SECONDS}, "Bear is beeping", f"Buzzer on ({BUZZ_SECONDS} s)")
    if b2.button("🔕 Stop", width="stretch"):
        call("stopBuzz", {}, "Buzzer stopped", "Buzzer stop")

    st.markdown('<div class="ptitle" style="margin-top:10px">Other</div>', unsafe_allow_html=True)
    c3, c4 = st.columns(2)
    if c3.button("💡 Identify", width="stretch"):
        call("identify", {}, "Eyes are blinking white", "Identify (eyes blink)")
    if c4.button("📡 Ping", width="stretch"):
        res = call("getStatus", {}, "Bear answered", "Ping (getStatus)")
        if res:
            st.session_state["status"] = res
    if "status" in st.session_state:
        st.json(st.session_state["status"].get("payload", {}), expanded=False)

    st.markdown("""<div class="panel" style="margin-top:12px"><div class="ptitle">What the bear does on an alarm</div>
      <div class="kv"><span class="k">Babysitter</span><span>buzzer + red blinking eyes</span></div>
      <div class="kv"><span class="k">Play</span><span>no beep (dont scare the kid)</span></div>
      <div class="kv"><span class="k">Beep button</span><span>works in both modes</span></div>
      <div class="kv"><span class="k">Phone push</span><span>sprint 2 (homelab)</span></div></div>""",
                unsafe_allow_html=True)


main, side = st.columns([3.3, 1])
with main:
    console()
with side:
    control_panel()
