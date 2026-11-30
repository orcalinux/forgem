"""Convert a user's own ``.uvprojx`` project (XML) into a ForgeM project.

Only the *data* in the user's file is read - no code or files from any other
IDE are involved.  The XML layout we rely on (element names as they appear
in such files)::

    Project/Targets/Target
        TargetName
        TargetOption/TargetCommonOption/{Device, Vendor, Cpu, SFDFile, OutputName}
        TargetOption/TargetArmAds/{Cads, Aads, LDads}
            Cads/{Optim, uC99, VariousControls/{MiscControls, Define, IncludePath}}
            Aads/VariousControls/{MiscControls, Define, IncludePath}
            LDads/{umfTarg, ScatterFile, Misc}
        Groups/Group/{GroupName, Files/File/{FileName, FileType, FilePath}}

``Cpu`` is a string such as
``IRAM(0x20000000,0x5000) IROM(0x08000000,0x10000) CPUTYPE("Cortex-M3") FPU2``.

What gets translated and what gets a **warning** (collected in
:attr:`ImportResult.warnings` and stored in the project's ``notes``):

* defines / include paths / C99 mode / optimisation level -> GCC options;
* known armcc/armclang options in *Misc Controls* -> GCC equivalents, the
  rest is dropped with a warning;
* scatter files (``.sct``) cannot be used by GNU ld -> a GCC linker script is
  generated from the memory layout instead;
* ARM-syntax assembler startup files (``AREA``/``EXPORT``/``DCD``) do not
  assemble with GCC -> they are excluded and a ForgeM C startup file for the
  device is generated and added;
* ``.lib`` files built by armlink are not usable by GNU ld -> warned.
"""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from forgem.core import templates
from forgem.core.devices import Device, MemoryRegion, core_to_gcc_cpu, fpu_for_core, get_device
from forgem.core.project import DebugSettings, Group, Project, Target, file_kind

#: uVision file type codes (from the file format) -> meaning.
FILE_TYPES = {1: "c", 2: "asm", 3: "object", 4: "library", 5: "text", 6: "custom", 7: "c", 8: "cxx", 9: "image"}

#: Optimisation level codes -> GCC flag.
OPTIM_MAP = {0: "-Og", 1: "-O0", 2: "-O1", 3: "-O2", 4: "-O3", 5: "-Ofast", 6: "-Os", 7: "-Os", 8: "-Os"}

#: armcc / armclang "Misc Controls" options and their GCC equivalents
#: (None = drop silently because GCC does this by default).
MISC_MAP: dict[str, str | None] = {
    "--c99": "-std=gnu99", "--cpp": None, "--gnu": None, "--cpp11": "-std=gnu++11",
    "--split_sections": "-ffunction-sections", "--no_rtti": "-fno-rtti", "--exceptions": "-fexceptions",
    "--no_exceptions": "-fno-exceptions", "-fno-rtti": "-fno-rtti", "-fno-exceptions": "-fno-exceptions",
    "-ffunction-sections": "-ffunction-sections", "-fdata-sections": "-fdata-sections",
    "-fshort-enums": "-fshort-enums", "-fshort-wchar": "-fshort-wchar", "-Wall": "-Wall", "-Wextra": "-Wextra",
    "-Wno-packed": "-Wno-packed", "--diag_suppress": None, "-funsigned-char": "-funsigned-char",
    "--signed_chars": "-fsigned-char", "--unsigned_chars": "-funsigned-char", "-g": None,
    "--debug": None, "--apcs=interwork": None, "--interleave": None, "--md": None, "--asm": None,
}


@dataclass
class ImportResult:
    project: Project
    warnings: list[str] = field(default_factory=list)
    generated_files: list[str] = field(default_factory=list)


def _t(el: ET.Element | None, path: str, default: str = "") -> str:
    if el is None:
        return default
    found = el.find(path)
    return (found.text or "").strip() if found is not None and found.text else default


def _split_list(text: str) -> list[str]:
    """uVision lists use ';' and/or ',' and/or spaces."""
    parts = re.split(r"[;,]\s*|\s+", text.strip())
    return [p for p in (x.strip() for x in parts) if p]


def _split_includes(text: str) -> list[str]:
    return [p.strip().strip('"') for p in text.split(";") if p.strip().strip('"')]


def _norm_path(p: str) -> str:
    p = p.replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return p


