"""The ``forgem`` command.

Usage::

    forgem                         open the IDE
    forgem gui [project.forgem]    open the IDE (optionally with a project)
    forgem build  <project> [-t TARGET] [--rebuild] [--clean] [-j N] [-v] [--makefile FILE]
    forgem flash  <project> [-t TARGET] [--erase] [--no-verify] [--no-reset] [--probe openocd|pyocd]
    forgem import <file.uvprojx> [-o out.forgem]
    forgem check  <paths...> [--strict] [--on-board] [--report FILE.md|.json] [-t TARGET]
                  [--simulate [--record | --no-record] [--capture LIST]]
    forgem packs  list | install <Vendor.Name[.version] | URL | file.pack>...
    forgem new    <folder> (--device NAME | --board NAME) [--name NAME] [--probe openocd|pyocd|simulator]
                  [--example blinky|freertos] [--fetch-packs]
    forgem simulate <project> [--run-ms N] [--engine renode|qemu] [--record | --no-record] [--capture LIST]
                                   build and run it in the simulator, optionally keeping a session record
    forgem engines                 list simulation engines, their capabilities and boards
    forgem tools  list | install [renode] [qemu]
    forgem devices [--json]        list known devices and what ForgeM supports for each
    forgem boards  [--json] [--install FILE]   board packages: boards, custom devices, problems
    forgem toolchain [--json] [--check] [--refresh] [--redact]   detected tools and their health
    forgem doctor    [--json] [--check] [--refresh] [--redact]   tools, engines and devices in one report
    forgem session <project> [-t TARGET] [--json] [--validate-svd]   saved workspace state and artifacts
    forgem records list|show|pin|unpin|delete|finalize|check <project> [ID] [--json] [--yes]
                                   the project's session records (ADR 0011)

The subcommands, their summaries and the GUI commands that match them are catalogued in
:mod:`forgem.core.commands`, which the GUI's command palette shares.

Exit status is 0 on success, 1 on build/flash failure, 2 on usage errors (and when recording was
asked for but refused, so nothing ran).
Everything except ``gui`` works without Qt installed.
"""

from __future__ import annotations

import argparse
import os
import sys

from forgem import __version__


def _print(kind: str, text: str) -> None:
    stream = sys.stderr if kind in ("error", "warning") else sys.stdout
    prefix = {"cmd": "  ", "error": "error: ", "warning": "warning: ", "ok": "", "info": "",
              "out": "    "}.get(kind, "")
    print(prefix + text, file=stream, flush=True)


def _find_project(path: str) -> str:
    """Accept a .forgem file or a folder containing exactly one."""
    from forgem.core.project import ProjectError
    from forgem.core.workspace import find_project

    try:
        return find_project(path)
    except ProjectError as exc:
        raise SystemExit(f"error: {exc}") from None


def _warn_untrusted(project, settings) -> None:
    """Naming a project on the command line is consent; still say what in it runs code."""
    from forgem.core import trust
    found = trust.findings(project)
    if found and not trust.is_trusted(project, settings.trusted_projects, found):
        print(f"warning: {project.name} makes a tool run code from the project:", file=sys.stderr)
        print(trust.summary(found), file=sys.stderr, flush=True)


def cmd_build(args: argparse.Namespace) -> int:
    from forgem.core import builder
    from forgem.core.project import Project, ProjectError
    from forgem.core.settings import Settings
    from forgem.core.toolchain import detect

    try:
        project = Project.load(_find_project(args.project))
    except ProjectError as exc:
        _print("error", str(exc))
        return 2
    settings = Settings.load()
    tc = detect(settings)
    if args.makefile:
        text = builder.generate_makefile(project, tc, args.target)
        with open(args.makefile, "w", encoding="utf-8") as fh:
            fh.write(text)
        _print("ok", f"Makefile written to {args.makefile}")
        return 0
    if args.clean:
        try:
            removed = builder.clean(project, args.target)
        except (ValueError, OSError) as exc:
            _print("error", str(exc))
            return 1
        _print("ok", "Removed " + (", ".join(removed) if removed else "nothing"))
        return 0
    if not tc.can_build:
        for p in tc.problems:
            _print("error", p)
        return 1
    _warn_untrusted(project, settings)
    result = builder.build(project, tc, _print, args.target, rebuild=args.rebuild,
                           jobs=args.jobs or settings.parallel_jobs, verbose=args.verbose)
    return 0 if result.success else 1


def cmd_flash(args: argparse.Namespace) -> int:
    from forgem.core import flasher
    from forgem.core.project import Project, ProjectError
    from forgem.core.settings import Settings
    from forgem.core.toolchain import detect

    try:
        project = Project.load(_find_project(args.project))
        target = project.target(args.target)
    except ProjectError as exc:
        _print("error", str(exc))
        return 2
    if args.probe:
        target.debug.probe = args.probe
    settings = Settings.load()
    tc = detect(settings)
    image = args.image or project.elf_path(target)
    if not os.path.isfile(image):
        _print("error", f"{image} does not exist - build the project first")
        return 1
    try:
        argv = flasher.flash_command(project, tc, target, settings, image=image,
                                     erase_chip=True if args.erase else None,
                                     verify=False if args.no_verify else None,
                                     reset=False if args.no_reset else None)
    except flasher.FlashError as exc:
        _print("error", str(exc))
        return 1
    _warn_untrusted(project, settings)
    code = flasher.run_command(argv, lambda s: _print("out", s), cwd=project.directory)
    _print("ok" if code == 0 else "error", "Download finished" if code == 0 else f"Download failed (exit code {code})")
    return 0 if code == 0 else 1


