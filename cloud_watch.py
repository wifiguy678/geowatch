"""Cloud watchdog for the geothermal system. Texts you when the house is cold,
the tank is cold, and the compressor isn't running.

Every check (default every 5 min):
  1. Nest: is any thermostat in heat mode more than HOUSE_DROP_F below its setpoint,
     and has it been that way for HOUSE_COLD_MINUTES?          -> if not, all good.
  2. Tank: is the tank below TANK_MIN_F?                        -> if not, all good.
     (If the tank can't be read, it moves on to step 3 to be safe.)
  3. Compressor: has geothermal 2nd breaker stayed under KW_THRESHOLD for the
     last COMPRESSOR_MINUTES?                                    -> if so, text you.

It also texts if Nest or Inhab can't be reached for a long stretch, and once
more when things are back to normal.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

import requests
from pyemvue import PyEmVue
from pyemvue.enums import Scale, Unit

import nest
from tank import read_tank_f

UTC = dt.timezone.utc
STATE = Path(os.environ.get("STATE_FILE", "state/state.json"))


def env(name: str, default: str | None = None) -> str:
    v = os.environ.get(name) or default
    if not v:
        sys.exit(f"Missing setting {name}")
    return v


CIRCUIT = env("CIRCUIT_NAME", "geothermal 2nd breaker").lower()
KW = float(env("KW_THRESHOLD", "4"))
TANK_MIN_F = float(env("TANK_MIN_F", "90"))
HOUSE_DROP_F = float(env("HOUSE_DROP_F", "2"))
HOUSE_COLD_MIN = float(env("HOUSE_COLD_MINUTES", "20"))
COMPRESSOR_MIN = float(env("COMPRESSOR_MINUTES", "15"))
REALERT_MIN = int(env("REALERT_MINUTES", "120"))
DRY_RUN = os.environ.get("DRY_RUN") == "1"


def send_text(body: str) -> None:
    """Send an SMS with Twilio (and/or a push via ntfy if NTFY_TOPIC is set)."""
    body = f"GeoWatch: {body}"
    print("ALERT ->", body)
    if DRY_RUN:
        return
    sid = os.environ.get("TWILIO_ACCOUNT_SID")
    if sid:
        r = requests.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
            auth=(sid, env("TWILIO_AUTH_TOKEN")),
            data={"From": env("TWILIO_FROM"), "To": env("ALERT_PHONE"), "Body": body[:600]},
            timeout=20)
        r.raise_for_status()
    topic = os.environ.get("NTFY_TOPIC")
    if topic:
        requests.post(f"https://ntfy.sh/{topic}", data=body.encode(),
                      headers={"Priority": "high", "Title": "GeoWatch"}, timeout=20)
    if not sid and not topic:
        sys.exit("No alert channel configured (set TWILIO_* secrets or NTFY_TOPIC).")


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def save_state(s: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(s, indent=2))


def compressor() -> tuple[float, float | None, str]:
    """(kW now, peak kW over the last COMPRESSOR_MINUTES or None if no data, circuit name)."""
    vue = PyEmVue()
    if not vue.login(username=env("INHAB_EMAIL"), password=env("INHAB_PASSWORD")):
        raise RuntimeError("Inhab sign-in failed")
    gids = [d.device_gid for d in vue.get_devices()]
    usage = vue.get_device_list_usage(deviceGids=gids, instant=None,
                                      scale=Scale.MINUTE.value, unit=Unit.KWH.value)
    ch = next((c for d in usage.values() for c in d.channels.values()
               if CIRCUIT in (c.name or "").lower()), None)
    if ch is None:
        raise RuntimeError(f"no circuit named like {CIRCUIT!r}")
    now = dt.datetime.now(UTC)
    series, _ = vue.get_chart_usage(ch, now - dt.timedelta(minutes=COMPRESSOR_MIN), now,
                                    scale=Scale.MINUTE.value, unit=Unit.KWH.value)
    vals = [v * 60 for v in series if v is not None]
    return (ch.usage or 0) * 60, (max(vals) if vals else None), ch.name


def check(state: dict) -> tuple[list[str], dict]:
    """Run the three-step test. Returns (problems to text about, info for the log)."""
    now = dt.datetime.now(UTC)
    info: dict = {}

    # Step 1: Nest (skipped until Nest is set up)
    use_nest = bool(os.environ.get("NEST_REFRESH_TOKEN"))
    house = "House temp unknown (Nest not set up)"
    if use_nest:
        stats = nest.thermostats()
        cold = [t for t in stats if t.online and t.deficit_f() >= HOUSE_DROP_F]
        info["nest"] = [f"{t.name} {t.temp_f:.0f}F set {t.heat_setpoint_f or 0:.0f}F {t.hvac}" for t in stats if t.temp_f]
        offline = [t.name for t in stats if not t.online]
        if not cold:
            state.pop("cold_since", None)
            return ([f"Nest thermostat offline: {', '.join(offline)}."] if offline and len(offline) == len(stats) else []), info
        state.setdefault("cold_since", now.isoformat())
        cold_for = (now - dt.datetime.fromisoformat(state["cold_since"])).total_seconds() / 60
        info["cold_minutes"] = round(cold_for)
        if cold_for < HOUSE_COLD_MIN:
            return [], info
        worst = max(cold, key=lambda t: t.deficit_f())
        house = f"{worst.name} is {worst.temp_f:.0f}°F (set {worst.heat_setpoint_f:.0f}°F)"

    # Step 2: tank
    tank_f, tank_src = read_tank_f()
    info["tank"] = (tank_f, tank_src)
    if tank_f is not None and tank_f >= TANK_MIN_F:
        return [], info
    tank_txt = f"tank {tank_f:.0f}°F" if tank_f is not None else f"tank unknown ({tank_src})"
    if tank_f is None and not use_nest:
        # No house or tank reading yet: nothing to judge by. Just confirm Inhab works.
        kw_now, peak, _ = compressor()
        info["kw_now"], info["note"] = round(kw_now, 2), "waiting for Nest or tank probe setup"
        return [], info

    # Step 3: compressor
    kw_now, peak, name = compressor()
    info["kw_now"], info["kw_peak"] = round(kw_now, 2), peak and round(peak, 2)
    if peak is None:
        return [f"{house}, {tank_txt}, and Inhab has no recent data for the compressor circuit."], info
    if peak < KW:
        return [f"{house}, {tank_txt}, compressor only {kw_now:.1f} kW "
                f"(under {KW:g} kW for {COMPRESSOR_MIN:g} min). Geothermal may not be heating."], info
    return [], info


QUIET = os.environ.get("QUIET_LOGS") == "1"   # for public repos: don't print readings


def run_once() -> None:
    now = dt.datetime.now(UTC)
    state = load_state()
    try:
        problems, info = check(state)
    except Exception as e:  # network blip: report it only if it keeps happening
        state["errors"] = state.get("errors", 0) + 1
        print(f"{now:%H:%M:%S} check failed ({type(e).__name__})" + ("" if QUIET else f": {e}"))
        if state["errors"] == 6:
            send_text(f"Watchdog can't complete its checks ({type(e).__name__}: {str(e)[:80]}). Not watching until fixed.")
        save_state(state)
        return
    state["errors"] = 0
    if QUIET:
        print(f"{now:%H:%M:%S} {'PROBLEM' if problems else 'ok'}" + (f" ({info['note']})" if info.get("note") else ""))
    else:
        print(json.dumps({"time": now.isoformat(timespec="seconds"), **info, "problems": problems}))

    if problems:
        last = state.get("last_alert")
        if not state.get("alerting") or not last or \
                now - dt.datetime.fromisoformat(last) >= dt.timedelta(minutes=REALERT_MIN):
            send_text(" ".join(problems))
            state["last_alert"] = now.isoformat()
        state["alerting"] = True
    else:
        if state.get("alerting"):
            parts = list(info.get("nest", []))
            if info.get("tank") and info["tank"][0] is not None:
                parts.append(f"tank {info['tank'][0]:.0f}°F")
            send_text("Back to normal. " + "; ".join(parts))
        state["alerting"] = False
    state["last_check"] = now.isoformat(timespec="seconds")
    save_state(state)


try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo(os.environ.get("TIMEZONE", "America/New_York"))
except Exception:  # pragma: no cover
    TZ = UTC

def self_test() -> None:
    """At the start of each run, confirm every data source answers (no readings in the log)."""
    parts = []
    if os.environ.get("NEST_REFRESH_TOKEN"):
        try:
            parts.append(f"nest ok ({len(nest.thermostats())} thermostats)")
        except Exception as e:
            parts.append(f"nest FAILED ({type(e).__name__})")
    t, src = read_tank_f()
    parts.append("tank ok" + ("" if QUIET else f" {t}F") if t is not None else f"tank: {src}")
    try:
        compressor()
        parts.append("inhab ok")
    except Exception as e:
        parts.append(f"inhab FAILED ({type(e).__name__})")
    print("Sources: " + ", ".join(parts))


def main() -> None:
    """One check, or (with LOOP_MINUTES) a check every CHECK_SECONDS for that long."""
    if not os.environ.get("INHAB_EMAIL"):
        print("Not set up yet: add the INHAB_EMAIL and other secrets (see README). Skipping.")
        return
    loop_min = float(os.environ.get("LOOP_MINUTES", "0"))
    every = max(30, int(os.environ.get("CHECK_SECONDS", "60")))
    end = time.monotonic() + loop_min * 60
    self_test()
    while True:
        run_once()
        if time.monotonic() + every > end:
            break
        time.sleep(every)


if __name__ == "__main__":
    main()
