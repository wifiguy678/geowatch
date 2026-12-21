"""Read Google Nest thermostats through Google's Smart Device Management (Device Access) API."""
from __future__ import annotations

import os
from dataclasses import dataclass

import requests

SDM = "https://smartdevicemanagement.googleapis.com/v1"
T = "sdm.devices.traits."


@dataclass
class Thermostat:
    name: str
    temp_f: float | None
    heat_setpoint_f: float | None   # active heat target (eco target when in Eco)
    mode: str                       # HEAT, COOL, HEATCOOL, OFF
    hvac: str                       # HEATING, COOLING, OFF
    online: bool

    @property
    def wants_heat(self) -> bool:
        return self.mode in ("HEAT", "HEATCOOL") and self.heat_setpoint_f is not None

    def deficit_f(self) -> float:
        """How far below its heat setpoint the room is (0 if not below / not heating)."""
        if not self.wants_heat or self.temp_f is None:
            return 0.0
        return max(0.0, self.heat_setpoint_f - self.temp_f)


def c_to_f(c: float | None) -> float | None:
    return None if c is None else c * 9 / 5 + 32


def access_token() -> str:
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": os.environ["NEST_CLIENT_ID"],
        "client_secret": os.environ["NEST_CLIENT_SECRET"],
        "refresh_token": os.environ["NEST_REFRESH_TOKEN"],
        "grant_type": "refresh_token",
    }, timeout=20)
    r.raise_for_status()
    return r.json()["access_token"]


def thermostats() -> list[Thermostat]:
    project = os.environ["NEST_PROJECT_ID"]
    r = requests.get(f"{SDM}/enterprises/{project}/devices",
                     headers={"Authorization": f"Bearer {access_token()}"}, timeout=20)
    r.raise_for_status()
    out = []
    for d in r.json().get("devices", []):
        if d.get("type") != "sdm.devices.types.THERMOSTAT":
            continue
        tr = d.get("traits", {})
        name = tr.get(T + "Info", {}).get("customName") or \
            next((p.get("displayName") for p in d.get("parentRelations", []) if p.get("displayName")), "Thermostat")
        eco = tr.get(T + "ThermostatEco", {})
        if eco.get("mode") == "MANUAL_ECO":
            heat_c = eco.get("heatCelsius")
            mode = "HEAT" if heat_c is not None else "OFF"
        else:
            heat_c = tr.get(T + "ThermostatTemperatureSetpoint", {}).get("heatCelsius")
            mode = tr.get(T + "ThermostatMode", {}).get("mode", "OFF")
        out.append(Thermostat(
            name=name,
            temp_f=c_to_f(tr.get(T + "Temperature", {}).get("ambientTemperatureCelsius")),
            heat_setpoint_f=c_to_f(heat_c),
            mode=mode,
            hvac=tr.get(T + "ThermostatHvac", {}).get("status", "OFF"),
            online=tr.get(T + "Connectivity", {}).get("status", "ONLINE") == "ONLINE",
        ))
    return out