def cmd_import(args: argparse.Namespace) -> int:
    from forgem.importers.uvprojx import import_uvprojx

    if args.fetch_packs:
        fetch_missing_packs([args.file])
    try:
        result = import_uvprojx(args.file, args.output)
    except (OSError, ValueError) as exc:
        _print("error", str(exc))
        return 1
    p = result.project
    _print("ok", f"Created {p.path}: {len(p.targets)} target(s), {len(p.all_files())} file(s)")
    for w in result.warnings:
        _print("info", "warning: " + w)
    return 0


def _progress_printer(label: str):
    state = {"last": -1}

    def progress(done: int, total: int) -> None:
        pct = int(100 * done / total) if total else -1
        if pct // 10 != state["last"] // 10:
            state["last"] = pct
            print(f"  {label}: {pct}%" if pct >= 0 else f"  {label}: {done // 1024} KiB", flush=True)

    return progress


def fetch_missing_packs(paths: list[str]) -> int:
    """Install every pack the .uvprojx files under ``paths`` need and don't have yet."""
    from forgem.core.checker import find_projects
    from forgem.importers.uvprojx import required_packs
    from forgem.packs.components import fetch_and_install, find_installed_pack

    wanted = {}
    for p in find_projects(paths):
        if p.endswith(".uvprojx"):
            for ref in required_packs(p):
                wanted.setdefault((ref.vendor, ref.name), ref)
    failures = 0
    for ref in wanted.values():
        if find_installed_pack(ref):
            continue
        _print("info", f"Installing pack {ref.full_name} from {ref.download_url}")
        try:
            info = fetch_and_install(ref, _progress_printer(ref.full_name))
            _print("ok", f"Installed {info.full_name} ({len(info.devices)} device(s))")
        except (OSError, ValueError) as exc:
            failures += 1
            _print("error", f"could not install {ref.full_name}: {exc}")
    return failures


def cmd_packs(args: argparse.Namespace) -> int:
    """List installed packs, or install packs by name, URL or .pack file."""
    from forgem.packs import cmsis_pack
    from forgem.packs.components import PackRef, fetch_and_install, parse_pack_spec

    if args.action == "list":
        rows = cmsis_pack.installed_packs()
        for vendor, name, ver, folder in rows:
            print(f"{vendor}.{name}.{ver:<12} {folder}")
        if not rows:
            print("no packs installed (folder: " + cmsis_pack.packs_dir() + ")")
        return 0
    if not args.specs:
        _print("error", "name at least one pack: Vendor.Name[.version], a URL or a .pack file")
        return 2
    code = 0
    for spec in args.specs:
        try:
            if os.path.isfile(spec):
                info = cmsis_pack.install_pack(spec)
            elif spec.startswith(("http://", "https://")):
                fname = spec.rstrip("/").rsplit("/", 1)[-1]
                ref = parse_pack_spec(fname)
                base = spec[: -len(fname)]
                info = fetch_and_install(PackRef(ref.vendor, ref.name, ref.version, base), _progress_printer(fname))
            else:
                info = fetch_and_install(parse_pack_spec(spec), _progress_printer(spec))
            _print("ok", f"Installed {info.full_name} ({len(info.devices)} device(s))")
        except (OSError, ValueError) as exc:
            _print("error", f"{spec}: {exc}")
            code = 1
    return code


def _record_overrides(args: argparse.Namespace):
    """``--record``/``--no-record``/``--capture`` as overrides for this invocation (never saved)."""
    from forgem.core.records import CATEGORIES
    from forgem.core.workspace import RecordOverrides

    record = getattr(args, "record", None)
    names = [name.strip() for name in (getattr(args, "capture", "") or "").split(",") if name.strip()]
    unknown = [name for name in names if name not in CATEGORIES]
    if unknown:
        raise ValueError(f"unknown capture categories: {', '.join(unknown)} (choose from {', '.join(CATEGORIES)})")
    if names and record is False:
        raise ValueError("--capture grants categories for a recorded run; it cannot be used with --no-record")
    return RecordOverrides(record, frozenset(names))


def cmd_check(args: argparse.Namespace) -> int:
    """Build and verify every project found under the given paths (see core/checker.py)."""
    import tempfile

    from forgem.core import checker
    from forgem.core.settings import Settings
    from forgem.core.toolchain import detect

    settings = Settings.load()
    try:
        overrides = _record_overrides(args)
    except ValueError as exc:
        _print("error", str(exc))
        return 2
    if not args.simulate and (overrides.record is not None or overrides.capture):
        _print("error", "--record, --no-record and --capture apply to simulated runs; add --simulate")
        return 2
    tc = detect(settings)
    if args.fetch_packs:
        fetch_missing_packs(args.paths)
    work = os.path.abspath(args.work) if args.work else tempfile.mkdtemp(prefix="forgem-check-")
    quiet = args.quiet

    def emit(kind: str, text: str) -> None:
        if kind == "notice":
            print(text, file=sys.stderr, flush=True)
        elif (kind in ("error", "warning", "info") or (not quiet and kind in ("cmd", "ok"))
                or (args.verbose and kind == "out")):
            _print(kind if kind in ("error", "warning") else "info", text)

    reports = checker.check_many(args.paths, tc, work, emit, targets=args.target or None, strict=args.strict,
                                 on_board=args.on_board, settings=settings, jobs=args.jobs,
                                 simulate=args.simulate, run_ms=args.run_ms,
                                 engine=getattr(args, "engine", "") or "", record=overrides)
    print()
    print(checker.render_text(reports))
    print(f"\nWork folder (build output): {work}")
    if args.report:
        text = checker.render_json(reports) if args.report.endswith(".json") else checker.render_markdown(reports)
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(f"Report written to {args.report}")
    if not reports:
        return 2
    if any(target.record_refused for report in reports for target in report.targets):
        return 2
    return 1 if any(r.status == checker.FAIL for r in reports) else 0


