"""Use installed CMSIS-Packs from a project: components, conditions, includes.

A project made with a pack-aware IDE lists *components* (``Cclass`` /
``Cgroup`` / ``Csub`` / ``Cvariant``) and the packs they come from.  The
component's files live inside the pack, and which of them apply depends on
*conditions* (public CMSIS-Pack specification, ``<conditions>``):

* ``require`` - every one must hold,
* ``accept``  - at least one must hold (when any are given),
* ``deny``    - none may hold,

each testing attributes such as ``Tcompiler`` (GCC, ARMCC...), ``Dcore``,
``Dfpu`` or ``Dname``.  :class:`Conditions` evaluates them for a GCC build
and :func:`component_files` lists the source files and include folders a
component contributes.  :func:`device_include_dirs` finds the device header
folder a Device Family Pack names with ``<compile header=...>``.
"""

from __future__ import annotations

import fnmatch
import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Callable

from forgem.core.devices import Device
from forgem.packs.cmsis_pack import PackInfo, _strip_ns, download, install_pack, packs_dir, parse_pidx

PACK_BASE_URL = "https://www.keil.com/pack/"


@dataclass(frozen=True)
class PackRef:
    vendor: str
    name: str
    version: str = ""
    url: str = PACK_BASE_URL

    @property
    def full_name(self) -> str:
        return ".".join(x for x in (self.vendor, self.name, self.version) if x)

    @property
    def download_url(self) -> str:
        base = (self.url or PACK_BASE_URL).replace("http://", "https://", 1)
        return f"{base.rstrip('/')}/{self.vendor}.{self.name}.{self.version}.pack"


@dataclass(frozen=True)
class ComponentRef:
    cclass: str
    cgroup: str
    csub: str = ""
    cvariant: str = ""
    cbundle: str = ""
    pack: PackRef | None = None

    @property
    def label(self) -> str:
        return ":".join(x for x in (self.cclass, self.cbundle, self.cgroup, self.csub, self.cvariant) if x)


def parse_pack_spec(spec: str) -> PackRef:
    """``Vendor.Name`` or ``Vendor.Name.1.2.3`` (optionally ``.pack``) -> :class:`PackRef`."""
    s = spec.strip()
    if s.endswith(".pack"):
        s = s[:-5]
    parts = s.split(".")
    if len(parts) < 2 or not parts[0] or not parts[1]:
        raise ValueError(f"'{spec}' is not Vendor.Name[.version]")
    return PackRef(parts[0], parts[1], ".".join(parts[2:]))


def _version_key(v: str) -> tuple:
    return tuple(int(x) if x.isdigit() else -1 for x in re.split(r"[.-]", v))


def find_installed_pack(ref: PackRef) -> str:
    """Folder of the installed pack: that version if present, else the newest; "" if none."""
    base = os.path.join(packs_dir(), ref.vendor, ref.name)
    if not os.path.isdir(base):
        return ""
    if ref.version and os.path.isdir(os.path.join(base, ref.version)):
        return os.path.join(base, ref.version)
    versions = sorted((v for v in os.listdir(base) if os.path.isdir(os.path.join(base, v))), key=_version_key)
    return os.path.join(base, versions[-1]) if versions else ""


def fetch_and_install(ref: PackRef, progress: Callable[[int, int], None] | None = None,
                      index_url: str = "") -> PackInfo:
    """Download ``ref`` (the newest version from the pack index when none is given) and install it."""
    if not ref.version:
        if not index_url:
            from forgem.core.settings import Settings
            index_url = Settings.load().pack_index_url
        idx = os.path.join(packs_dir(), ".downloads", "index.pidx")
        download(index_url, idx)
        with open(idx, "rb") as fh:
            entries = [e for e in parse_pidx(fh.read())
                       if e.vendor.lower() == ref.vendor.lower() and e.name.lower() == ref.name.lower()]
        if not entries:
            raise ValueError(f"{ref.full_name} is not in the pack index")
        e = max(entries, key=lambda x: _version_key(x.version))
        ref = PackRef(e.vendor, e.name, e.version, e.url)
    dest = os.path.join(packs_dir(), ".downloads", f"{ref.vendor}.{ref.name}.{ref.version}.pack")
    download(ref.download_url, dest, progress, timeout=600)
    info = install_pack(dest)
    os.unlink(dest)  # the extracted pack is what is used; the archive is not needed again
    return info


def load_pdsc(pack_dir: str) -> ET.Element | None:
    """Parsed ``.pdsc`` at the top of an installed pack (namespaces removed)."""
    if not os.path.isdir(pack_dir):
        return None
    for f in sorted(os.listdir(pack_dir)):
        if f.lower().endswith(".pdsc"):
            root = ET.parse(os.path.join(pack_dir, f)).getroot()
            _strip_ns(root)
            return root
    return None


_FPU_VALUES = {"none": "NO_FPU", "sp": "SP_FPU", "dp": "DP_FPU"}


def gcc_context(device: Device | None, core: str = "", fpu: str = "") -> dict[str, str]:
    """The attribute values pack conditions are tested against, for a GCC build."""
    ctx = {"Tcompiler": "GCC", "Toptions": "", "Dendian": "Little-endian",
           "Dcore": (device.core if device else core) or "Cortex-M3",
           "Dfpu": _FPU_VALUES.get((device.fpu if device else fpu) or "none", "NO_FPU")}
    if device:
        ctx["Dname"] = device.name
        ctx["Dvendor"] = device.vendor
    return ctx


