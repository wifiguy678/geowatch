"""Where the tank temperature comes from. Set TANK_SOURCE:

  tuya   - a Tuya / Smart Life Wi-Fi temperature probe strapped to the tank pipe,
           read through Tuya's cloud API (TUYA_API_KEY, TUYA_API_SECRET,
           TUYA_DEVICE_ID, TUYA_REGION).
  pc     - the PC camera monitor (Aosu app in BlueStacks). The cloud asks for a reading
           over the ntfy status topic and waits for the answer.
  none   - no tank reading; the compressor is checked whenever the house is cold.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time

import requests

UTC = dt.timezone.utc


def _ntfy_messages(topic: str, since: str) -> list[dict]:
    r = requests.get(f"https://ntfy.sh/{topic}/json", params={"poll": "1", "since": since}, timeout=20)
    out = []
    for line in r.text.splitlines():
        try:
            env = json.loads(line)
            if env.get("event") == "message":
                out.append(json.loads(env["message"]))
        except (ValueError, KeyError, TypeError):
            continue
    return out


def _from_pc(max_age_min: float) -> tuple[float | None, str]:
    topic = os.environ.get("NTFY_STATUS_TOPIC")
    if not topic:
        return None, "NTFY_STATUS_TOPIC not set"

    def fresh() -> dict | None:
        now = dt.datetime.now(UTC)
        for m in reversed(_ntfy_messages(topic, "2h")):
            if "tankTempF" in m and m.get("time"):
                age = now - dt.datetime.fromisoformat(m["time"])
                if age <= dt.timedelta(minutes=max_age_min):
                    return m
        return None

    m = fresh()
    if m is None:
        requests.post(f"https://ntfy.sh/{topic}", data=b"read_now", timeout=20)
        for _ in range(12):                      # PC has ~2 min to open the camera and answer
            time.sleep(10)
            m = fresh()
            if m:
                break
    if m is None:
        return None, "PC camera monitor didn't answer (PC off?)"
    if not m.get("readable") or m.get("tankTempF") is None:
        return None, f"camera image unreadable ({m.get('note', '')})"
    return float(m["tankTempF"]), "camera"


TEMP_CODES = ("real_temp_f", "real_temp", "temp_current_f", "temp_current", "va_temperature", "temp_value",
              "temp_current_external", "temp_indoor", "cur_temp", "temperature")


def tuya_status() -> dict:
    import tinytuya
    cloud = tinytuya.Cloud(apiRegion=os.environ.get("TUYA_REGION", "us"),
                           apiKey=os.environ["TUYA_API_KEY"],
                           apiSecret=os.environ["TUYA_API_SECRET"],
                           apiDeviceID=os.environ["TUYA_DEVICE_ID"])
    dev = os.environ["TUYA_DEVICE_ID"]
    r = cloud.getstatus(dev)
    if not isinstance(r, dict) or not r.get("success"):
        raise RuntimeError(f"Tuya error: {r}")
    st = {d["code"]: d["value"] for d in r.get("result", [])}
    # The basic status call only returns "standard" data points. Many probes keep the
    # temperature in a device-specific one, which the shadow-properties call includes.
    sh = cloud.cloudrequest(f"/v2.0/cloud/thing/{dev}/shadow/properties")
    if isinstance(sh, dict) and sh.get("success"):
        for p in (sh.get("result") or {}).get("properties", []):
            if p.get("code") and p.get("code") not in st:
                st[p["code"]] = p.get("value")
    return st


def _from_tuya() -> tuple[float | None, str]:
    st = tuya_status()
    code = os.environ.get("TUYA_TEMP_CODE") or next((c for c in TEMP_CODES if c in st), None)
    if code is None or st.get(code) is None:
        return None, f"probe reports no temperature (codes: {', '.join(st)})"
    v = float(st[code])
    scale = float(os.environ.get("TUYA_TEMP_SCALE", "0") or 0)
    if scale:
        v /= scale
    elif v > 250:          # many Tuya probes report tenths of a degree
        v /= 10
    unit = (os.environ.get("TUYA_TEMP_UNIT") or
            ("F" if code.endswith("_f") or str(st.get("temp_unit_convert", "c")).lower() == "f" else "C")).upper()
    f = v if unit == "F" else v * 9 / 5 + 32
    # Calibration: a probe strapped to a pipe can read differently from the tank display.
    f += float(os.environ.get("TUYA_TEMP_OFFSET_F", "0") or 0)
    return round(f, 1), "probe"


def read_tank_f(max_age_min: float = 10) -> tuple[float | None, str]:
    """Returns (temperature °F or None, where it came from / why it's missing)."""
    src = os.environ.get("TANK_SOURCE", "none").lower()
    try:
        if src == "tuya":
            return _from_tuya()
        if src == "pc":
            return _from_pc(max_age_min)
        if src == "none":
            return None, "no tank sensor configured"
        return None, f"unknown TANK_SOURCE {src!r}"
    except Exception as e:
        return None, f"tank read failed ({type(e).__name__})"