#: ``<anything>/PACK/<Vendor>/<Name>/<Version>/<file>`` - a file inside the Keil pack
#: installation, often stored as an absolute Windows path (``C:/Keil_v5/ARM/PACK/...``).
_KEIL_PACK_FILE = re.compile(r"^(?:[A-Za-z]:)?/(?:[^/]+/)*?PACK/([^/]+)/([^/]+)/([^/]+)/(.+)$", re.IGNORECASE)

#: ``FreeRTOS/portable/RVDS/ARM_CM3/port.c`` - a port written for Arm Compiler 5/6 (armcc intrinsics,
#: ``__asm`` functions); GCC needs the matching ``portable/GCC/<core>`` port.
_ARMCC_RTOS_PORT = re.compile(r"(?:^|/)portable/(RVDS|Keil|ARMClang)/([^/]+)/port\.c$", re.IGNORECASE)


def map_keil_pack_path(p: str, notes: list[str] | None = None) -> str | None:
    """Map a path inside a Keil ``PACK`` folder onto ForgeM's own pack folder.

    The same version is used when installed; otherwise the newest installed version of
    that pack (with a note), otherwise where the exact version will be after
    ``forgem packs install``.  Returns None for paths that are not pack files."""
    m = _KEIL_PACK_FILE.match(_norm_path(p))
    if not m:
        return None
    from forgem.packs.cmsis_pack import packs_dir
    vendor, name, version, rest = m.groups()
    base = os.path.join(packs_dir(), vendor, name)
    exact = os.path.join(base, version)
    if not os.path.isdir(exact) and os.path.isdir(base):
        versions = sorted((v for v in os.listdir(base) if os.path.isdir(os.path.join(base, v))),
                          key=lambda v: [int(x) if x.isdigit() else x for x in re.split(r"[.-]", v)])
        if versions:
            if notes is not None:
                note = (f"{vendor}.{name} {version} is not installed; files from it use the installed "
                        f"version {versions[-1]}.")
                if note not in notes:
                    notes.append(note)
            exact = os.path.join(base, versions[-1])
    return os.path.normpath(os.path.join(exact, *rest.split("/")))


def parse_cpu_string(cpu: str) -> dict:
    """Pull IROM/IRAM/CPUTYPE/FPU out of the ``Cpu`` string."""
    info: dict = {"irom": [], "iram": [], "core": "", "fpu": "none", "clock": 0}
    for kind, start, size in re.findall(r"I(ROM|RAM)\d?\((0x[0-9A-Fa-f]+|\d+)\s*[,-]\s*(0x[0-9A-Fa-f]+|\d+)\)", cpu):
        info["i" + kind.lower()].append((int(start, 0), int(size, 0)))
    m = re.search(r'CPUTYPE\("([^"]+)"\)', cpu)
    if m:
        info["core"] = m.group(1)
    m = re.search(r"CLOCK\((\d+)\)", cpu)
    if m:
        info["clock"] = int(m.group(1))
    if re.search(r"\bFPU3\(DFPU\)|\bDFPU\b", cpu):
        info["fpu"] = "dp"
    elif re.search(r"\bFPU\d?\b|\bFPU\(", cpu):
        info["fpu"] = "sp"
    return info


def translate_misc(misc: str, warnings: list[str], where: str) -> list[str]:
    """Translate armcc/armclang 'Misc Controls' text into GCC flags."""
    out: list[str] = []
    tokens = misc.split()
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        key = tok.split("=")[0] if tok.startswith("--diag") else tok
        if key in MISC_MAP:
            mapped = MISC_MAP[key]
            if mapped and mapped not in out:
                out.append(mapped)
        elif tok.startswith(("-D", "-I")):
            out.append(tok)
        elif tok.startswith(("-W", "-f", "-std=")) and not tok.startswith("-Wa,armasm"):
            out.append(tok)  # armclang uses GCC-compatible spelling for these
        else:
            warnings.append(f"{where}: option '{tok}' has no GCC equivalent and was dropped.")
        i += 1
    return out