class Conditions:
    """Evaluate a pack's ``<conditions>`` for one build context."""

    def __init__(self, root: ET.Element, ctx: dict[str, str]) -> None:
        self.ctx = ctx
        self.by_id = {c.get("id", ""): c for c in root.iter("condition")}
        self._memo: dict[str, bool] = {}
        self._active: set[str] = set()

    def _attr(self, key: str, want: str) -> bool | None:
        """True/False when the attribute can be judged, None when it can't."""
        if key.startswith("C"):      # needs another component: assume the project selected it
            return True
        if key == "condition":
            return self.holds(want)
        have = self.ctx.get(key)
        if have is None:
            return None
        if key == "Dvendor":
            want, have = want.split(":")[0], have.split(":")[0]
        if key == "Dfpu":
            want = {"1": "FPU", "0": "NO_FPU"}.get(want, want)
            if want == "FPU":
                return have in ("SP_FPU", "DP_FPU", "FPU")
        return fnmatch.fnmatchcase(have.lower(), want.lower())

    def _expr(self, el: ET.Element, unknown: bool) -> bool:
        results = [self._attr(k, v) for k, v in el.attrib.items()]
        return all(unknown if r is None else r for r in results)

    def holds(self, cond_id: str | None) -> bool:
        if not cond_id:
            return True
        if cond_id in self._memo:
            return self._memo[cond_id]
        cond = self.by_id.get(cond_id)
        if cond is None or cond_id in self._active:  # unknown or circular: don't block
            return True
        self._active.add(cond_id)
        try:
            ok = all(self._expr(r, True) for r in cond.findall("require"))
            accepts = cond.findall("accept")
            if ok and accepts:
                ok = any(self._expr(a, True) for a in accepts)
            if ok and any(self._expr(d, False) for d in cond.findall("deny")):
                ok = False
        finally:
            self._active.discard(cond_id)
        self._memo[cond_id] = ok
        return ok


@dataclass
class ComponentFiles:
    sources: list[str] = field(default_factory=list)
    include_dirs: list[str] = field(default_factory=list)
    found: bool = False


_SOURCE_EXT = (".c", ".cpp", ".cc", ".cxx", ".s")


def component_files(pack_dir: str, comp: ComponentRef, ctx: dict[str, str]) -> ComponentFiles:
    """Source files and include folders a component contributes in this context.

    Config files (``attr="config"``) are skipped: the project keeps its own
    copies of those in its RTE folder.  Templates (``attr="template"``) are
    example code to copy, never built as they are.
    """
    out = ComponentFiles()
    root = load_pdsc(pack_dir)
    if root is None:
        return out
    conds = Conditions(root, ctx)
    candidates = []
    for parent in root.iter():
        if parent.tag not in ("components", "bundle"):
            continue
        bundle_class = parent.get("Cclass", "") if parent.tag == "bundle" else ""
        bundle_name = parent.get("Cbundle", "") if parent.tag == "bundle" else ""
        for c in parent.findall("component"):
            if (c.get("Cclass") or bundle_class) != comp.cclass or c.get("Cgroup", "") != comp.cgroup:
                continue
            if comp.csub and c.get("Csub", "") != comp.csub:
                continue
            if comp.cvariant and c.get("Cvariant") and c.get("Cvariant") != comp.cvariant:
                continue
            if comp.cbundle and bundle_name and bundle_name != comp.cbundle:
                continue
            candidates.append(c)
    # several matches (one per compiler or core, say): take one whose condition holds
    chosen = [c for c in candidates if conds.holds(c.get("condition"))] or candidates[:1]
    for c in chosen[:1]:
        out.found = True
        for f in c.iter("file"):
            # config files: the project has its own copies; templates: examples for the user to copy
            if f.get("attr") in ("config", "template") or not conds.holds(f.get("condition")):
                continue
            name = (f.get("name") or "").replace("\\", "/")
            path = os.path.normpath(os.path.join(pack_dir, name))
            cat = f.get("category", "")
            if cat == "include":
                out.include_dirs.append(path)
            elif cat == "header":
                out.include_dirs.append(os.path.dirname(path))
            elif cat in ("source", "sourceC", "sourceCpp", "sourceAsm") and name.lower().endswith(_SOURCE_EXT):
                out.sources.append(path)
    out.include_dirs = list(dict.fromkeys(out.include_dirs))
    out.sources = list(dict.fromkeys(out.sources))
    return out


def device_compile_info(pack_dir: str, device_name: str) -> tuple[list[str], list[str]]:
    """(device header folders, preprocessor defines) a DFP gives a device with
    ``<compile header="..." define="..."/>`` on its family, subFamily, device or
    variant (e.g. ``Device/Include`` and ``STM32F10X_MD``)."""
    root = load_pdsc(pack_dir)
    if root is None:
        return [], []
    found: list[ET.Element] = []

    def walk(el: ET.Element, inherited: list[ET.Element]) -> None:
        here = inherited + el.findall("compile")
        names = [n.lower() for n in (el.get("Dname", ""), el.get("Dvariant", "")) if n]
        if el.tag in ("device", "variant") and device_name.lower() in names:
            found.extend(here)
        for child in el:
            if child.tag in ("subFamily", "device", "variant"):
                walk(child, here)

    devices = root.find("devices")
    for fam in devices.findall("family") if devices is not None else []:
        walk(fam, [])
    dirs = [os.path.normpath(os.path.join(pack_dir, os.path.dirname(c.get("header", "").replace("\\", "/"))))
            for c in found if c.get("header")]
    defines = [c.get("define", "").strip() for c in found if c.get("define", "").strip()]
    return list(dict.fromkeys(dirs)), list(dict.fromkeys(defines))


def device_include_dirs(pack_dir: str, device_name: str) -> list[str]:
    """Folders of the device header(s) a DFP names with ``<compile header=...>``."""
    return device_compile_info(pack_dir, device_name)[0]
