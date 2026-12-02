"""Read and install CMSIS-Packs (public format, see the CMSIS-Pack specification).

A ``.pack`` file is a ZIP archive containing one ``<Vendor>.<Name>.pdsc``
XML description plus files such as SVDs, headers and flash algorithms.
ForgeM only needs the *device* part of the ``.pdsc``:

.. code-block:: xml

    <devices>
      <family Dfamily="STM32F1 Series" Dvendor="STMicroelectronics:13">
        <processor Dcore="Cortex-M3" Dfpu="NO_FPU" Dclock="72000000"/>
        <subFamily DsubFamily="STM32F103">
          <debug svd="CMSIS/SVD/STM32F103xx.svd"/>
          <device Dname="STM32F103C8">
            <memory id="IROM1" start="0x08000000" size="0x10000" startup="1" default="1"/>
            <memory id="IRAM1" start="0x20000000" size="0x5000" init="0" default="1"/>
          </device>
        </subFamily>
      </family>
    </devices>

Attributes are inherited family -> subFamily -> device -> variant, which
:func:`parse_pdsc` resolves.  Installing a pack (:func:`install_pack`)
extracts it under ``<config>/packs/<Vendor>/<Name>/<version>/`` and writes a
user device file so the devices show up in the New Project wizard with
their SVD attached.

A pack *index* (``.pidx``) lists where packs can be downloaded;
:func:`parse_pidx` reads it and :func:`download` fetches files with
``urllib`` (no extra dependencies).
"""

from __future__ import annotations

import os
import json
import re
import shutil
import stat
import tempfile
import threading
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from forgem.core.devices import Device, MemoryRegion, save_user_devices
from forgem.core.settings import config_dir
from forgem.core.paths import confined_path, is_link, portable_component

INSTALL_RECORD = ".forgem-pack.json"
_install_lock = threading.RLock()


@dataclass
class PackInfo:
    vendor: str
    name: str
    version: str
    description: str = ""
    devices: list[Device] = field(default_factory=list)

    @property
    def full_name(self) -> str:
        return f"{self.vendor}.{self.name}.{self.version}"


@dataclass
class PackIndexEntry:
    vendor: str
    name: str
    version: str
    url: str

    @property
    def pack_url(self) -> str:
        base = self.url if self.url.endswith("/") else self.url + "/"
        return f"{base}{self.vendor}.{self.name}.{self.version}.pack"


def _int(text: str | None, default: int = 0) -> int:
    if not text:
        return default
    try:
        return int(text.strip(), 0)
    except ValueError:
        return default


def _strip_ns(root: ET.Element) -> None:
    """Remove XML namespaces so ``find('devices')`` works on every pdsc."""
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]


_OPENOCD_GUESS = [
    (r"^STM32F0", "target/stm32f0x.cfg"), (r"^STM32F1", "target/stm32f1x.cfg"),
    (r"^STM32F2", "target/stm32f2x.cfg"), (r"^STM32F3", "target/stm32f3x.cfg"),
    (r"^STM32F4", "target/stm32f4x.cfg"), (r"^STM32F7", "target/stm32f7x.cfg"),
    (r"^STM32G0", "target/stm32g0x.cfg"), (r"^STM32G4", "target/stm32g4x.cfg"),
    (r"^STM32H7", "target/stm32h7x.cfg"), (r"^STM32L0", "target/stm32l0.cfg"),
    (r"^STM32L1", "target/stm32l1.cfg"), (r"^STM32L4", "target/stm32l4x.cfg"),
    (r"^nRF51", "target/nrf51.cfg"), (r"^nRF52", "target/nrf52.cfg"),
    (r"^LPC17", "target/lpc17xx.cfg"), (r"^LPC11", "target/lpc11xx.cfg"),
    (r"^ATSAMD", "target/at91samdXX.cfg"), (r"^RP2040", "target/rp2040.cfg"),
]


def guess_openocd_target(device_name: str) -> str:
    """Best guess of the OpenOCD target script for a device name."""
    for pat, cfg in _OPENOCD_GUESS:
        if re.match(pat, device_name, re.IGNORECASE):
            return cfg
    return ""


def _fpu_kind(dfpu: str) -> str:
    d = (dfpu or "").upper()
    if d in ("", "0", "NO_FPU"):
        return "none"
    if d in ("DP_FPU",):
        return "dp"
    return "sp"  # 1, FPU, SP_FPU