def is_arm_syntax_asm(path: str) -> bool:
    """True if an assembler file uses armasm syntax (AREA/EXPORT/DCD...)."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read(200_000)
    except OSError:
        return False
    return bool(re.search(r"^\s*(AREA|EXPORT|IMPORT|DCD|PRESERVE8|THUMB)\b", text, re.MULTILINE)) and \
        not re.search(r"^\s*\.(syntax|section|global|word)\b", text, re.MULTILINE)


def _device_from_cpu(name: str, vendor: str, cpu_info: dict) -> Device | None:
    if not cpu_info["irom"] or not cpu_info["iram"]:
        return None
    (fs, fsz), (rs, rsz) = cpu_info["irom"][0], cpu_info["iram"][0]
    extra = [MemoryRegion(f"RAM{i + 2}", s, z, "rw") for i, (s, z) in enumerate(cpu_info["iram"][1:])]
    return Device(name=name or "custom", vendor=vendor, core=cpu_info["core"] or "Cortex-M3",
                  flash=MemoryRegion("FLASH", fs, fsz, "rx"), ram=MemoryRegion("RAM", rs, rsz, "rwx"),
                  extra_ram=extra, fpu=cpu_info["fpu"], clock_hz=cpu_info["clock"], irq_count=64)


@dataclass
class ArmStartup:
    """What we keep from an ARM-syntax startup file: handler names and stack/heap sizes."""

    vectors: list[str | None]   # from Reset_Handler on; None = reserved (DCD 0)
    stack_size: int = 0x800
    heap_size: int = 0x400


def parse_armasm_startup(path: str) -> ArmStartup | None:
    """Read the ``__Vectors DCD ...`` table of an armasm-syntax startup file.

    The handler names are kept (USART1_IRQHandler...) so the generated GCC
    startup puts the project's own interrupt handlers in the right slots.
    """
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read(400_000)
    except OSError:
        return None
    m = re.search(r"^__Vectors\b", text, re.MULTILINE)
    if not m:
        return None
    operands: list[str] = []
    for line in text[m.start():].splitlines():
        code = line.split(";", 1)[0].strip()
        if not code:
            continue
        dm = re.match(r"^(?:__Vectors\s+)?DCD\s+(.+)$", code)
        if not dm:
            break
        operands += [o.strip() for o in dm.group(1).split(",") if o.strip()]
    if len(operands) < 2:
        return None
    vectors = [None if re.fullmatch(r"0+|0x0+", o, re.IGNORECASE) else o for o in operands[1:]]
    vectors = [v if v is None or re.fullmatch(r"[A-Za-z_]\w*", v) else None for v in vectors]

    def equ(name: str, default: int) -> int:
        em = re.search(rf"^{name}\s+EQU\s+(0x[0-9A-Fa-f]+|\d+)", text, re.MULTILINE)
        return int(em.group(1), 0) if em else default

    return ArmStartup(vectors, equ("Stack_Size", 0x800), equ("Heap_Size", 0x400))


@dataclass
class RteFile:
    path: str            # as written in the .uvprojx (relative to it)
    category: str
    targets: set[str]    # empty = every target


@dataclass
class RteInfo:
    """The ``<RTE>`` part: pack components and the config files copied into the project."""

    components: list[tuple[object, set[str]]] = field(default_factory=list)  # (ComponentRef, targets)
    files: list[RteFile] = field(default_factory=list)

    @property
    def packs(self) -> list:
        seen = {}
        for comp, _ in self.components:
            if comp.pack is not None:
                seen.setdefault((comp.pack.vendor, comp.pack.name), comp.pack)
        return list(seen.values())


def _targets_of(el: ET.Element) -> set[str]:
    return {t.get("name", "") for t in el.findall("targetInfos/targetInfo")}


def read_rte(root: ET.Element) -> RteInfo:
    """Parse ``Project/RTE``: components (with the pack each comes from) and config files."""
    from forgem.packs.components import ComponentRef, PackRef
    info = RteInfo()
    rte = root.find("RTE")
    if rte is None:
        return info
    for c in rte.findall("components/component"):
        p = c.find("package")
        pack = PackRef(p.get("vendor", ""), p.get("name", ""), p.get("version", ""),
                       p.get("url", "") or "https://www.keil.com/pack/") if p is not None else None
        comp = ComponentRef(c.get("Cclass", ""), c.get("Cgroup", ""), c.get("Csub", ""), c.get("Cvariant", ""),
                            c.get("Cbundle", ""), pack)
        info.components.append((comp, _targets_of(c)))
    for f in rte.findall("files/file"):
        inst = f.find("instance")
        if inst is None or not (inst.text or "").strip():
            continue
        info.files.append(RteFile(inst.text.strip(), f.get("category", ""), _targets_of(f)))
    return info


def required_packs(path: str) -> list:
    """The packs (``PackRef``) a .uvprojx's components come from."""
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError):
        return []
    return read_rte(root).packs


