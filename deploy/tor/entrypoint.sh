#!/bin/sh
# Tor only accepts IP:port in HiddenServicePort. The compose service name is resolved here on start.
set -eu
HOST="${TOR_TARGET_HOST:-app}"
PORT="${TOR_TARGET_PORT:-8000}"
IP=""
for i in $(seq 1 30); do
  IP="$(getent hosts "$HOST" | awk '{print $1; exit}')" || true
  [ -n "$IP" ] && break
  sleep 2
done
[ -n "$IP" ] || { echo "Could not resolve $HOST (is the service running?)" >&2; exit 1; }
sed "s|__TARGET__|${IP}:${PORT}|" /etc/tor/torrc.template > /tmp/torrc
echo "Hidden Service -> ${IP}:${PORT}"
exec tor -f /tmp/torrc
