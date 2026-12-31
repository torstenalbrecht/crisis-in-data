#!/usr/bin/env bash
# Creates one systemd service and timer file per job from deploy/jobs.conf.
#   sudo ./deploy/install-timers.sh [--dry-run] [--out DIR]
# --dry-run     only show what would be created (writes nothing, starts nothing)
# --project-dir D  force the project folder (otherwise: folder with docker-compose.yml above the script)
# --conf FILE   another jobs.conf
# --out DIR     write the units to DIR instead of /etc/systemd/system (for checking)
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR=""
CONF=""
OUT=/etc/systemd/system
DRY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1 ;;
    --out) OUT="$2"; shift ;;
    --project-dir) PROJECT_DIR="$2"; shift ;;
    --conf) CONF="$2"; shift ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac; shift
done
# Project folder = nearest folder above this script with a docker-compose.yml (no matter which subfolder it is in)
if [ -z "$PROJECT_DIR" ]; then
  d="$HERE"
  while [ "$d" != / ]; do
    for f in docker-compose.yml docker-compose.yaml compose.yml compose.yaml; do [ -f "$d/$f" ] && PROJECT_DIR="$d" && break 2; done
    d="$(dirname "$d")"
  done
fi
[ -n "$PROJECT_DIR" ] || { echo "Project folder (with docker-compose.yml) not found -> give --project-dir /path" >&2; exit 2; }
[ -n "$CONF" ] || CONF="$HERE/jobs.conf"
[ -f "$CONF" ] || { echo "jobs.conf not found: $CONF (put it next to the script or give --conf)" >&2; exit 2; }
echo "Project folder: $PROJECT_DIR"
DOCKER="$(command -v docker || echo /usr/bin/docker)"
FLOCK="$(command -v flock || echo /usr/bin/flock)"
[ "$DRY" = 1 ] || mkdir -p "$OUT"

trim() { local v="$*"; v="${v#"${v%%[![:space:]]*}"}"; echo "${v%"${v##*[![:space:]]}"}"; }
written=(); skipped=()

while IFS='|' read -r name cal cmd tmo; do
  name="$(trim "$name")"; [[ -z "$name" || "$name" == \#* ]] && continue
  cal="$(trim "$cal")"; cmd="$(trim "$cmd")"; tmo="$(trim "$tmo")"
  if [ "$cmd" = auto ]; then
    if [ ! -f "$PROJECT_DIR/scripts/run_${name}.py" ]; then skipped+=("$name (scripts/run_${name}.py is missing)"); continue; fi
    cmd="python3 scripts/run_${name}.py"
  fi
  unit="cid-job-${name}"
  svc="[Unit]
Description=Crisis in Data Job: ${name}
After=docker.service
Requires=docker.service
OnFailure=crisisindata-failure@%n.service

[Service]
Type=oneshot
WorkingDirectory=${PROJECT_DIR}
# Fixed container name: if systemd aborts the job (timeout), that only ends the compose client --
# the container would keep running and pile up with the next runs. So remove the container of this
# job by force before and after.
ExecStartPre=-${DOCKER} rm -f ${unit}
# flock: if the job is still running (e.g. after a restart), no second one starts
ExecStart=${FLOCK} -n /run/lock/${unit}.lock ${DOCKER} compose run --rm -T --name ${unit} -e PYTHONPATH=/app app ${cmd}
ExecStopPost=-${DOCKER} rm -f ${unit}
TimeoutStartSec=${tmo:-30}min
Nice=5
"
  tmr="[Unit]
Description=Crisis in Data Timer: ${name}

[Timer]
OnCalendar=${cal}
Persistent=true
RandomizedDelaySec=45
AccuracySec=30s
Unit=${unit}.service

[Install]
WantedBy=timers.target
"
  if [ "$DRY" = 1 ]; then
    printf '%-14s %-22s %s\n' "$name" "$cal" "$cmd"
  else
    printf '%s' "$svc" > "$OUT/${unit}.service"; printf '%s' "$tmr" > "$OUT/${unit}.timer"
  fi
  written+=("$name")
done < "$CONF"

if [ "$DRY" != 1 ]; then
  sed -e "s|__PROJECT_DIR__|${PROJECT_DIR}|g" -e "s|__DOCKER__|${DOCKER}|g" "$HERE/crisisindata-failure@.service" > "$OUT/crisisindata-failure@.service"
fi

# scripts/run_*.py that don't occur in jobs.conf
for f in "$PROJECT_DIR"/scripts/run_*.py; do
  [ -e "$f" ] || continue; b="$(basename "$f" .py)"; b="${b#run_}"
  grep -Eq "^[[:space:]]*${b}[[:space:]]*\|" "$CONF" || echo "NOTE: scripts/run_${b}.py has no entry in jobs.conf (no timer)"
done
for s in "${skipped[@]:-}"; do [ -n "$s" ] && echo "uebersprungen: $s"; done

if [ "$DRY" = 1 ]; then echo "(dry-run: nothing written)"; exit 0; fi
[ "$OUT" = /etc/systemd/system ] || { echo "Units are in $OUT (not enabled)."; exit 0; }

# switch off and remove cid-job-* units that are no longer in jobs.conf (e.g. after the change to the data site)
for t in "$OUT"/cid-job-*.timer; do
  [ -e "$t" ] || continue
  n="$(basename "$t" .timer)"; n="${n#cid-job-}"
  if [[ " ${written[*]} " != *" ${n} "* ]]; then
    echo "removing outdated job: cid-job-${n}"
    systemctl disable --now "cid-job-${n}.timer" 2>/dev/null || true
    rm -f "$OUT/cid-job-${n}.timer" "$OUT/cid-job-${n}.service"
  fi
done
systemctl daemon-reload
for n in "${written[@]}"; do systemctl enable --now "cid-job-${n}.timer"; done
echo; systemctl list-timers 'cid-job-*' --no-pager