def _applies(targets: set[str], tname: str) -> bool:
    return not targets or tname in targets


def import_uvprojx(path: str, out_path: str | None = None, generate_files: bool = True) -> ImportResult:
    """Read ``path`` (a .uvprojx) and return a ForgeM project.

    The project is saved next to the .uvprojx (or at ``out_path``) when
    ``generate_files`` is True; then a linker script and, if needed, a C
    startup file are written too.  Existing files are never overwritten.
    """
    path = os.path.abspath(path)
    src_dir = os.path.dirname(path)
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        raise ValueError(f"{path}: not valid XML ({exc})") from None
    if root.tag != "Project":
        raise ValueError(f"{path}: root element is <{root.tag}>, expected <Project>")
    target_els = root.findall("Targets/Target")
    if not target_els:
        raise ValueError(f"{path}: no <Target> elements found")

    name = os.path.splitext(os.path.basename(path))[0]
    out_path = os.path.abspath(out_path or os.path.join(src_dir, name + ".forgem"))
    warnings: list[str] = []
    proj = Project(name=name, groups=[], targets=[], path=out_path)

    def rel_to_project(p: str) -> str:
        """Paths in the uvprojx are relative to its folder; re-base them."""
        p = _norm_path(p)
        absolute = map_keil_pack_path(p, warnings)
        if absolute is None:
            absolute = p if os.path.isabs(p) else os.path.normpath(os.path.join(src_dir, p))
        return proj.relpath(absolute)

    # Groups/files: uVision stores them per target; we merge (first target wins order)
    asm_startups: list[str] = []
    for t_el in target_els:
        for g_el in t_el.findall("Groups/Group"):
            gname = _t(g_el, "GroupName") or "Source"
            grp = proj.group(gname, create=True)
            for f_el in g_el.findall("Files/File"):
                fpath = _t(f_el, "FilePath") or _t(f_el, "FileName")
                if not fpath:
                    continue
                ftype = FILE_TYPES.get(int(_t(f_el, "FileType", "0") or 0), "other")
                rel = rel_to_project(fpath)
                if rel not in grp.files:
                    grp.files.append(rel)
                if ftype == "library" and rel.lower().endswith(".lib"):
                    warnings.append(f"{rel}: '.lib' libraries built by armlink cannot be linked by GNU ld; "
                                    "rebuild the library with GCC or replace it.")
                if ftype == "asm" and is_arm_syntax_asm(proj.abspath(rel)) and rel not in asm_startups:
                    asm_startups.append(rel)
                port = _ARMCC_RTOS_PORT.search(rel.replace("\\", "/"))
                if port:
                    note = (f"{rel} is the FreeRTOS port for Arm Compiler ({port.group(1)}); GCC cannot build "
                            f"it. Replace it with portable/GCC/{port.group(2)}/port.c and portmacro.h from the "
                            "same FreeRTOS release as the project's kernel sources, and update the include "
                            "path.")
                    if note not in warnings:
                        warnings.append(note)

    # Run-Time Environment: config files the IDE copied into the project's RTE
    # folder (startup, system file, RTE_Device.h, FreeRTOSConfig.h...) are not
    # in the groups above, but they are part of the build.
    rte = read_rte(root)
    rte_sources: list[tuple[str, set[str]]] = []
    rte_header_dirs: list[tuple[str, set[str]]] = []
    for f in rte.files:
        rel = rel_to_project(f.path)
        if not os.path.exists(proj.abspath(rel)):
            warnings.append(f"RTE file {rel} is listed but missing from the project folder.")
            continue
        grp = proj.group("RTE", create=True)
        if rel not in grp.files:
            grp.files.append(rel)
        kind = file_kind(rel)
        if kind == "asm" and is_arm_syntax_asm(proj.abspath(rel)):
            if rel not in asm_startups:
                asm_startups.append(rel)
        elif kind in ("c", "cxx", "asm"):
            rte_sources.append((rel, f.targets))
        elif kind == "header":
            rte_header_dirs.append((os.path.dirname(rel) or ".", f.targets))
    startup_info = next((s for s in (parse_armasm_startup(proj.abspath(a)) for a in asm_startups) if s), None)
    missing_packs: dict[str, list[str]] = {}

    seen_names: set[str] = set()
    for t_el in target_els:
        tname = _t(t_el, "TargetName") or f"Target{len(proj.targets) + 1}"
        while tname in seen_names:
            tname += "_"
        seen_names.add(tname)
        common = t_el.find("TargetOption/TargetCommonOption")
        ads = t_el.find("TargetOption/TargetArmAds")
        dev_name = _t(common, "Device")
        vendor = _t(common, "Vendor")
        cpu_info = parse_cpu_string(_t(common, "Cpu"))
        device = get_device(dev_name) or _device_from_cpu(dev_name, vendor, cpu_info)
        core = cpu_info["core"] or (device.core if device else "Cortex-M3")
        fpu_kind = cpu_info["fpu"] if cpu_info["core"] else (device.fpu if device else "none")
        cpu = core_to_gcc_cpu(core)
        gcc_fpu = fpu_for_core(core, fpu_kind)

        tgt = Target(name=tname, device=dev_name or (device.name if device else ""), cpu=cpu,
                     float_abi="hard" if gcc_fpu else "soft", fpu=gcc_fpu)
        tgt.output_name = _t(common, "OutputName") or name

        cads = ads.find("Cads") if ads is not None else None
        aads = ads.find("Aads") if ads is not None else None
        ldads = ads.find("LDads") if ads is not None else None

        if ads is None:
            warnings.append(f"[{tname}] no ARM compiler options found (non-ARM target?) - defaults used.")
        optim = _t(cads, "Optim", "0")
        tgt.optimization = OPTIM_MAP.get(int(optim) if optim.isdigit() else 0, "-Og")
        if optim in ("0", ""):
            warnings.append(f"[{tname}] optimisation was 'default' - using -Og (good for debugging).")
        if _t(cads, "uC99") == "1":
            tgt.c_standard = "gnu99"
        if _t(t_el, "uAC6") == "1" or _t(cads, "v6Lang") not in ("", "0"):  # Arm Compiler 6 (armclang)
            lang = _t(cads, "v6Lang")
            std = {"1": "c90", "2": "gnu90", "3": "c99", "4": "gnu99", "5": "c11", "6": "gnu11"}.get(lang, "")
            # armclang (clang) accepts GNU extensions and, in C90 mode, C99 features
            # (// comments, 'for (int i...)') with at most a warning; GCC refuses them.
            # So use the GNU dialect, and gnu99 for C90 code.
            gcc_std = {"c90": "gnu99", "gnu90": "gnu99"}.get(std, "gnu" + std[1:] if std.startswith("c") else std)
            if std and gcc_std != std:
                warnings.append(f"[{tname}] C language '{std}' became '{gcc_std}' so GCC accepts what Arm "
                                "Compiler 6 accepts there (// comments, declarations in for loops...).")
            tgt.c_standard = gcc_std or tgt.c_standard

        cdefs = _split_list(_t(cads, "VariousControls/Define"))
        adefs = _split_list(_t(aads, "VariousControls/Define"))
        tgt.defines = list(dict.fromkeys(cdefs))
        incs = _split_includes(_t(cads, "VariousControls/IncludePath")) + \
            _split_includes(_t(aads, "VariousControls/IncludePath"))
        tgt.include_paths = list(dict.fromkeys(rel_to_project(i) for i in incs))
        tgt.c_flags = ["-Wall", "-ffunction-sections", "-fdata-sections"]
        for flag in translate_misc(_t(cads, "VariousControls/MiscControls"), warnings, f"[{tname}] C misc controls"):
            if flag.startswith("-std="):
                tgt.c_standard = flag[5:]
            elif flag.startswith("-D"):
                tgt.defines.append(flag[2:])
            elif flag.startswith("-I"):
                tgt.include_paths.append(rel_to_project(flag[2:]))
            elif flag not in tgt.c_flags:
                tgt.c_flags.append(flag)
        tgt.asm_flags = [f"-D{d}" for d in adefs if d not in tgt.defines]
        for flag in translate_misc(_t(aads, "VariousControls/MiscControls"), warnings, f"[{tname}] ASM misc controls"):
            if flag not in tgt.asm_flags:
                tgt.asm_flags.append(flag)
        ld_misc = _t(ldads, "Misc")
        if ld_misc:
            warnings.append(f"[{tname}] linker misc options '{ld_misc}' are armlink options and were dropped.")

        # Linker script
        scatter = _t(ldads, "ScatterFile")
        uses_scatter = _t(ldads, "umfTarg", "1") != "1" and scatter
        if uses_scatter:
            warnings.append(f"[{tname}] scatter file '{_norm_path(scatter)}' is armlink-only; a GNU ld linker "
                            "script was generated from the memory layout instead - port any custom regions by hand.")
        if device:
            stem = re.sub(r"[^A-Za-z0-9_.-]", "_", device.name.lower())
            tgt.linker_script = f"ld/{stem}.ld"
        else:
            warnings.append(f"[{tname}] device '{dev_name}' is unknown and the project has no memory layout; "
                            "set a linker script in Project Options.")

        # Debug probe defaults from the device database
        tgt.debug = DebugSettings(
            target_cfg=device.openocd_target if device and device.openocd_target else "target/stm32f1x.cfg",
            pyocd_target=device.pyocd_target if device else "",
        )
        sfd = _t(common, "SFDFile")
        if sfd and not sfd.startswith("$$"):
            tgt.debug.svd_file = rel_to_project(sfd)
        elif device and device.svd_path:
            tgt.debug.svd_file = device.svd_path

        _apply_rte(proj, tgt, device, rte, rte_sources, rte_header_dirs, rel_to_project, missing_packs, warnings)

        # Startup: exclude ARM-syntax assembler, use a generated C startup
        if asm_startups and device:
            stem = re.sub(r"[^A-Za-z0-9_.-]", "_", device.name.lower())
            c_startup = f"startup/startup_{stem}_gcc.c"
            tgt.excluded_files = list(dict.fromkeys(tgt.excluded_files + asm_startups))
            grp = proj.group("Startup (GCC)", create=True)
            if c_startup not in grp.files:
                grp.files.append(c_startup)
        if generate_files and device:
            _write_generated(proj, tgt, device, asm_startups, startup_info)
        proj.targets.append(tgt)

    # A generated startup belongs only to the target whose device it was made for.
    startups = {t.name: f"startup/startup_{re.sub(r'[^A-Za-z0-9_.-]', '_', t.device.lower())}_gcc.c"
                for t in proj.targets if t.device}
    for t in proj.targets:
        for other_name, path_ in startups.items():
            if other_name != t.name and path_ != startups.get(t.name) and path_ not in t.excluded_files:
                t.excluded_files.append(path_)

    if asm_startups:
        how = (f"its vector table ({len(startup_info.vectors)} entries, with the same handler names) was copied "
               "from the original" if startup_info else
               "interrupt handler names in it are IRQ<n>_Handler - rename them to match your code")
        warnings.append("ARM-syntax assembler file(s) " + ", ".join(asm_startups) + " cannot be assembled by GCC; "
                        f"they were excluded from the build and a C startup file was generated: {how}.")
    for full_name, labels in missing_packs.items():
        warnings.append(f"pack {full_name} is not installed, so its components ({', '.join(sorted(set(labels)))}) "
                        f"are missing: run 'forgem packs install {full_name}' (or check/import with "
                        "--fetch-packs) and import again.")
    proj.active_target = proj.targets[0].name
    proj.notes = [f"Imported from {os.path.basename(path)}"] + [f"WARNING: {w}" for w in warnings]
    result = ImportResult(proj, warnings)
    if generate_files:
        proj.save()
    return result