def cmd_new(args: argparse.Namespace) -> int:
    import dataclasses

    from forgem.core.templates import FREERTOS_PACK, create_project, find_freertos_pack

    board = None
    if args.board:
        from forgem.core.boards import get_board
        board = get_board(args.board)
        if board is None:
            _print("error", f"unknown board {args.board!r} (see 'forgem boards')")
            return 2
        if args.probe:
            board = dataclasses.replace(board, probe=args.probe)
    elif not args.device:
        _print("error", "give --device NAME or --board NAME")
        return 2
    device = args.device or board.device
    name = args.name or os.path.basename(os.path.abspath(args.folder))
    if args.example == "freertos" and args.fetch_packs and not find_freertos_pack():
        from forgem.packs.components import PackRef, fetch_and_install
        _print("info", "Installing pack ARM.CMSIS-FreeRTOS")
        try:
            fetch_and_install(PackRef(*FREERTOS_PACK), _progress_printer("ARM.CMSIS-FreeRTOS"))
        except (OSError, ValueError) as exc:
            _print("error", f"could not install the FreeRTOS pack: {exc}")
            return 1
    try:
        proj = create_project(args.folder, name, device, probe=args.probe or "openocd", example=args.example,
                              board=board)
    except ValueError as exc:
        _print("error", str(exc))
        return 2
    _print("ok", f"Created {proj.path}")
    return 0


def cmd_simulate(args: argparse.Namespace) -> int:
    """Build one project and run it in the simulator (same as check --simulate)."""
    args.paths = [args.project]
    args.simulate = True
    args.on_board = False
    args.strict = False
    args.fetch_packs = False
    args.report = None
    args.quiet = False
    args.verbose = False
    args.jobs = 0
    return cmd_check(args)


def _health_line(found) -> str:
    from forgem.core.health import COMPAT_TEXT, STATE_TEXT
    version = f" {found.version_text}" if found.version_text else ""
    compat = f"; {COMPAT_TEXT[found.compat].lower()}" if found.usable else ""
    features = "features negotiated" if found.negotiated else "features not negotiated"
    reason = f" ({found.reason})" if found.reason and not found.usable else ""
    return f"{STATE_TEXT[found.state]}{version}{compat}; {features}{reason}"


def cmd_engines(args: argparse.Namespace) -> int:
    """List the simulation engine adapters: installation, health, capabilities and boards."""
    from forgem.core import health
    from forgem.core.toolchain import detect
    from forgem.engines.capabilities import CapabilityContext
    from forgem.engines.contracts import EngineDiscovery, TargetDiscovery
    from forgem.engines.registry import default_registry

    tc = detect()
    engines = default_registry().engines()
    checked = health.check_toolchain(tc, force=getattr(args, "refresh", False),
                                     ids=tuple(engine.id for engine in engines))
    context = CapabilityContext(toolchain=tc, health=tuple(checked.values()))
    for engine in engines:
        exe = engine.executable(tc) if isinstance(engine, EngineDiscovery) else ""
        found = checked.get(engine.id)
        version = found.version_text if found is not None else ""
        state = (f"{exe} ({version or 'version unknown'})" if exe else
                 "not installed" if isinstance(engine, EngineDiscovery) else "installation discovery unavailable")
        print(f"{engine.display_name} [{engine.id}]: {state}")
        if exe and found is not None:
            print(f"  installed build: {_health_line(found)}; a version answer is not runtime proof")
        print("  capabilities (declarations, not verification):")
        for status in engine.capability_catalog(context).statuses():
            state = "available" if status.available else "unavailable"
            print(f"    {status.descriptor.label}: {state}; {status.reason}")
        for target in engine.targets(tc) if isinstance(engine, TargetDiscovery) else ():
            print(f"  board {target.id:<18} {target.description}")
    return 0


def cmd_tools(args: argparse.Namespace) -> int:
    """Show or install the external programs ForgeM can use."""
    from forgem.core import simulator
    from forgem.core.toolchain import detect

    if args.action == "list":
        tc = detect()
        for name, path in tc.summary():
            print(f"{name:<8} {path}")
        print("\nSimulator: " + ("Renode (whole chip) " + tc.renode if tc.renode else "Renode not installed") +
              "; " + ("QEMU " + tc.qemu if tc.qemu else "QEMU not installed"))
        return 0
    code = 0
    for tool in args.tools or ["renode", "qemu"]:
        try:
            if tool == "qemu":
                path = simulator.install_qemu(progress=_progress_printer("xPack QEMU Arm"))
            elif tool == "renode":
                path = simulator.install_renode(progress=_progress_printer("Renode"))
            else:
                _print("error", f"unknown tool '{tool}' (qemu or renode)")
                code = 2
                continue
            _print("ok", f"{tool} installed: {path}")
        except (OSError, ValueError, simulator.SimulatorError) as exc:
            _print("error", f"{tool}: {exc}")
            code = 1
    return code


