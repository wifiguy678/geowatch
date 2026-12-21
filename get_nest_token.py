"""One-time helper: get a Nest refresh token for the GitHub secrets.

Run on your PC:  python get_nest_token.py
You'll need the Device Access project ID and the Google Cloud OAuth client ID/secret.
"""
import urllib.parse

import requests

project = input("Device Access project ID: ").strip()
client_id = input("OAuth client ID: ").strip()
client_secret = input("OAuth client secret: ").strip()
redirect = "https://www.google.com"

url = (f"https://nestservices.google.com/partnerconnections/{project}/auth?" + urllib.parse.urlencode({
    "redirect_uri": redirect, "access_type": "offline", "prompt": "consent",
    "client_id": client_id, "response_type": "code",
    "scope": "https://www.googleapis.com/auth/sdm.service"}))
print("\n1. Open this link, sign in, and allow access to your thermostats:\n\n" + url)
print("\n2. You'll land on google.com. Copy the whole address from the address bar.")
back = input("\nPaste it here: ").strip()
code = urllib.parse.parse_qs(urllib.parse.urlparse(back).query).get("code", [back])[0]

r = requests.post("https://oauth2.googleapis.com/token", data={
    "client_id": client_id, "client_secret": client_secret, "code": code,
    "grant_type": "authorization_code", "redirect_uri": redirect}, timeout=20)
r.raise_for_status()
tok = r.json()
# The API only lists devices after one call with the new token.
requests.get(f"https://smartdevicemanagement.googleapis.com/v1/enterprises/{project}/devices",
             headers={"Authorization": f"Bearer {tok['access_token']}"}, timeout=20)
print("\nNEST_REFRESH_TOKEN =", tok.get("refresh_token"))
print("Save that as a GitHub secret, along with NEST_PROJECT_ID, NEST_CLIENT_ID and NEST_CLIENT_SECRET.")
