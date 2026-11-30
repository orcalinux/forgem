"""Install a Linux desktop entry for this source checkout, without root privileges."""

from pathlib import Path
import os
import shutil
import subprocess
import sys


def main() -> int:
    if not sys.platform.startswith("linux"):
        print("Desktop entry installation is supported on Linux.")
        return 1
    root = Path(__file__).resolve().parents[1]
    share = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share")))
    applications = share / "applications"
    applications.mkdir(parents=True, exist_ok=True)
    executable = str(root / "run.sh")
    executable = executable.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    executable = executable.replace("\\", "\\\\").replace("%", "%%")
    entry = (root / "packaging/linux/forgem.desktop").read_text(encoding="utf-8")
    entry = entry.replace("Exec=forgem %f", f'Exec="{executable}" %f')
    (applications / "forgem.desktop").write_text(entry, encoding="utf-8")
    for side in (16, 24, 32, 48, 64, 128, 256, 512):
        dest = share / f"icons/hicolor/{side}x{side}/apps"
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / f"packaging/icons/forgem-{side}.png", dest / "forgem.png")
    scalable = share / "icons/hicolor/scalable/apps"
    scalable.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(root / "forgem/ui/assets/brand/forgem-icon.svg", scalable / "forgem.svg")
    for command, argument in (("update-desktop-database", applications),
                              ("gtk-update-icon-cache", share / "icons/hicolor")):
        if shutil.which(command):
            subprocess.run([command, str(argument)], check=False, capture_output=True)
    print(f"Installed ForgeM in your applications menu: {applications / 'forgem.desktop'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
