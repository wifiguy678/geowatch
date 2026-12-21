"""One-time helper: get a Nest refresh token for the GitHub secrets.

Run on your PC:  python get_nest_token.py
You'll need the Device Access project ID and the Google Cloud OAuth client ID/secret.
"""
import urllib.parse
import webbrowser

import requests

project = input("Device Access project ID: ").strip()
client_id = input("OAuth client ID: ").strip()
client_secret = input("OAuth client secret: ").strip()
redirect = "https://www.google.com"

url = (f"https://nestservices.google.com/partnerconnections/{project}/auth?" + urllib.parse.urlencode({
    "redirect_uri": redirect, "access_type": "offline", "prompt": "consent",
    "client_id": client_id, "response_type": "code",
    "scope": "https://www.googleapis.com/auth/sdm.service"}))
print("\n1. Your browser should open now. Sign in and allow access to your thermostats.")
print("   (If it doesn't open, Ctrl+click this link:)\n\n" + url)
webbrowser.open(url)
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
with open("nest_secrets.txt", "w") as f:
    f.write(f"NEST_PROJECT_ID\n{project}\n\nNEST_CLIENT_ID\n{client_id}\n\n"
            f"NEST_CLIENT_SECRET\n{client_secret}\n\nNEST_REFRESH_TOKEN\n{tok.get('refresh_token')}\n")
print("\nDone! The four secrets are saved in nest_secrets.txt and open in Notepad now.")
print("Copy each into GitHub, then delete nest_secrets.txt.")
import os, subprocess
try:
    subprocess.Popen(["notepad.exe", os.path.abspath("nest_secrets.txt")])
except OSError:
    pass