def cmd_devices(args: argparse.Namespace) -> int:
    import json
    from forgem.core.devices import all_devices
    from forgem.engines.device_support import device_support

    devices = all_devices()
    if getattr(args, "json", False):
        rows = []
        for d in devices.values():
            support = device_support(d)
            rows.append({"name": d.name, "vendor": d.vendor, "core": d.core,
                         "flash": {"start": d.flash.start, "size": d.flash.size},
                         "ram": {"start": d.ram.start, "size": d.ram.size},
                         "source": support.aspect("known").level,
                         "support": {k: v for k, v in support.to_dict().items() if k != "device"}})
        print(json.dumps({"devices": rows}, indent=2))
        return 0
    for d in devices.values():
        print(f"{d.name:<16} {d.core:<11} flash {d.flash.size // 1024:>5} KiB @0x{d.flash.start:08X}  "
              f"RAM {d.ram.size // 1024:>4} KiB @0x{d.ram.start:08X}  {d.vendor}")
        print(f"  {device_support(d).summary()}")
    print("\nSupport levels are what ForgeM is set up to do for each part, not verification; "
          "'forgem doctor' shows whether the tools are installed.")
    return 0


#: ``forgem boards`` exit codes.
EXIT_BOARDS_OK, EXIT_BOARDS_PROBLEM, EXIT_BOARDS_REFUSED = 0, 1, 2


def cmd_boards(args: argparse.Namespace) -> int:
    """List installed board packages (boards, custom devices, problems) or install one."""
    import json
    from forgem.core import boards
    from forgem.core.devices import get_device
    from forgem.engines.device_support import device_support

    if args.install:
        try:
            destination, package = boards.install_package(args.install)
        except boards.BoardError as exc:
            _print("error", f"board package refused: {exc}")
            return EXIT_BOARDS_REFUSED
        if not args.json:
            _print("ok", f"Installed board package {package.name}: {len(package.boards)} board(s), "
                   f"{len(package.devices)} device(s) -> {destination}")
        for note in package.diagnostics:
            _print("warning", f"{note.subject}: {note.message}")
    found = boards.catalog()
    code = EXIT_BOARDS_PROBLEM if any(note.level == "error" for note in found.diagnostics) else EXIT_BOARDS_OK
    rows = []
    for board in found.boards.values():
        device = get_device(board.device)
        support = device_support(device) if device is not None else None
        rows.append((board, support))
    if getattr(args, "json", False):
        print(json.dumps({
            "folder": boards.boards_dir(),
            "packages": [{"name": p.name, "file": os.path.basename(p.path), "valid": p.valid,
                          "boards": len(p.boards), "devices": len(p.devices)} for p in found.packages],
            "boards": [{**board.to_dict(),
                        "support": ({k: v for k, v in support.to_dict().items() if k != "device"}
                                    if support else None)} for board, support in rows],
            "devices": sorted(found.devices),
            "diagnostics": [{"level": n.level, "subject": n.subject, "message": n.message}
                            for n in found.diagnostics]}, indent=2))
        return code
    if not found.packages:
        print(f"No board packages installed (folder: {boards.boards_dir()}).")
        print("Install one with: forgem boards --install FILE.json")
        return code
    for board, support in rows:
        print(f"{board.name}  [{board.package}]  device {board.device}"
              + (f", probe {board.probe}" if board.probe else ""))
        if support is not None:
            print(f"  {support.summary()}")
    if found.devices:
        print("custom devices: " + ", ".join(sorted(found.devices)))
    for note in found.diagnostics:
        _print("error" if note.level == "error" else "warning", f"{note.subject}: {note.message}")
    return code


#: ``forgem toolchain --check`` exit codes.
EXIT_HEALTHY, EXIT_REQUIRED_MISSING, EXIT_REQUIRED_UNUSABLE = 0, 3, 4


def _redactor(enabled: bool):
    home = os.path.expanduser("~")

    def redact(text: str) -> str:
        if not enabled or not text or not home or home == os.sep:
            return text
        return text.replace(home, "~")
    return redact


def _check_tools(refresh: bool):
    """Detect and check every tool once: ``(toolchain, health by tool, missing, unusable, exit code)``.

    ``toolchain`` and ``doctor`` share this, so both apply the same required-tool policy."""
    from forgem.core import health, tools
    from forgem.core.toolchain import detect

    tc = detect()
    checked = health.check_toolchain(tc, force=refresh)
    required = {spec.id for spec in tools.TOOLS if spec.requirement is tools.Requirement.REQUIRED}
    missing = sorted(tid for tid in required if checked[tid].state is health.HealthState.MISSING)
    unusable = sorted(tid for tid in required if checked[tid].state in (
        health.HealthState.INCOMPATIBLE, health.HealthState.UNRESPONSIVE, health.HealthState.PROBE_FAILED,
        health.HealthState.UNKNOWN))
    code = (EXIT_REQUIRED_MISSING if missing else EXIT_REQUIRED_UNUSABLE if unusable else EXIT_HEALTHY)
    return tc, checked, missing, unusable, code


