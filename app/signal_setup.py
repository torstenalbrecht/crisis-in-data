"""Set up the Signal bot for alerts (talks to the compose service "signal", signal-cli-rest-api).

    python -m app.signal_setup register +49151... [--captcha signalcaptcha://...] [--voice]
    python -m app.signal_setup verify   +49151... 123456 [--pin 1234]
    python -m app.signal_setup profile  +49151... "Crisis in Data alerts"
    python -m app.signal_setup groups   +49151...
    python -m app.signal_setup join     +49151... group.xxxx      # accept a group invitation
    python -m app.signal_setup contacts +49151...                 # who has written to the bot (UUIDs)
    python -m app.signal_setup pin      +49151... 123456          # PIN + Registrierungssperre
    python -m app.signal_setup privacy  +49151...                 # hide the number, can't be found by number
    python -m app.signal_setup username +49151... crisisindata # username + link for the contact page
    python -m app.signal_setup link     +49151... "sgnl://linkdevice?uuid=..."  # Signal Desktop o. a. verknuepfen
    python -m app.signal_setup devices  +49151...                 # verknuepfte Geraete
    python -m app.signal_setup unlink   +49151... 2               # remove a device (ID from 'devices')
    python -m app.signal_setup about

Address of the service: SIGNAL_API_URL (default http://signal:8080).
"""
import argparse
import os
import re
import sys

import httpx

E164 = re.compile(r"^\+\d{6,15}$")


def api() -> str:
    return os.environ.get("SIGNAL_API_URL", "http://signal:8080").rstrip("/")


def _check_number(n: str) -> str:
    n = n.replace(" ", "")
    if not E164.match(n):
        sys.exit(f"Please give the number in international format, e.g. +4915112345678 (not: {n})")
    return n