def parse_pdsc(xml_text: str | bytes, pack_root: str = "") -> PackInfo:
    """Parse a ``.pdsc`` and return the pack's identity and its devices.

    ``pack_root`` is where the pack is (or will be) extracted; SVD paths are
    made absolute relative to it.
    """
    root = ET.fromstring(xml_text)
    _strip_ns(root)
    vendor = (root.findtext("vendor") or "").strip()
    name = (root.findtext("name") or "").strip()
    rel = root.find("releases/release")
    version = (rel.get("version", "") if rel is not None else "").strip()
    info = PackInfo(vendor, name, version, " ".join((root.findtext("description") or "").split()))

    def walk(el: ET.Element, inherited: dict) -> None:
        ctx = dict(inherited)
        ctx["memories"] = dict(inherited.get("memories", {}))
        for attr in ("Dvendor",):
            if el.get(attr):
                ctx["vendor"] = el.get(attr).split(":")[0]
        proc = el.find("processor")
        if proc is not None:
            ctx["core"] = proc.get("Dcore", ctx.get("core", ""))
            ctx["fpu"] = proc.get("Dfpu", ctx.get("fpu", ""))
            ctx["clock"] = _int(proc.get("Dclock"), ctx.get("clock", 0))
        dbg = el.find("debug")
        if dbg is not None and dbg.get("svd"):
            ctx["svd"] = dbg.get("svd")
        for mem in el.findall("memory"):
            key = mem.get("id") or mem.get("name") or f"m{len(ctx['memories'])}"
            ctx["memories"][key] = mem.attrib
        for child in el:
            if child.tag in ("subFamily", "device", "variant"):
                walk(child, ctx)
        if el.tag == "variant" or (el.tag == "device" and el.find("variant") is None):
            dname = el.get("Dvariant") or el.get("Dname") or ""
            if dname:
                dev = _make_device(dname, ctx, pack_root, info)
                if dev:
                    info.devices.append(dev)

    devices_el = root.find("devices")
    if devices_el is not None:
        for fam in devices_el.findall("family"):
            walk(fam, {"vendor": (fam.get("Dvendor") or "").split(":")[0]})
    return info


def _make_device(name: str, ctx: dict, pack_root: str, info: PackInfo) -> Device | None:
    mems = ctx.get("memories", {})
    roms: list[tuple[MemoryRegion, dict]] = []
    rams: list[tuple[MemoryRegion, dict]] = []
    for key, attrs in mems.items():
        start, size = _int(attrs.get("start")), _int(attrs.get("size"))
        access = attrs.get("access", "")
        is_rom = key.upper().startswith("IROM") or ("x" in access and "w" not in access)
        (roms if is_rom else rams).append((MemoryRegion(key, start, size, "rx" if is_rom else "rwx"), attrs))

    def pick(regions, prefer):
        for flag in prefer:
            for reg, attrs in regions:
                if attrs.get(flag) == "1":
                    return reg
        return regions[0][0] if regions else None

    rom = pick(roms, ("startup", "default"))
    ram = pick(rams, ("default",))
    extra = [r for r, _ in rams if r is not ram]
    if rom is None or ram is None:
        return None
    svd = ctx.get("svd", "")
    svd_path = os.path.normpath(os.path.join(pack_root, svd.replace("\\", "/"))) if svd and pack_root else ""
    return Device(
        name=name, vendor=ctx.get("vendor", info.vendor), core=ctx.get("core", "Cortex-M3"),
        flash=MemoryRegion("FLASH", rom.start, rom.size, "rx"),
        ram=MemoryRegion("RAM", ram.start, ram.size, "rwx"),
        extra_ram=extra, fpu=_fpu_kind(ctx.get("fpu", "")), irq_count=64,
        clock_hz=ctx.get("clock", 0), openocd_target=guess_openocd_target(name),
        pyocd_target=name.lower(), svd_path=svd_path, pack=info.full_name,
        notes=f"From pack {info.full_name}. IRQ count is a default (64); adjust the startup file if needed.",
    )


def read_pack(pack_path: str, extract_to: str = "") -> PackInfo:
    """Read the ``.pdsc`` inside a ``.pack`` (ZIP) without installing it."""
    with zipfile.ZipFile(pack_path) as zf:
        pdscs = [n for n in zf.namelist() if n.lower().endswith(".pdsc") and "/" not in n.strip("/")]
        if not pdscs:
            pdscs = [n for n in zf.namelist() if n.lower().endswith(".pdsc")]
        if not pdscs:
            raise ValueError(f"{pack_path}: no .pdsc file inside")
        return parse_pdsc(zf.read(pdscs[0]), extract_to)


def packs_dir() -> str:
    """The user's pack store. The store itself may be a link the user made (for example to
    another disk); pack metadata never chooses it. Everything below it is confined by
    ``install_pack``."""
    folder = os.path.join(config_dir(), "packs")
    os.makedirs(folder, exist_ok=True)
    return folder


def _safe_extract(zf: zipfile.ZipFile, dest: str) -> None:
    """Extract a ZIP refusing entries that would escape ``dest``."""
    root = Path(dest).resolve(strict=True)
    members = []
    for member in zf.infolist():
        filename = member.filename.replace("\\", "/")
        parts = filename.rstrip("/").split("/")
        if (filename.startswith("/") or any(not part or part in (".", "..") for part in parts)
                or stat.S_ISLNK(member.external_attr >> 16) or filename == INSTALL_RECORD):
            raise ValueError(f"unsafe path in pack: {member.filename}")
        for part in parts:
            portable_component(part)
        target = confined_path(root, root.joinpath(*parts))
        members.append((member, target, filename.endswith("/")))
    for member, target, directory in members:
        if directory:
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member) as source, target.open("xb") as output:
                shutil.copyfileobj(source, output)