def cmd_toolchain(args: argparse.Namespace) -> int:
    """Detected tools with their checked version and compatibility (one shared health policy)."""
    import json

    tc, checked, missing, unusable, code = _check_tools(getattr(args, "refresh", False))
    redact = _redactor(getattr(args, "redact", False))
    if getattr(args, "json", False):
        print(json.dumps({"tools": [found.to_dict(redact) for found in checked.values()],
                          "notes": [redact(text) for text in tc.problems],
                          "required_missing": missing, "required_unusable": unusable,
                          "exit_code": code if getattr(args, "check", False) else EXIT_HEALTHY}, indent=2))
    else:
        for name, path in tc.summary():
            print(f"{name:<8} {redact(path)}")
        for p in tc.problems:
            print("note: " + redact(p))
        print("\nhealth (a version answer is not proof that a board, probe or firmware works):")
        for tool_id, found in checked.items():
            print(f"  {tool_id:<13} {_health_line(found)}")
            for _key, text in found.restrictions:
                print(f"  {'':<13} restricted: {text}")
            for text in found.diagnostics:
                print(f"  {'':<13} {redact(text)}")
    return code if getattr(args, "check", False) else EXIT_HEALTHY


def _engine_rows(tc, checked) -> list[dict]:
    """One row per registered simulation engine: installation and checked health."""
    from forgem.core.health import STATE_TEXT
    from forgem.engines.contracts import EngineDiscovery
    from forgem.engines.registry import default_registry

    rows = []
    for engine in default_registry().engines():
        discoverable = isinstance(engine, EngineDiscovery)
        found = checked.get(engine.id)
        rows.append({"id": engine.id, "name": engine.display_name,
                     "executable": engine.executable(tc) if discoverable else "",
                     "discovery": discoverable,
                     "state": found.state.value if found is not None else "",
                     "state_text": STATE_TEXT[found.state] if found is not None else "",
                     "version": found.version_text if found is not None else ""})
    return rows


def cmd_doctor(args: argparse.Namespace) -> int:
    """One installation report: tool health, simulation engines and the device database.

    It uses the same checks as ``toolchain`` (and its ``--check`` exit codes) and the engine
    registry behind ``engines``; it does not start an engine, a probe or a build."""
    import json
    import platform
    from forgem.core.devices import all_devices
    from forgem.packs import cmsis_pack

    tc, checked, missing, unusable, code = _check_tools(getattr(args, "refresh", False))
    redact = _redactor(getattr(args, "redact", False))
    engines = _engine_rows(tc, checked)
    devices = len(all_devices())
    try:
        packs = len(cmsis_pack.installed_packs())
    except OSError:
        packs = None
    verdict = ("required tools missing: " + ", ".join(missing) if missing else
               "required tools not usable: " + ", ".join(unusable) if unusable else "required tools usable")
    if getattr(args, "json", False):
        print(json.dumps({"forgem": __version__, "python": platform.python_version(), "platform": sys.platform,
                          "tools": [found.to_dict(redact) for found in checked.values()],
                          "notes": [redact(text) for text in tc.problems],
                          "engines": [dict(row, executable=redact(row["executable"])) for row in engines],
                          "devices": devices, "packs": packs,
                          "required_missing": missing, "required_unusable": unusable, "verdict": verdict,
                          "exit_code": code if getattr(args, "check", False) else EXIT_HEALTHY}, indent=2))
        return code if getattr(args, "check", False) else EXIT_HEALTHY
    print(f"ForgeM {__version__}, Python {platform.python_version()} on {sys.platform}")
    print("\ntools (a version answer is not proof that a board, probe or firmware works):")
    for tool_id, found in checked.items():
        print(f"  {tool_id:<13} {_health_line(found)}")
        for text in found.diagnostics:
            print(f"  {'':<13} {redact(text)}")
    for text in tc.problems:
        print("  note: " + redact(text))
    print("\nsimulation engines:")
    for row in engines:
        where = redact(row["executable"]) or ("not installed" if row["discovery"] else "no installation discovery")
        print(f"  {row['name']} [{row['id']}]: {where}" + (f"; {row['state_text']}" if row["state_text"] else ""))
    print(f"\ndevices: {devices} known; CMSIS packs: " + ("unreadable" if packs is None else f"{packs} installed"))
    print(f"\nresult: {verdict}")
    return code if getattr(args, "check", False) else EXIT_HEALTHY


