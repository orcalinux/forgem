"""Refresh unmodified upstream notices for Material's pinned JavaScript dependencies.

Network access is build-maintenance-only. Normal documentation builds are offline
and copy the vendored notices without downloading or executing npm packages.
"""

import base64
import hashlib
import io
import json
from pathlib import Path
import tarfile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
TAG = "9.8.2"
LOCK = f"https://raw.githubusercontent.com/squidfunk/mkdocs-material/{TAG}/package-lock.json"


def main():
    lock = json.loads(urlopen(LOCK, timeout=30).read())["packages"]
    destination = ROOT / "docs/javascripts/vendor/licenses"
    destination.mkdir(parents=True, exist_ok=True)
    spdx_url = "https://raw.githubusercontent.com/spdx/license-list-data/v3.27.0/text/MIT.txt"
    spdx_mit = urlopen(spdx_url, timeout=30).read()
    (destination / "SPDX-MIT.txt").write_bytes(spdx_mit)
    records = []
    for path, entry in sorted(lock.items()):
        if not path.startswith("node_modules/") or (entry.get("dev") and path != "node_modules/preact"):
            continue
        package = path.removeprefix("node_modules/")
        archive = urlopen(entry["resolved"], timeout=30).read()
        algorithm, expected = entry["integrity"].split("-", 1)
        actual = base64.b64encode(hashlib.new(algorithm, archive).digest()).decode()
        if actual != expected:
            raise ValueError(f"Integrity mismatch for {package}")
        notices = []
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            for member in tar.getmembers():
                filename = Path(member.name).name
                if member.isfile() and filename.lower().startswith(("license", "copying", "notice")):
                    name = package.replace("/", "-") + "-" + filename
                    if name.lower().endswith(".md"):
                        name += ".txt"
                    (destination / name).write_bytes(tar.extractfile(member).read())
                    notices.append(name)
            if not notices:
                metadata = json.loads(tar.extractfile("package/package.json").read())
                readme = next((member for member in tar.getmembers()
                               if member.isfile() and Path(member.name).name.lower() == "readme.md"), None)
                if metadata.get("license") == "MIT" and readme is not None:
                    for member in (readme, tar.getmember("package/package.json")):
                        name = package + "-" + Path(member.name).name
                        if name.lower().endswith(".md"):
                            name += ".txt"
                        (destination / name).write_bytes(tar.extractfile(member).read())
                        notices.append(name)
                    notices.append("SPDX-MIT.txt")
        if not notices:
            raise ValueError(f"No full notice in {package}; review upstream before redistributing")
        records.append({"name": package, "version": entry["version"], "archive": entry["resolved"],
                        "integrity": entry["integrity"], "sha256": hashlib.sha256(archive).hexdigest(),
                        "notices": notices})
    (destination / "manifest.json").write_text(json.dumps({
        "source": LOCK, "mit_template_source": spdx_url,
        "mit_template_sha256": hashlib.sha256(spdx_mit).hexdigest(), "components": records}, indent=2) + "\n")
    for old in destination.glob("*.md"):
        old.unlink()
    print(f"Vendored notices for {len(records)} pinned JavaScript dependencies")


if __name__ == "__main__":
    main()
