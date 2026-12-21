"""Check the Tuya probe from your PC: prints everything it reports and the tank temp.

    pip install tinytuya
    python tuya_test.py
"""
import os
import getpass

os.environ.setdefault("TUYA_REGION", input("Tuya data center (us = Western America, ue = Eastern America) [us]: ").strip() or "us")
os.environ["TUYA_API_KEY"] = input("Access ID: ").strip()
os.environ["TUYA_API_SECRET"] = getpass.getpass("Access Secret (hidden): ").strip()
os.environ["TUYA_DEVICE_ID"] = input("Device ID: ").strip()

import tank  # noqa: E402

print("\nEverything the probe reports:")
for k, v in tank.tuya_status().items():
    print(f"  {k}: {v}")
print("\nTank temperature as GeoWatch reads it:", tank._from_tuya())