def _check_owned_pack(destination: Path, identity: list[str]) -> None:
    try:
        record = json.loads((destination / INSTALL_RECORD).read_text(encoding="utf-8"))
        if record["identity"] != identity or record["schema"] != 1:
            raise ValueError("pack ownership mismatch")
        files = set(record["files"]) | {INSTALL_RECORD}
        for path in destination.rglob("*"):
            if is_link(path):
                raise ValueError(f"unsafe linked pack content: {path}")
            if path.is_file() and path.relative_to(destination).as_posix() not in files:
                raise ValueError(f"unmanaged file in pack; move it before reinstalling: {path}")
    except (OSError, KeyError, TypeError) as exc:
        raise ValueError(f"pack is not a managed installation; preserve or move {destination}") from exc


def install_pack(pack_path: str) -> PackInfo:
    """Extract a ``.pack`` into the pack folder and register its devices."""
    with _install_lock, zipfile.ZipFile(pack_path) as archive:
        pdsc = next((member for member in archive.namelist() if member.lower().endswith(".pdsc")), None)
        if pdsc is None:
            raise ValueError(f"{pack_path}: no .pdsc file inside")
        description = archive.read(pdsc)
        info = parse_pdsc(description)
        identity = [portable_component(value) for value in (info.vendor, info.name, info.version)]
        root = Path(packs_dir()).resolve(strict=True)
        destination = confined_path(root, root.joinpath(*identity))
        if destination.exists():
            _check_owned_pack(destination, identity)
        with tempfile.TemporaryDirectory(prefix=".install-", dir=root) as temporary:
            stage = Path(temporary) / "new"
            backup = Path(temporary) / "previous"
            stage.mkdir()
            _safe_extract(archive, str(stage))
            info = parse_pdsc(description, str(destination))
            for device in info.devices:
                if device.svd_path:
                    confined_path(destination if destination.exists() else stage,
                                  Path(device.svd_path) if destination.exists()
                                  else stage / Path(device.svd_path).relative_to(destination))
            files = [path.relative_to(stage).as_posix() for path in stage.rglob("*") if path.is_file()]
            (stage / INSTALL_RECORD).write_text(
                json.dumps({"schema": 1, "identity": identity, "files": files}), encoding="utf-8")
            destination.parent.mkdir(parents=True, exist_ok=True)
            confined_path(root, destination)
            had_previous = destination.exists()
            if had_previous:
                _check_owned_pack(destination, identity)
                destination.rename(backup)
            try:
                stage.rename(destination)
                save_user_devices(f"pack_{info.vendor}.{info.name}", info.devices)
            except BaseException:
                if destination.exists():
                    shutil.rmtree(destination)
                if had_previous:
                    backup.rename(destination)
                raise
        return info


def parse_pidx(xml_text: str | bytes) -> list[PackIndexEntry]:
    """Parse a pack index (``index.pidx``)."""
    root = ET.fromstring(xml_text)
    _strip_ns(root)
    out = []
    for p in root.iter("pdsc"):
        url, vendor, name, version = (p.get(k, "") for k in ("url", "vendor", "name", "version"))
        if not name:  # some indexes only give the file name in 'name'
            continue
        if name.endswith(".pdsc"):
            stem = name[:-5]
            vendor, _, name = stem.partition(".") if not vendor else (vendor, "", stem.split(".", 1)[-1])
        out.append(PackIndexEntry(vendor, name, version, url))
    return out


def download(url: str, dest_path: str, progress: Callable[[int, int], None] | None = None,
             timeout: float = 60.0) -> str:
    """Download ``url`` to ``dest_path`` (atomically). Returns the path."""
    if not url.startswith(("https://", "http://")):
        raise ValueError("only http(s) URLs are supported")
    req = urllib.request.Request(url, headers={"User-Agent": "ForgeM-pack-manager"})
    tmp = dest_path + ".part"
    os.makedirs(os.path.dirname(os.path.abspath(dest_path)), exist_ok=True)
    with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp, "wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = resp.read(64 * 1024)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    os.replace(tmp, dest_path)
    return dest_path


def installed_packs() -> list[tuple[str, str, str, str]]:
    """(vendor, name, version, folder) for every installed pack."""
    out = []
    root = packs_dir()
    for vendor in sorted(os.listdir(root)):
        if vendor.startswith("."):
            continue
        vdir = os.path.join(root, vendor)
        if not os.path.isdir(vdir):
            continue
        for name in sorted(os.listdir(vdir)):
            ndir = os.path.join(vdir, name)
            for ver in sorted(os.listdir(ndir)) if os.path.isdir(ndir) else []:
                out.append((vendor, name, ver, os.path.join(ndir, ver)))
    return out


def find_svd_files(folder: str) -> list[str]:
    """Every ``.svd`` file below ``folder`` (useful after installing a pack)."""
    found = []
    for dirpath, _, files in os.walk(folder):
        for f in files:
            if f.lower().endswith(".svd"):
                found.append(os.path.join(dirpath, f))
    return sorted(found)
