# GeoWatch cloud watchdog

Runs on GitHub around the clock and checks every 5 minutes, with no computer needed. It
texts you when the geothermal system isn't keeping up.

## The test, every 5 minutes

1. **Nest:** Is any thermostat in heat mode at least **2°F below its setpoint**, and has
   it stayed that way for **20 minutes**? If not, everything is fine.
2. **Tank:** Is the HydroZone tank **below 90°F**? If it's warm, everything is fine. If
   the tank can't be read, it goes on to step 3 to be safe.
3. **Compressor:** Has **geothermal 2nd breaker** stayed **under 4 kW for 15 minutes**?
   If so, you get a text such as *"Living Room is 64°F (set 68°F), tank 85°F, compressor
   only 0.2 kW. Geothermal may not be heating."*

While the problem continues, it re-texts every 2 hours. It texts once more when things
are back to normal. It also texts if it can't reach Nest or Inhab for about 30 minutes.

Every threshold can be changed with a repo variable: `HOUSE_DROP_F`,
`HOUSE_COLD_MINUTES`, `TANK_MIN_F`, `KW_THRESHOLD`, `COMPRESSOR_MINUTES`,
`CIRCUIT_NAME`, `CHECK_SECONDS`.

## Setup

1. **Public GitHub repo** with these files. Running all the time uses about 40,000 Actions
   minutes a month. That's free for public repos, but a private repo only gets 2,000 free.
   Your passwords stay in encrypted secrets, which are never shown. The logs show only
   "ok" or "PROBLEM".
2. **Inhab:** add the secrets `INHAB_EMAIL` and `INHAB_PASSWORD`.
3. **Texts (Twilio):**
   - Buy a toll-free number and submit Twilio's toll-free verification form. Approval
     usually takes a few days.
   - Add the secrets `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM` (e.g. `+18885551234`)
     and `ALERT_PHONE` (e.g. `+17325551234`).
   - Until Twilio is approved, you can use free push alerts instead: add the secret
     `NTFY_TOPIC` (a long random name) and subscribe to it in the ntfy iPhone app.
4. **Nest** (Google Device Access, one-time $5):
   - Create a Google Cloud project. Enable the **Smart Device Management API**. Create an
     OAuth client of type "Web application" with redirect URI `https://www.google.com`.
   - Set the OAuth consent screen to **In production**. In "Testing" mode, Google expires
     the sign-in after 7 days.
   - At console.nest.google.com/device-access, pay the $5 fee and create a project using that
     OAuth client ID. Note the project ID.
   - On your PC, run `python get_nest_token.py` and follow the prompts.
   - Add the secrets `NEST_PROJECT_ID`, `NEST_CLIENT_ID`, `NEST_CLIENT_SECRET` and
     `NEST_REFRESH_TOKEN`.
5. **Tank temperature (Tuya Wi-Fi probe):**
   - Set up the probe in the **Smart Life** (or Tuya) app.
   - Strap the probe tightly to the tank's hot outlet pipe and wrap it with pipe
     insulation. A pipe surface reads a few degrees below the water, so compare it once
     with the HydroZone display and adjust `TANK_MIN_F` if needed.
   - Create a free account at platform.tuya.com. Create a Cloud project (Smart Home,
     data center **Western America**). Under Devices, link your Smart Life app account by
     scanning the QR code.
   - Copy the project's **Access ID** and **Access Secret**, and the probe's **Device ID**.
   - On your PC, run `python tuya_test.py` to check that it reads the right temperature.
   - Add the secrets `TUYA_API_KEY` (Access ID), `TUYA_API_SECRET` and `TUYA_DEVICE_ID`.
     If your project is in a different data center, set the variable `TUYA_REGION`
     (`ue` = Eastern America).
   - Tuya's free API plan has to be renewed in the developer console every few months. It
     emails you before it lapses. If the probe can't be read, the watchdog still checks the
     compressor whenever the house is cold.
   - Other options for `TANK_SOURCE`: `pc` (PC camera monitor) or `none`.
6. **Test it.** Go to Actions > Geothermal watchdog > Run workflow and tick "Send a test text".

## Notes

- Inhab has no official API. This uses the Emporia cloud endpoints (via the open-source
  PyEmVue library) that Inhab appears to run on. Run `inhab_test.py` on your PC once to
  confirm your login works with it.
- Google's Nest API reads each thermostat's own temperature, setpoint and heating
  status. It doesn't appear to expose the separate Nest room sensors.