def cmd_session(args: argparse.Namespace) -> int:
    """A project's saved workspace state and the artifacts a session uses (read-only).

    Exit 0 when everything is readable and present, 1 when something is missing or cannot
    be read, 2 when the project cannot be opened.  An unreadable session file is reported
    and left in place; the IDE sets it aside when it next opens the project."""
    import json
    from forgem.core import workspace
    from forgem.core.project import Project, ProjectError
    from forgem.debug.breakpoints import deserialize

    try:
        project = Project.load(_find_project(args.project))
        project.target(args.target)
    except ProjectError as exc:
        _print("error", str(exc))
        return 2
    loaded = workspace.load_session(project, recover=False)
    missing = workspace.missing_files(project, loaded.state)
    artifacts, artifact_notes = workspace.session_artifacts(project, args.target, validate_svd=args.validate_svd)
    notes = [*loaded.diagnostics, *missing, *artifact_notes]
    code = 1 if any(note.level != "info" for note in notes) else 0
    state = loaded.state
    if args.json:
        print(json.dumps({"project": project.path, "target": project.target(args.target).name,
                          "session": {"path": loaded.path, "status": loaded.status, "schema": workspace.SESSION_SCHEMA,
                                      "open_files": state.open_files, "current": state.current,
                                      "watches": state.watches,
                                      "breakpoints": len(deserialize(state.breakpoint_config, project.directory))
                                      if isinstance(state.breakpoint_config, dict) else len(state.breakpoints),
                                      "visualization": state.visualization is not None},
                          "artifacts": [artifact.to_dict() for artifact in artifacts],
                          "diagnostics": [note.to_dict() for note in notes], "exit_code": code}, indent=2))
        return code
    print(f"{project.name} [{project.target(args.target).name}]")
    print(f"\nworkspace state: {loaded.path} ({loaded.status})")
    if state.open_files:
        print("  open files: " + ", ".join(state.open_files))
    if state.watches:
        print("  watches: " + ", ".join(state.watches))
    print("\nartifacts:")
    for artifact in artifacts:
        flags = ("present" if artifact.exists else "missing") + (", built by ForgeM" if artifact.owned else "")
        print(f"  {artifact.kind:<9} {artifact.path} ({flags})" + (f"; {artifact.note}" if artifact.note else ""))
    for note in notes:
        subject = "" if note.subject == "session" else note.subject + ": "
        print(f"  {note.level}: {subject}{note.message}")
    if code:
        summary = "something is missing or unreadable"
    elif not artifacts[0].exists:
        summary = "no saved file is missing; the target is not built yet"
    else:
        summary = "nothing is missing"
    print("\nresult: " + summary)
    return code


def cmd_gui(args: argparse.Namespace) -> int:
    from forgem.ui.app import run_gui

    return run_gui(project=getattr(args, "project", None), screenshot=getattr(args, "screenshot", None))


def _print_record(info, integrity) -> None:
    from forgem.core import records
    manifest = info.manifest or {}
    print(f"record {info.record_id}: {records.describe(info)}")
    for problem in info.problems:
        print(f"  problem: {problem}")
    if manifest:
        engine = manifest.get("engine") or {}
        print(f"  target: {manifest.get('target', '?')}   created: {manifest.get('created_utc', '?')}")
        print(f"  engine: {engine.get('kind', '?')} {engine.get('version') or ''}".rstrip())
        finalization = manifest.get("finalization") or {}
        if finalization:
            print(f"  finalized by: {finalization.get('by')} at {finalization.get('utc')}")
        print("  complete means the record was finalized, not that the run passed")
        engine_exit = manifest.get("engine_exit")
        if isinstance(engine_exit, dict):
            if type(engine_exit.get("signal")) is int:
                print(f"  engine ended by signal {engine_exit['signal']}")
            elif type(engine_exit.get("code")) is int:
                print(f"  engine exit code: {engine_exit['code']}")
        tail = manifest.get("engine_log_tail")
        if info.state == "finalized" and isinstance(tail, dict) and tail.get("lines"):
            print(f"  engine's last {len(tail['lines'])} line(s), redacted:")
            for line in tail["lines"]:
                print(f"    | {line}")
        effective = manifest.get("effective") or {}
        print("  captured: " + (", ".join(name for name, on in effective.items() if on) or "nothing"))
        for category, reason in sorted((manifest.get("capture_reasons") or {}).items()):
            print(f"  not captured: {category} ({reason})")
        for artifact in manifest.get("artifacts", []):
            dropped = artifact.get("dropped_bytes")
            state = "complete" if artifact.get("complete") else (
                f"truncated, {dropped} byte(s) dropped" if dropped else "incomplete")
            print(f"  artifact {artifact.get('id')} [{artifact.get('kind')}, clock {artifact.get('clock')}]: "
                  f"{artifact.get('stored_bytes', 0)} byte(s) stored, {state}")
        stored = manifest.get("assertions")
        if isinstance(stored, dict) and stored.get("results"):
            print(f"  assertions evaluated when recorded (verdict {info.verdict}):")
            for result in stored["results"]:
                print(f"    {result.get('status', '?'):4}  {result.get('label', '?')}: {result.get('detail', '')}")
    if integrity is not None:
        print("  integrity: " + ("ok" if integrity.ok else "FAILED"))
        for problem in integrity.problems:
            print(f"    problem: {problem}")
        for note in integrity.notes:
            print(f"    note: {note}")


def _print_evaluation(evaluation, why: str) -> None:
    if evaluation is None:
        print(f"  assertions: {why}")
        return
    if not evaluation.results:
        print("  assertions: none evaluated; none are defined for this record's target (verdict not-evaluated)")
        return
    source = ("the definitions stored in the record" if evaluation.source == "record"
              else "the target's current definitions (the record stores none)")
    print(f"  assertions evaluated offline from the saved files, using {source}: verdict {evaluation.verdict}")
    for result in evaluation.results:
        print(f"    {result['status']:4}  {result['label']}: {result['detail']}")
    if evaluation.reproduced is True:
        print("  offline results reproduce the results recorded at finalization")
    elif evaluation.reproduced is False:
        print("  MISMATCH: offline results differ from the results recorded at finalization")


def _confirm_delete(args: argparse.Namespace) -> bool:
    if args.yes:
        return True
    if not sys.stdin.isatty():
        _print("error", "deleting a record needs --yes, or a terminal to type the record id")
        return False
    try:
        typed = input(f"Delete record {args.record_id} and its files? Type the record id to confirm: ")
    except EOFError:
        typed = ""
    if typed.strip() != args.record_id:
        _print("error", "the id did not match; nothing was deleted")
        return False
    return True


