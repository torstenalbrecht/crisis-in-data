"""Notifications to all channels that are set up: ntfy, Telegram bot, Signal.

    python -m app.notify "Title" "Text"     # e.g. from the systemd OnFailure service
    python -m app.notify --test             # test message to all channels

Signal runs via the container signal-cli-rest-api (bbernhard/signal-cli-rest-api):
  SIGNAL_API_URL      http://signal:8080
  SIGNAL_SENDER       your own bot number in the format +49...
  SIGNAL_RECIPIENTS   comma-separated: numbers (+49...) and/or group IDs (group.xxxxx)
A channel that is not set up is skipped silently. An error in one channel
does not stop the others; send() returns True if at least one worked.
"""
import logging
import os
import re
import sys

import httpx

logger = logging.getLogger(__name__)

_E164 = re.compile(r"^\+\d{6,15}$")
_GROUP = re.compile(r"^group\.[A-Za-z0-9+/=_-]{8,}$")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


def signal_recipients(raw: str) -> list:
    """Only valid recipients: numbers (+49...), account UUIDs or group. IDs; discard the rest with a warning.
    The UUID is needed if the recipient has set "Who can find me by number: Nobody" in Signal."""
    out = []
    for r in (x.strip() for x in (raw or "").split(",")):
        if not r:
            continue
        if _E164.match(r) or _GROUP.match(r) or _UUID.match(r):
            out.append(r)
        else:
            logger.warning("Signal recipient ignored (expected +49... or group.…): %s", r[:4] + "…")
    return out


def _ntfy(title: str, message: str) -> bool:
    url = os.environ.get("NTFY_URL")
    if not url:
        return False
    headers = {"Title": "Crisis in Data"}                     # HTTP-Header: ASCII/Latin-1
    if os.environ.get("NTFY_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['NTFY_TOKEN']}"
    body = f"{title}\n{message}" if title and title != "Crisis in Data" else message
    httpx.post(url, content=body.encode("utf-8"), headers=headers, timeout=15).raise_for_status()
    return True


def _telegram(title: str, message: str) -> bool:
    tok, chat = os.environ.get("ALERT_TELEGRAM_BOT_TOKEN"), os.environ.get("ALERT_TELEGRAM_CHAT_ID")
    if not (tok and chat):
        return False
    httpx.post(f"https://api.telegram.org/bot{tok}/sendMessage",
               json={"chat_id": chat, "text": f"{title}\n{message}"}, timeout=15).raise_for_status()
    return True


def _signal(title: str, message: str) -> bool:
    api, sender = os.environ.get("SIGNAL_API_URL", "").rstrip("/"), os.environ.get("SIGNAL_SENDER", "").strip()
    recipients = signal_recipients(os.environ.get("SIGNAL_RECIPIENTS", ""))
    if not (api and sender and recipients):
        return False
    if not _E164.match(sender):
        raise ValueError("SIGNAL_SENDER must be a number in the format +49...")
    r = httpx.post(f"{api}/v2/send", json={"message": f"{title}\n{message}", "number": sender,
                                           "recipients": recipients}, timeout=30)
    if r.status_code >= 400:
        raise RuntimeError(f"Signal-API {r.status_code}: {r.text[:200]}")
    return True


CHANNELS = (("ntfy", _ntfy), ("Telegram", _telegram), ("Signal", _signal))


def send(title: str, message: str) -> bool:
    sent = False
    for name, fn in CHANNELS:
        try:
            sent = fn(title, message) or sent
        except Exception:
            logger.exception("%s notification failed", name)
    if not sent:
        logger.warning("No notification sent (no channel set up or all of them failed): %s",
                       message[:200])
    return sent


def configured() -> list:
    """Names of the channels that are set up (without sending)."""
    env = os.environ.get
    out = []
    if env("NTFY_URL"):
        out.append("ntfy")
    if env("ALERT_TELEGRAM_BOT_TOKEN") and env("ALERT_TELEGRAM_CHAT_ID"):
        out.append("Telegram")
    if env("SIGNAL_API_URL") and env("SIGNAL_SENDER") and signal_recipients(env("SIGNAL_RECIPIENTS", "")):
        out.append("Signal")
    return out


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = sys.argv[1:]
    if args[:1] == ["--test"]:
        print("Set up:", ", ".join(configured()) or "nothing")
        ok = send("Crisis in Data", "Test message: notifications work.")
    elif len(args) >= 2:
        ok = send(args[0], " ".join(args[1:]))
    else:
        print(__doc__)
        sys.exit(2)
    sys.exit(0 if ok else 1)
