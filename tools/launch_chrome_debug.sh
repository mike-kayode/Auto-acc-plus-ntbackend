#!/usr/bin/env bash
# Launches a SEPARATE debug Chrome window side-by-side with normal Chrome.
# No need to close existing Chrome: this uses its own profile folder
# (browser_profile/chrome-debug) with --remote-debugging-port=9222 so the
# worker (BROWSER_MODE=attach) can connect via CDP.
#
# Usage:
#   chmod +x tools/launch_chrome_debug.sh
#   ./tools/launch_chrome_debug.sh
# Then log in to Exness in THAT debug window, keep it OPEN, run: python3 main.py
set -euo pipefail

CHROME_CANDIDATES=(
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
  "$HOME/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
)
CHROME=""
for candidate in "${CHROME_CANDIDATES[@]}"; do
  if [[ -x "$candidate" ]]; then
    CHROME="$candidate"
    break
  fi
done
if [[ -z "$CHROME" ]]; then
  echo "Google Chrome not found in /Applications or ~/Applications." >&2
  exit 1
fi

PORT=9222
ENDPOINT="http://127.0.0.1:$PORT"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEBUG_PROFILE="$REPO_ROOT/browser_profile/chrome-debug"
mkdir -p "$DEBUG_PROFILE"

if curl -fsS "$ENDPOINT/json/version" >/dev/null 2>&1; then
  echo "Chrome CDP is already available at $ENDPOINT."
  exit 0
fi

echo "Opening SEPARATE debug Chrome (normal Chrome stays open) ..."
echo "Profile: $DEBUG_PROFILE"
echo "Log in to Exness in THAT window, keep it OPEN, then run: python3 main.py"

"$CHROME" \
  --remote-debugging-port="$PORT" \
  --remote-debugging-address=127.0.0.1 \
  "--remote-allow-origins=*" \
  --user-data-dir="$DEBUG_PROFILE" \
  "https://my.exness.com/pa/trading/accounts" \
  >/dev/null 2>&1 &

attempt=0
while (( attempt < 30 )); do
  if curl -fsS "$ENDPOINT/json/version" >/dev/null 2>&1; then
    echo "Chrome CDP is ready at $ENDPOINT."
    exit 0
  fi
  attempt=$((attempt + 1))
  sleep 1
done

echo "Chrome did not expose CDP at $ENDPOINT within 30 seconds." >&2
exit 1