def cmd_records(args: argparse.Namespace) -> int:
    """List, inspect, pin, delete, finalize or check a project's session records (ADR 0011)."""
    import json

    from forgem.core import records
    from forgem.core.project import Project, ProjectError
    from forgem.core.recorder import offline_evaluation

    try:
        project = Project.load(_find_project(args.project))
    except ProjectError as exc:
        _print("error", str(exc))
        return 2
    if args.action == "list" and args.record_id:
        _print("error", "'records list' takes no record id")
        return 2
    if args.action != "list" and not args.record_id:
        _print("error", f"'records {args.action}' needs a record id (see 'forgem records list')")
        return 2
    if args.action == "delete" and not _confirm_delete(args):
        return 2
    try:
        store = records.RecordStore(project.directory)
    except records.RecordingUnavailable as exc:
        _print("error", str(exc))
        return 2
    except OSError as exc:
        _print("error", f"the project's records cannot be opened: {exc}")
        return 2
    try:
        with store:
            if args.action == "list":
                found = store.list()
                code = 1 if any(info.state in ("invalid", "newer") for info in found) else 0
                if args.json:
                    print(json.dumps({"project": project.path, "records": [info.summary() for info in found],
                                      "exit_code": code}, indent=2))
                    return code
                if not found:
                    print(f"{project.name}: no session records")
                for info in found:
                    print(f"{info.record_id}  {records.describe(info)}")
                    for problem in info.problems:
                        print(f"    problem: {problem}")
                return code
            if args.action in ("show", "check"):
                info = store.info(args.record_id)
                integrity = store.check(args.record_id)
                code = 0 if integrity.ok else 1
                evaluation, why = (None, "")
                if args.action == "check":
                    evaluation, why = offline_evaluation(store, project, info, integrity)
                    if evaluation is not None and (evaluation.verdict == "fail" or evaluation.reproduced is False):
                        code = 1
                if args.json:
                    body = {"record": info.summary(), "integrity": integrity.to_dict(), "exit_code": code}
                    if args.action == "show":
                        body["manifest"] = info.manifest
                    else:
                        body["assertions"] = (evaluation.to_dict() if evaluation is not None
                                              else {"verdict": "not-evaluated", "note": why})
                    print(json.dumps(body, indent=2))
                    return code
                _print_record(info, integrity)
                if args.action == "check":
                    _print_evaluation(evaluation, why)
                return code
            if args.action in ("pin", "unpin"):
                info = store.set_pinned(args.record_id, args.action == "pin")
                print(f"record {info.record_id}: {'pinned' if info.pinned else 'unpinned'}")
                return 0
            if args.action == "finalize":
                info = store.recover(args.record_id)
                print(f"record {info.record_id} finalized by recovery: {records.describe(info)}")
                print("  nothing was deleted; its artifacts are marked incomplete and its verdict is not-evaluated")
                return 0
            left = store.delete(args.record_id)
            if left:
                print(f"record {args.record_id}: ForgeM's files were deleted; these were not ForgeM's and were "
                      "left in place: " + ", ".join(left))
                return 1
            print(f"record {args.record_id} deleted")
            return 0
    except records.RecordNotFound as exc:
        _print("error", str(exc))
        return 2
    except (records.RecordError, OSError) as exc:
        _print("error", str(exc))
        return 1


def _add(sub, name: str) -> argparse.ArgumentParser:
    """A subcommand whose summary comes from the shared command catalog."""
    from forgem.core.commands import cli_command

    return sub.add_parser(name, help=cli_command(name).summary)


