#!/usr/bin/env bash
# Create or update the public version of Crisis in Data from the private repo.
#
#   scripts/export_public.sh <path-to-public-clone> [--commit "message"]
#
# Steps:
#   1. Takes the committed state (git archive HEAD) -- never unsaved or ignored files.
#   2. Removes everything listed in .public-exclude (channel lists, operating notes, sessions ...).
#   3. Puts the files from public/ on top, if the folder exists (replacement files only for the public
#      version). There are none at the moment: both repos have the same README (README.md).
#   4. Searches for secrets with gitleaks and aborts if it finds any.
#   5. Mirrors the result into the public clone (everything except .git is replaced) and commits there
#      only with --commit. It never pushes automatically.
set -euo pipefail

TARGET="${1:-}"; shift || true
MSG=""
[ "${1:-}" = "--commit" ] && MSG="${2:?commit message is missing}"
[ -n "$TARGET" ] || { echo "Usage: $0 <public-clone> [--commit \"message\"]" >&2; exit 2; }
[ -d "$TARGET/.git" ] || { echo "$TARGET is not a Git clone (first: make public, creates the clone from PUBLIC_REPO)" >&2; exit 2; }
command -v gitleaks >/dev/null || { echo "gitleaks is missing: brew install gitleaks" >&2; exit 2; }

ROOT="$(git rev-parse --show-toplevel)"
TARGET="$(cd "$TARGET" && pwd -P)"
# Safety net: the export replaces everything in the target except .git. Never mirror into the private repo itself.
[ "$TARGET" != "$(cd "$ROOT" && pwd -P)" ] || { echo "ABORT: $TARGET is the private repo itself." >&2; exit 2; }
case "$(git -C "$TARGET" remote get-url origin 2>/dev/null)" in
  *-private.git|*-private) echo "ABORT: $TARGET points to a private repo ($(git -C "$TARGET" remote get-url origin))." >&2; exit 2;;
esac
cd "$ROOT"
[ -z "$(git status --porcelain)" ] || echo "NOTE: uncommitted changes are NOT exported (HEAD only)."

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
git archive HEAD | tar -x -C "$STAGE"

# 2. Exclusions (one line per path or glob, # = comment)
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

# Safety net: these file types never belong in a public repo
bad="$(cd "$STAGE" && find . \( -name '*.session' -o -name '*.session-journal' -o -name '.env' -o -name '*.pem' \
        -o -name '*.key' -o -name 'sessions.jsonl' -o -name 'hs_ed25519_secret_key' -o -name '*.dump' -o -name '*.sql.gz' \
        -o -name 'id_*' -o -name '*.age' \) -print)"
if [ -n "$bad" ]; then echo "ABORT: forbidden files in the export:"; echo "$bad"; exit 1; fi

# 4. Secret-Scan
echo "gitleaks is checking the export ..."
if ! gitleaks dir --no-banner --redact "$STAGE"; then
  echo "ABORT: gitleaks found something (above). Fix it in the private repo, renew the secret, export again."
  exit 1
fi

# 5. Mirror
find "$TARGET" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
cp -R "$STAGE/." "$TARGET/"
echo "Export: $removed paths excluded -> $TARGET"
cd "$TARGET"
git add -A
if git diff --cached --quiet; then echo "No changes compared with the public state."; exit 0; fi
git --no-pager diff --cached --stat | tail -5
if [ -n "$MSG" ]; then
  git commit -q -m "$MSG" && echo "Committed. Check it, then: make public-push"
else
  echo "Not committed (preview). Run again with --commit \"message\"."
fi