def _show(r: httpx.Response, ok_text: str) -> int:
    if r.status_code < 300:
        print(ok_text)
        return 0
    try:
        err = r.json().get("error") or r.text
    except Exception:
        err = r.text
    print(f"Error {r.status_code}: {err}")
    low = str(err).lower()
    if "captcha" in low:
        print("-> Signal requires a captcha: solve https://signalcaptchas.org/registration/generate.html,\n"
              "   copy the link 'Open Signal' (signalcaptcha://...) and register again with --captcha IMMEDIATELY.")
    elif "rate" in low or r.status_code == 429:
        print("-> Too many attempts. Wait a few hours, then try again.")
    elif "voice" in low:
        print("-> For a voice call, try an SMS registration first, wait 60 s, then use --voice.")
    return 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("register"); r.add_argument("number"); r.add_argument("--captcha"); r.add_argument("--voice", action="store_true")
    v = sub.add_parser("verify"); v.add_argument("number"); v.add_argument("code"); v.add_argument("--pin")
    p = sub.add_parser("profile"); p.add_argument("number"); p.add_argument("name")
    g = sub.add_parser("groups"); g.add_argument("number")
    j = sub.add_parser("join"); j.add_argument("number"); j.add_argument("group")
    k = sub.add_parser("contacts"); k.add_argument("number")
    q = sub.add_parser("pin"); q.add_argument("number"); q.add_argument("pin")
    pr = sub.add_parser("privacy"); pr.add_argument("number")
    u = sub.add_parser("username"); u.add_argument("number"); u.add_argument("name")
    ln = sub.add_parser("link"); ln.add_argument("number"); ln.add_argument("uri")
    dv = sub.add_parser("devices"); dv.add_argument("number")
    ul = sub.add_parser("unlink"); ul.add_argument("number"); ul.add_argument("device_id", type=int)
    sub.add_parser("about")
    a = ap.parse_args(argv)
    base = api()
    with httpx.Client(timeout=90) as c:
        if a.cmd == "about":
            return _show(c.get(f"{base}/v1/about"), "Signal service reachable.")
        n = _check_number(a.number)
        if a.cmd == "register":
            body = {"use_voice": bool(a.voice)}
            if a.captcha:
                body["captcha"] = a.captcha.strip()
            return _show(c.post(f"{base}/v1/register/{n}", json=body),
                         "Registration started. The code arrives by " + ("phone call" if a.voice else "SMS") +
                         f".\nContinue with: python -m app.signal_setup verify {n} <code>")
        if a.cmd == "verify":
            body = {"pin": a.pin} if a.pin else None
            code = re.sub(r"\D", "", a.code)
            return _show(c.post(f"{base}/v1/register/{n}/verify/{code}", json=body),
                         f"Number {n} is registered.\nContinue with: python -m app.signal_setup profile {n} \"Crisis in Data alerts\"")
        if a.cmd == "profile":
            return _show(c.put(f"{base}/v1/profiles/{n}", json={"name": a.name}), f"Profile name set: {a.name}")
        if a.cmd == "pin":
            pin = a.pin.strip()
            if not re.fullmatch(r"\S{4,}", pin):
                sys.exit("PIN: at least 4 characters, no spaces")
            return _show(c.post(f"{base}/v1/accounts/{n}/pin", json={"pin": pin}),
                         "PIN set, registration lock active. Store the PIN in your password manager.")
        if a.cmd == "privacy":
            return _show(c.put(f"{base}/v1/accounts/{n}/settings",
                               json={"discoverable_by_number": False, "share_number": False}),
                         "Number hidden and can no longer be found by number.")
        if a.cmd == "username":
            name = a.name.strip().lstrip("@")
            resp = c.post(f"{base}/v1/accounts/{n}/username", json={"username": name})
            if resp.status_code >= 300:
                return _show(resp, "")
            data = resp.json() if resp.content else {}
            print(f"Benutzername: {data.get('username', name)}")
            if data.get("username_link"):
                print(f"Link:         {data['username_link']}")
            print("\nIn die .env:\n"
                  f"SIGNAL_USERNAME={data.get('username', name)}\n"
                  f"SIGNAL_URL={data.get('username_link', '')}")
            return 0
        if a.cmd == "link":
            uri = a.uri.strip()
            if not uri.startswith("sgnl://linkdevice?"):
                sys.exit("Expects the content of the QR code, starting with sgnl://linkdevice? (in quotes)")
            return _show(c.post(f"{base}/v1/devices/{n}", json={"uri": uri}),
                         f"Device linked. Check with: python -m app.signal_setup devices {n}")
        if a.cmd == "devices":
            resp = c.get(f"{base}/v1/devices/{n}")
            if resp.status_code >= 300:
                return _show(resp, "")
            from datetime import datetime, timezone
            for d in resp.json() or []:
                seen = d.get("last_seen_timestamp")
                seen = datetime.fromtimestamp(seen / 1000, timezone.utc).strftime("%Y-%m-%d") if seen else "-"
                print(f"{d.get('id')}   {d.get('name') or '(no name)'}   last active {seen}")
            return 0
        if a.cmd == "unlink":
            if a.device_id == 1:
                sys.exit("Device 1 is the main device (this server) and can't be removed.")
            return _show(c.delete(f"{base}/v1/devices/{n}/{a.device_id}"), f"Device {a.device_id} removed.")
        if a.cmd == "join":
            from urllib.parse import quote
            gid = a.group.strip()
            if not gid.startswith("group."):
                sys.exit("Please give the group ID as shown by 'groups' (starts with group.)")
            return _show(c.post(f"{base}/v1/groups/{n}/{quote(gid, safe='')}/join"),
                         "Invitation accepted. Test it now: python -m app.notify --test")
        if a.cmd == "contacts":
            resp = c.get(f"{base}/v1/contacts/{n}")
            if resp.status_code >= 300:
                return _show(resp, "")
            rows = resp.json() or []
            if not rows:
                print("No contacts. Send a message to the bot number from your own phone, wait 1 minute, try again.")
            for k in rows:
                print(f"{k.get('uuid') or '-'}   {k.get('number') or '(number hidden)'}   {k.get('profile_name') or k.get('name') or ''}")
            if rows:
                print("\nEnter the UUID as SIGNAL_RECIPIENTS if sending to the number fails with UNREGISTERED.")
            return 0
        if a.cmd == "groups":
            resp = c.get(f"{base}/v1/groups/{n}")
            if resp.status_code >= 300:
                return _show(resp, "")
            groups = resp.json() or []
            if not groups:
                print("No groups. Add the bot number to a group in the Signal app, wait 1-2 minutes, try again.")
            for grp in groups:
                pending = grp.get("pending_invites") or grp.get("pendingInvites") or []
                member = n in (grp.get("members") or [])
                state = "member" if member else ("INVITED -> accept with 'join'" if n in pending else "?")
                print(f"{grp.get('id')}   {grp.get('name')}   [{state}]")
            if groups:
                print("\nEnter the line with 'group.' as SIGNAL_RECIPIENTS in .env.")
            return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