_INCLUDE_RE = re.compile(r'^\s*#\s*include\s*"([^"]+)"', re.MULTILINE)


def _apply_rte(proj: Project, tgt: Target, device: Device | None, rte: RteInfo,
               rte_sources: list[tuple[str, set[str]]], rte_header_dirs: list[tuple[str, set[str]]],
               rel_to_project, missing_packs: dict[str, list[str]], warnings: list[str]) -> None:
    """Add a target's RTE include folders and pack components; leave out RTE
    sources whose headers can't be found (with a warning saying why)."""
    from forgem.packs.components import component_files, device_compile_info, find_installed_pack, gcc_context

    tname = tgt.name
    incs = list(tgt.include_paths)
    for d, targets in rte_header_dirs:
        if _applies(targets, tname):
            incs.append(d)
    # RTE_Components.h: MDK 5.2x+ writes it per target (RTE/_<target>); MDK 5.1x put one
    # file straight into RTE/.
    rte_target_dir = rel_to_project("RTE/_" + re.sub(r"[^A-Za-z0-9]", "_", tname))
    if os.path.isdir(proj.abspath(rte_target_dir)):
        incs.append(rte_target_dir)
    elif os.path.isfile(proj.abspath(rel_to_project("RTE/RTE_Components.h"))):
        incs.append(rel_to_project("RTE"))

    ctx = gcc_context(device, core=device.core if device else "")
    pack_sources: list[str] = []
    for comp, targets in rte.components:
        if not _applies(targets, tname) or comp.pack is None:
            continue
        pack_dir = find_installed_pack(comp.pack)
        if not pack_dir:
            missing_packs.setdefault(comp.pack.full_name, []).append(comp.label)
            continue
        files = component_files(pack_dir, comp, ctx)
        if not files.found:
            warnings.append(f"[{tname}] component {comp.label} was not found in {comp.pack.full_name}.")
        incs += files.include_dirs
        for src in files.sources:
            if not (src.lower().endswith(".s") and is_arm_syntax_asm(src)):
                pack_sources.append(src)
        if comp.cclass == "Device" and device:
            dev_dirs, dev_defines = device_compile_info(pack_dir, device.name)
            incs += dev_dirs
            tgt.defines = list(dict.fromkeys(tgt.defines + dev_defines))
    if any(_applies(t, tname) for _, t in rte.components):
        # pack-aware IDEs define _RTE_ so code (and RTE_Components.h) knows an RTE is in use
        tgt.defines = list(dict.fromkeys(tgt.defines + ["_RTE_"]))
    tgt.include_paths = list(dict.fromkeys(incs))
    if pack_sources:
        # uVision also lists some component sources in the project's own groups (often as an
        # absolute C:/Keil_v5/ARM/PACK/... path, remapped above): compile each file once.
        present = {os.path.normcase(proj.abspath(f)) for g in proj.groups for f in g.files}
        grp = proj.group("RTE (from packs)", create=True)
        for src in pack_sources:
            key = os.path.normcase(os.path.normpath(src))
            if key not in present:
                present.add(key)
                grp.files.append(src)       # absolute: they stay inside the installed pack
        if not grp.files:
            proj.groups.remove(grp)

    # A copied RTE source that needs a header from a pack that isn't installed
    # (e.g. system_stm32f10x.c needs stm32f10x.h) is left out instead of failing.
    search = [proj.abspath(i) for i in tgt.include_paths]
    for rel, targets in rte_sources:
        if not _applies(targets, tname):
            tgt.excluded_files.append(rel)
            continue
        try:
            with open(proj.abspath(rel), "r", encoding="utf-8", errors="replace") as fh:
                wanted = _INCLUDE_RE.findall(fh.read())
        except OSError:
            continue
        here = os.path.dirname(proj.abspath(rel))
        missing = [h for h in wanted if not any(os.path.isfile(os.path.join(d, h)) for d in [here] + search)]
        if missing:
            tgt.excluded_files.append(rel)
            extra = (" ForgeM's startup supplies a default SystemInit(), so the clock stays at its reset "
                     "setting until your code configures it." if "system_" in os.path.basename(rel) else "")
            warnings.append(f"[{tname}] {rel} needs {', '.join(missing)} (from a pack that isn't installed) and "
                            f"was left out of the build.{extra}")
    tgt.excluded_files = list(dict.fromkeys(tgt.excluded_files))


def _write_generated(proj: Project, tgt: Target, device: Device, asm_startups: list[str],
                     startup: ArmStartup | None = None) -> None:
    if startup:
        script = templates.linker_script(device, stack_size=startup.stack_size, heap_size=startup.heap_size)
    else:
        script = templates.linker_script(device)
    files = {tgt.linker_script: script}
    if asm_startups:
        stem = re.sub(r"[^A-Za-z0-9_.-]", "_", device.name.lower())
        files[f"startup/startup_{stem}_gcc.c"] = templates.startup_c(device, startup.vectors if startup else None)
    for rel, text in files.items():
        full = proj.abspath(rel)
        if os.path.exists(full):
            continue
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as fh:
            fh.write(text)
