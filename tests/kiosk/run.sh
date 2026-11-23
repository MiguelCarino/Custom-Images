#!/usr/bin/env bash
# tests/kiosk/run.sh — test the kiosk's own programs (carino-menu, carino-support, carino-checkin,
# carino-wallpaper, carino-notice, the session, the openbox theme) against this working tree.
#
#   tests/kiosk/run.sh            lint + unit tests + screenshots of every page (English, Spanish)
#   tests/kiosk/run.sh --no-gui   lint + unit tests
#
# Needs podman and a built meeting image (./build.sh build meeting); the image only provides the
# programs' surroundings: this tree's files are copied over it in a throwaway container, so nothing
# has to be rebuilt to test a change. Screenshots and a contact sheet go to tests/kiosk/out/.
set -uo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
IMAGE=${CARINO_TEST_IMAGE:-localhost/carino-meeting:latest}
OUT=$ROOT/tests/kiosk/out
GUI=1
[[ ${1:-} == --no-gui ]] && GUI=0
fail=0

say() { printf '\n\033[1;33m== %s\033[0m\n' "$*"; }

say "ShellCheck"
mapfile -t scripts < <(cd "$ROOT" && grep -rlE '^#!.*(bash|/sh)' files tests 2>/dev/null | grep -v '\.md$' | sort)
if podman run --rm --security-opt label=disable -v "$ROOT":/m:ro docker.io/koalaman/shellcheck:stable \
     "${scripts[@]/#//m/}"; then
  echo "ok: ${#scripts[@]} scripts"
else
  fail=1
fi

say "Python syntax"
mapfile -t pys < <(cd "$ROOT" && grep -rlE '^#!.*python' files tests | sort)
for p in "${pys[@]}"; do
  python3 - "$ROOT/$p" <<'PY' || fail=1
import ast, sys
ast.parse(open(sys.argv[1]).read(), sys.argv[1])
PY
done
echo "ok: ${#pys[@]} programs parse"

podman image exists "$IMAGE" || { echo "no $IMAGE: build it first (./build.sh build meeting)"; exit 1; }
mkdir -p "$OUT"
say "Unit tests and screenshots in $IMAGE"
podman run --rm --privileged --security-opt label=disable \
  -v "$ROOT":/src:ro -v "$OUT":/out -e GUI="$GUI" "$IMAGE" bash /src/tests/kiosk/inner.sh || fail=1

if (( fail )); then
  say "FAILED"
  exit 1
fi
say "All passed"
(( GUI )) && echo "Screenshots: $OUT (contact sheets: $OUT/sheet-*.png)"
exit 0
