#!/usr/bin/env bash
# Oeffentliche Fassung von Crisis in Data aus dem privaten Repo erzeugen bzw. aktualisieren.
#
#   scripts/export_public.sh <pfad-zum-oeffentlichen-klon> [--commit "Nachricht"]
#
# Ablauf:
#   1. Nimmt den committeten Stand (git archive HEAD) -- nie ungesicherte oder ignorierte Dateien.
#   2. Entfernt alles, was in .public-exclude steht (Kanallisten, Betriebsnotizen, Sessions ...).
#   3. Legt die Dateien aus public/ darueber, falls es den Ordner gibt (Ersatzdateien nur fuer die oeffentliche
#      Fassung). Derzeit gibt es keine: beide Repos haben dieselben READMEs (README.md, README.de.md).
#   4. Sucht mit gitleaks nach Geheimnissen und bricht bei einem Fund ab.
#   5. Spiegelt das Ergebnis in den oeffentlichen Klon (alles ausser .git wird ersetzt) und committet dort
#      nur mit --commit. Gepusht wird nie automatisch.
set -euo pipefail

TARGET="${1:-}"; shift || true
MSG=""
[ "${1:-}" = "--commit" ] && MSG="${2:?Commit-Nachricht fehlt}"
[ -n "$TARGET" ] || { echo "Aufruf: $0 <oeffentlicher-klon> [--commit \"Nachricht\"]" >&2; exit 2; }
[ -d "$TARGET/.git" ] || { echo "$TARGET ist kein Git-Klon (erst: make public, legt den Klon aus PUBLIC_REPO an)" >&2; exit 2; }
command -v gitleaks >/dev/null || { echo "gitleaks fehlt: brew install gitleaks" >&2; exit 2; }

ROOT="$(git rev-parse --show-toplevel)"
TARGET="$(cd "$TARGET" && pwd -P)"
# Sicherheitsnetz: Der Export ersetzt im Ziel alles ausser .git. Nie ins private Repo selbst spiegeln.
[ "$TARGET" != "$(cd "$ROOT" && pwd -P)" ] || { echo "ABBRUCH: $TARGET ist das private Repo selbst." >&2; exit 2; }
case "$(git -C "$TARGET" remote get-url origin 2>/dev/null)" in
  *-private.git|*-private) echo "ABBRUCH: $TARGET zeigt auf ein privates Repo ($(git -C "$TARGET" remote get-url origin))." >&2; exit 2;;
esac
cd "$ROOT"
[ -z "$(git status --porcelain)" ] || echo "HINWEIS: ungespeicherte Aenderungen werden NICHT exportiert (nur HEAD)."

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
git archive HEAD | tar -x -C "$STAGE"

# 2. Ausschluesse (eine Zeile je Pfad oder Glob, # = Kommentar)
removed=0
while IFS= read -r pat; do
  pat="${pat%%#*}"; pat="$(echo "$pat" | xargs)"; [ -z "$pat" ] && continue
  for p in $STAGE/$pat; do
    [ -e "$p" ] || continue
    rm -rf "$p"; removed=$((removed + 1))
  done
done < .public-exclude
rm -rf "$STAGE/public" "$STAGE/.public-exclude"

# 3. Oeffentliche Ersatzdateien
if [ -d public ]; then cp -R public/. "$STAGE/"; fi

# Sicherheitsnetz: diese Dateiarten haben in einem oeffentlichen Repo nie etwas verloren
bad="$(cd "$STAGE" && find . \( -name '*.session' -o -name '*.session-journal' -o -name '.env' -o -name '*.pem' \
        -o -name '*.key' -o -name 'sessions.jsonl' -o -name 'hs_ed25519_secret_key' -o -name '*.dump' -o -name '*.sql.gz' \
        -o -name 'id_*' -o -name '*.age' \) -print)"
if [ -n "$bad" ]; then echo "ABBRUCH: verbotene Dateien im Export:"; echo "$bad"; exit 1; fi

# 4. Secret-Scan
echo "gitleaks prueft den Export ..."
if ! gitleaks dir --no-banner --redact "$STAGE"; then
  echo "ABBRUCH: gitleaks hat etwas gefunden (oben). Im privaten Repo beheben, Geheimnis erneuern, erneut exportieren."
  exit 1
fi

# 5. Spiegeln
find "$TARGET" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
cp -R "$STAGE/." "$TARGET/"
echo "Export: $removed Pfade ausgeschlossen -> $TARGET"
cd "$TARGET"
git add -A
if git diff --cached --quiet; then echo "Keine Aenderungen gegenueber dem oeffentlichen Stand."; exit 0; fi
git --no-pager diff --cached --stat | tail -5
if [ -n "$MSG" ]; then
  git commit -q -m "$MSG" && echo "Committet. Pruefen, dann: make public-push"
else
  echo "Nicht committet (Vorschau). Mit --commit \"Nachricht\" erneut aufrufen."
fi