def _add_record_options(parser: argparse.ArgumentParser) -> None:
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--record", dest="record", action="store_const", const=True, default=None,
                       help="keep a session record of this run in the project's .forgem/sessions (this run only)")
    group.add_argument("--no-record", dest="record", action="store_const", const=False,
                       help="do not record this run, whatever this computer's setting for the project says")
    parser.add_argument("--capture", metavar="LIST",
                        help="for this run only, also allow these sensitive captures the target asks for: "
                             "gdb-values, trace, peripheral-logs, semihosting (comma-separated)")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="forgem",
                                 description="ForgeM - Open Embedded Systems Engineering Platform (Arm Cortex-M)")
    ap.add_argument("--version", action="version", version=f"ForgeM {__version__}")
    ap.add_argument("--screenshot", metavar="PNG", help="open the IDE, save a picture of the window and exit")
    sub = ap.add_subparsers(dest="command")

    p = _add(sub, "gui")
    p.add_argument("project", nargs="?")
    p.set_defaults(func=cmd_gui)

    p = _add(sub, "build")
    p.add_argument("project")
    p.add_argument("-t", "--target")
    p.add_argument("--rebuild", action="store_true", help="clean, then build everything")
    p.add_argument("--clean", action="store_true", help="only delete the build output")
    p.add_argument("-j", "--jobs", type=int, default=0)
    p.add_argument("-v", "--verbose", action="store_true", help="print full command lines")
    p.add_argument("--makefile", metavar="FILE", help="write an equivalent Makefile instead of building")
    p.set_defaults(func=cmd_build)

    p = _add(sub, "flash")
    p.add_argument("project")
    p.add_argument("-t", "--target")
    p.add_argument("--image", help="file to program (default: the target's .elf)")
    p.add_argument("--probe", choices=["openocd", "pyocd"])
    p.add_argument("--erase", action="store_true", help="erase the whole chip first")
    p.add_argument("--no-verify", action="store_true")
    p.add_argument("--no-reset", action="store_true")
    p.set_defaults(func=cmd_flash)

    p = _add(sub, "import")
    p.add_argument("file")
    p.add_argument("-o", "--output")
    p.add_argument("--fetch-packs", action="store_true",
                   help="download and install the CMSIS packs the project's components come from")
    p.set_defaults(func=cmd_import)

    p = _add(sub, "packs")
    p.add_argument("action", choices=["list", "install"])
    p.add_argument("specs", nargs="*", help="Vendor.Name[.version], a pack URL, or a .pack file")
    p.set_defaults(func=cmd_packs)

    p = _add(sub, "check")
    p.add_argument("paths", nargs="+", help="project files, or folders searched for them")
    p.add_argument("-t", "--target", action="append", help="only this target (repeatable)")
    p.add_argument("--strict", action="store_true", help="treat compiler warnings as failures")
    p.add_argument("--on-board", action="store_true",
                   help="also program the connected board and debug-run to main (needs hardware)")
    p.add_argument("--fetch-packs", action="store_true",
                   help="first download the CMSIS packs that imported projects need")
    p.add_argument("--simulate", action="store_true",
                   help="also run each firmware in the simulator (Renode/QEMU): reach main, no faults, RTOS state")
    p.add_argument("--run-ms", type=int, default=1500, help="how long to let it run in the simulator")
    p.add_argument("--work", metavar="DIR", help="folder for build output (default: a new temp folder)")
    p.add_argument("--report", metavar="FILE", help="write a report (.md, or .json for machine-readable)")
    p.add_argument("-j", "--jobs", type=int, default=0)
    p.add_argument("-q", "--quiet", action="store_true", help="only print the summary")
    p.add_argument("-v", "--verbose", action="store_true", help="also print compiler output")
    _add_record_options(p)
    p.set_defaults(func=cmd_check)

    p = _add(sub, "new")
    p.add_argument("folder")
    p.add_argument("--device", help="microcontroller (may be left out when --board is given)")
    p.add_argument("--board", help="board from an installed board package (sets the device and debug wiring)")
    p.add_argument("--name")
    p.add_argument("--probe", choices=["openocd", "pyocd", "simulator"],
                   help="debug probe tool (default: the board's, else openocd)")
    p.add_argument("--example", choices=["blinky", "freertos"], default="blinky",
                   help="starting program (freertos copies the kernel from the ARM.CMSIS-FreeRTOS pack)")
    p.add_argument("--fetch-packs", action="store_true", help="download the FreeRTOS pack if needed")
    p.set_defaults(func=cmd_new)

    p = _add(sub, "simulate")
    p.add_argument("project")
    p.add_argument("-t", "--target", action="append")
    p.add_argument("--run-ms", type=int, default=2000)
    p.add_argument("--work", metavar="DIR")
    p.add_argument("--engine", choices=["renode", "qemu"],
                   help="use this simulator instead of choosing one (Renode when it models the chip)")
    _add_record_options(p)
    p.set_defaults(func=cmd_simulate)

    p = _add(sub, "engines")
    p.add_argument("--refresh", action="store_true", help="check the installed tools again, ignoring cached answers")
    p.set_defaults(func=cmd_engines)

    p = _add(sub, "tools")
    p.add_argument("action", choices=["list", "install"])
    p.add_argument("tools", nargs="*", help="renode and/or qemu (default: both)")
    p.set_defaults(func=cmd_tools)

    p = _add(sub, "devices")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(func=cmd_devices)

    p = _add(sub, "boards")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--install", metavar="FILE", help="check a board package and copy it into the boards folder")
    p.set_defaults(func=cmd_boards)

    p = _add(sub, "toolchain")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--check", action="store_true",
                   help="exit 3 when a required tool is missing, 4 when one does not answer or is incompatible")
    p.add_argument("--refresh", action="store_true", help="check again, ignoring cached answers")
    p.add_argument("--redact", action="store_true", help="replace the home folder with ~ in paths")
    p.set_defaults(func=cmd_toolchain)

    p = _add(sub, "doctor")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--check", action="store_true",
                   help="exit 3 when a required tool is missing, 4 when one does not answer or is incompatible")
    p.add_argument("--refresh", action="store_true", help="check again, ignoring cached answers")
    p.add_argument("--redact", action="store_true", help="replace the home folder with ~ in paths")
    p.set_defaults(func=cmd_doctor)

    p = _add(sub, "session")
    p.add_argument("project")
    p.add_argument("-t", "--target")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--validate-svd", action="store_true", help="also parse the target's SVD file")
    p.set_defaults(func=cmd_session)

    p = _add(sub, "records")
    p.add_argument("action", choices=["list", "show", "pin", "unpin", "delete", "finalize", "check"])
    p.add_argument("project")
    p.add_argument("record_id", nargs="?", metavar="ID")
    p.add_argument("--json", action="store_true", help="machine-readable output (list, show, check)")
    p.add_argument("--yes", action="store_true", help="delete without asking for the record id")
    p.set_defaults(func=cmd_records)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not getattr(args, "func", None):
        return cmd_gui(args)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
