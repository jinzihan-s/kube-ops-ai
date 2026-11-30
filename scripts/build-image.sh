#!/usr/bin/env bash
set -Eeuo pipefail

STATE_DIR="${RELEASE_STATE_DIR:-/opt/kube-ops-releases}"
mkdir -p "$STATE_DIR"
exec 9>"$STATE_DIR/image-build.lock"
flock 9

# Preserve the highest completed number even if old images are removed.
NEXT_TAG=$(python3 - "$STATE_DIR/image-version" <<'PYCODE'
import re
import subprocess
import sys
from pathlib import Path

counter = Path(sys.argv[1])
last = int(counter.read_text().strip()) if counter.exists() else 0
output = subprocess.check_output(
    ["docker", "image", "ls", "kube-ops-ai", "--format", "{{.Tag}}"],
    text=True,
)
versions = [int(tag) for tag in output.splitlines() if re.fullmatch(r"[1-9][0-9]*", tag)]
print(max([last, *versions]) + 1)
PYCODE
)

if [ "${1:-}" = "--next-only" ]; then
    printf '%s\n' "$NEXT_TAG"
    exit 0
fi

# Keep the lock through the build; stdout returns only the version number.
docker build \
    --build-arg APP_VERSION="$NEXT_TAG" \
    --label "org.opencontainers.image.revision=${SOURCE_COMMIT:-unknown}" \
    -t "kube-ops-ai:$NEXT_TAG" . >&2

printf '%s\n' "$NEXT_TAG" > "$STATE_DIR/image-version.tmp"
mv "$STATE_DIR/image-version.tmp" "$STATE_DIR/image-version"
printf '%s\n' "$NEXT_TAG"
