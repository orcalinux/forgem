#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
command -v dpkg-deb >/dev/null || { echo "Install dpkg-dev before building." >&2; exit 1; }
if [ "${1:-}" != "--skip-docs" ]; then
    "$ROOT/scripts/build-docs.sh"
fi
export FORGEM_PACKAGE_ROOT="$ROOT"
export SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-$(git -C "$ROOT" log -1 --format=%ct)}"
if [ -z "${FORGEM_DEB_MAINTAINER:-}" ]; then
    export FORGEM_DEB_MAINTAINER="$(git -C "$ROOT" log -1 --format='%an <%ae>')"
fi
python3 - <<'PY'
from datetime import datetime, timezone
from email.utils import format_datetime
import gzip
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

root = Path(os.environ["FORGEM_PACKAGE_ROOT"])
version_text = (root / "forgem/__init__.py").read_text()
release = os.environ.get("FORGEM_DEB_VERSION") or re.search(r'__version__ = "([^"]+)"', version_text).group(1)
if not re.fullmatch(r"[0-9][A-Za-z0-9.+~-]*", release):
    raise SystemExit(f"Not a Debian version: {release}")
maintainer = os.environ["FORGEM_DEB_MAINTAINER"]
if "\n" in maintainer or not re.fullmatch(r"[^<>]+ <[^<>\s]+@[^<>\s]+>", maintainer):
    raise SystemExit("Set FORGEM_DEB_MAINTAINER to the real package maintainer: Name <email>")
epoch = int(os.environ["SOURCE_DATE_EPOCH"])
site = root / "documentation-site"
if not (site / "forgem-routes.json").is_file():
    raise SystemExit("Build documentation first: scripts/build-docs.sh")
output = Path(os.environ.get("FORGEM_DEB_OUTPUT") or root / "dist")
output.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(prefix="forgem-deb-") as temporary:
    stage = Path(temporary)
    app = stage / "usr/share/forgem"
    app.mkdir(parents=True)
    shutil.copytree(root / "forgem", app / "forgem",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(site, app / "documentation-site")
    executable = stage / "usr/bin/forgem"
    executable.parent.mkdir(parents=True)
    shutil.copy2(root / "packaging/debian/launcher", executable)
    executable.chmod(0o755)
    desktop = stage / "usr/share/applications/forgem.desktop"
    desktop.parent.mkdir(parents=True)
    shutil.copy2(root / "packaging/linux/forgem.desktop", desktop)
    for size in (16, 24, 32, 48, 64, 128, 256, 512):
        icon = stage / f"usr/share/icons/hicolor/{size}x{size}/apps/forgem.png"
        icon.parent.mkdir(parents=True)
        shutil.copy2(root / f"packaging/icons/forgem-{size}.png", icon)
    scalable = stage / "usr/share/icons/hicolor/scalable/apps/forgem.svg"
    scalable.parent.mkdir(parents=True)
    shutil.copy2(root / "forgem/ui/assets/brand/forgem-icon.svg", scalable)
    doc = stage / "usr/share/doc/forgem"
    doc.mkdir(parents=True)
    for name in ("LICENSE", "THIRD_PARTY_NOTICES"):
        shutil.copy2(root / name, doc / name)
    shutil.copy2(root / "packaging/debian/copyright", doc / "copyright")
    changes = (root / "packaging/debian/changelog").read_text().replace("@VERSION@", release)
    changes = changes.replace("@MAINTAINER@", maintainer)
    changes = changes.replace("@DATE@", format_datetime(datetime.fromtimestamp(epoch, timezone.utc)))
    (doc / "changelog.gz").write_bytes(gzip.compress(changes.encode(), mtime=0))
    manual = stage / "usr/share/man/man1/forgem.1.gz"
    manual.parent.mkdir(parents=True)
    manual.write_bytes(gzip.compress((root / "packaging/debian/forgem.1").read_bytes(), mtime=0))
    meta = stage / "DEBIAN"
    meta.mkdir()
    control = (root / "packaging/debian/control").read_text().split("\n\n", 1)[1]
    control = control.replace("Architecture: all", f"Version: {release}\nArchitecture: all\nMaintainer: {maintainer}")
    control += f"Homepage: https://github.com/orcalinux/forgem\n"
    control += "Section: devel\nPriority: optional\n"
    total = sum(path.stat().st_size for path in stage.rglob("*") if path.is_file())
    control += f"Installed-Size: {(total + 1023) // 1024}\n"
    (meta / "control").write_text(control)
    checksums = []
    for path in sorted(stage.rglob("*")):
        if path.is_file() and meta not in path.parents:
            checksums.append(f"{hashlib.md5(path.read_bytes()).hexdigest()}  {path.relative_to(stage)}")
    (meta / "md5sums").write_text("\n".join(checksums) + "\n")
    for path in stage.rglob("*"):
        path.chmod(0o755 if path.is_dir() or path == executable else 0o644)
        os.utime(path, (epoch, epoch))
    os.utime(stage, (epoch, epoch))
    package = output / f"forgem_{release}_all.deb"
    subprocess.run(["dpkg-deb", "--root-owner-group", "-Zxz", "--build", str(stage), str(package)], check=True)
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    (output / f"{package.name}.sha256").write_text(f"{digest}  {package.name}\n")
    print(f"Package: {package}")
    print(f"SHA256: {digest}")
PY
