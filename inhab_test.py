"""Test whether an Inhab Energy login works with Emporia's cloud API.

Run on your PC:
    pip install pyemvue
    python inhab_test.py

It asks for your Inhab email and password (the password is not shown or saved)
and prints the live power of each circuit it can see.
"""
import getpass
import sys

from pyemvue import PyEmVue
from pyemvue.enums import Scale, Unit

email = input("Inhab email: ").strip()
password = getpass.getpass("Inhab password (hidden): ")

vue = PyEmVue()
try:
    ok = vue.login(username=email, password=password)
except Exception as e:  # noqa: BLE001
    print(f"\nLogin failed with an error: {type(e).__name__}: {e}")
    print("This likely means Inhab accounts use a separate login system from Emporia.")
    sys.exit(1)

if not ok:
    print("\nLogin was refused. Check the email/password, or Inhab may use a separate login system.")
    sys.exit(1)

print("\nLogin worked! Devices on this account:")
devices = vue.get_devices()
gids = []
for d in devices:
    print(f"  - {d.device_name or d.model} (id {d.device_gid}, model {d.model}, firmware {d.firmware})")
    gids.append(d.device_gid)

if not gids:
    print("No devices found on this account.")
    sys.exit(0)

usage = vue.get_device_list_usage(deviceGids=gids, instant=None, scale=Scale.SECOND.value, unit=Unit.KWH.value)
print("\nLive power by circuit:")
for gid, dev in usage.items():
    for ch in dev.channels.values():
        watts = (ch.usage or 0) * 3600 * 1000  # kWh over 1 second -> watts
        print(f"  {ch.name or ch.channel_num:<30} {watts:8.0f} W")
