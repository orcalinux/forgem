#!/usr/bin/env bash
# Install the ForgeM .deb in a clean container and verify it the way a user meets it.
#
#   scripts/test-deb.sh [IMAGE] [OUT]          e.g. scripts/test-deb.sh ubuntu:26.04 shots/pkg-ubuntu
#
# Steps: install with apt (network on, dependencies from the distribution), Lintian,
# desktop-file validation, then with the network disconnected: CLI, launch and the
# real Help verifier as an unprivileged user. Finally a real version upgrade to a
# rebuilt "+qa1" package and a purge, both checked against sentinel user files.
# Needs Docker. FORGEM_DEB overrides the package; FORGEM_DEB_UPGRADE the newer one.
# xvfb, Lintian and python3-pyside6.qttest are test tools only, not ForgeM dependencies.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${1:-debian:13}"
OUT="${2:-$ROOT/shots/package-review}"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/forgem/__init__.py")"
PACKAGE="${FORGEM_DEB:-$ROOT/dist/forgem_${VERSION}_all.deb}"
CONTAINER="forgem-package-qa-$$"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
[ -f "$PACKAGE" ] || { echo "Build the package first: scripts/build-deb.sh" >&2; exit 1; }

UPGRADE="${FORGEM_DEB_UPGRADE:-}"
if [ -z "$UPGRADE" ]; then
    UPGRADE_DIR="$(mktemp -d)"
    FORGEM_DEB_VERSION="${VERSION}+qa1" FORGEM_DEB_OUTPUT="$UPGRADE_DIR" \
        "$ROOT/scripts/build-deb.sh" --skip-docs > "$OUT/upgrade-build.log" 2>&1
    UPGRADE="$UPGRADE_DIR/forgem_${VERSION}+qa1_all.deb"
fi

trap 'docker rm -f "$CONTAINER" >/dev/null 2>&1 || true' EXIT
docker run -d --name "$CONTAINER" "$IMAGE" sleep infinity >/dev/null
docker cp "$PACKAGE" "$CONTAINER:/tmp/forgem.deb"
docker cp "$UPGRADE" "$CONTAINER:/tmp/forgem-upgrade.deb"
docker cp "$ROOT/scripts/verify_help.py" "$CONTAINER:/tmp/verify_help.py"
docker cp "$ROOT/scripts/verify_installed.py" "$CONTAINER:/tmp/verify_installed.py"

status=0
docker exec "$CONTAINER" sh -ec '
  . /etc/os-release && echo "$PRETTY_NAME ($(dpkg --print-architecture))"
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y /tmp/forgem.deb xvfb xauth xfonts-base \
    desktop-file-utils lintian python3-pyside6.qttest > /tmp/install.log 2>&1
  dpkg-query -W -f "installed: \${Package} \${Version}\n" forgem python3-pyside6.qtwebenginewidgets
  python3 -c "import sys, PySide6; from PySide6.QtCore import qVersion; print(sys.version); print(\"PySide6\", PySide6.__version__, \"Qt\", qVersion())"
  desktop-file-validate /usr/share/applications/forgem.desktop && echo "desktop-file-validate: ok"
  useradd -m qa
' > "$OUT/setup.log" 2>&1 || {
    docker cp "$CONTAINER:/tmp/install.log" "$OUT/install.log" >/dev/null 2>&1 || true
    echo "setup failed; see $OUT/setup.log and $OUT/install.log (other files there may be from an earlier run)" >&2
    exit 1
}
docker exec -u qa "$CONTAINER" lintian --info --display-info --fail-on error \
    /tmp/forgem.deb > "$OUT/lintian.log" 2>&1 || status=$?

docker network disconnect bridge "$CONTAINER"
docker exec -u qa "$CONTAINER" sh -ec '
  echo "network: $(ls /sys/class/net | tr "\n" " ")"
  forgem --version
  mkdir -p "$HOME/.config/forgem" "$HOME/projects"
  printf keep-settings > "$HOME/.config/forgem/qa-sentinel"
  printf keep-project > "$HOME/projects/qa-sentinel"
  xvfb-run -a -s "-screen 0 1600x1050x24" python3 /tmp/verify_installed.py --out /tmp/installed
  PYTHONPATH=/usr/share/forgem xvfb-run -a -s "-screen 0 1600x1050x24" \
    python3 /tmp/verify_help.py --out /tmp/help
' > "$OUT/offline.log" 2>&1 || status=$?

docker exec "$CONTAINER" sh -ec '
  dpkg -i /tmp/forgem-upgrade.deb
  dpkg-query -W -f "upgraded to: \${Version}\n" forgem
  test "$(cat /home/qa/.config/forgem/qa-sentinel)" = keep-settings
  test "$(cat /home/qa/projects/qa-sentinel)" = keep-project
  su qa -c "forgem --version"
  dpkg --purge forgem
  test ! -e /usr/share/forgem && test ! -e /usr/bin/forgem
  test "$(cat /home/qa/.config/forgem/qa-sentinel)" = keep-settings
  test "$(cat /home/qa/projects/qa-sentinel)" = keep-project
  echo "upgrade and purge kept user settings and projects"
' > "$OUT/lifecycle.log" 2>&1 || status=$?

docker cp "$CONTAINER:/tmp/help" "$OUT/" 2>/dev/null || true
docker cp "$CONTAINER:/tmp/installed" "$OUT/" 2>/dev/null || true
docker cp "$CONTAINER:/tmp/install.log" "$OUT/install.log" 2>/dev/null || true
if [ "$status" -ne 0 ]; then
    echo "$IMAGE: a verification step failed (status $status); logs in $OUT" >&2
    exit "$status"
fi
echo "Verified $IMAGE: offline launch, CLI and Help, upgrade and purge; reports in $OUT"
