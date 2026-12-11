"""Turn a project target into GCC command lines and run them.

The build is split into two phases so each can be tested on its own:

**Planning** (:func:`plan_build`) - pure functions build the argument vector
for every compile, the link, ``objcopy`` (``.hex``/``.bin``) and ``size``.
Incremental builds skip an object file when *all* of these hold:

* the ``.o`` exists and is newer than its source,
* every header listed in its GCC dependency file (``-MMD``) is older than it,
* the exact command line is unchanged (a hash is stored in
  ``<output dir>/.forgem-state.json``), so changing a define or flag rebuilds.

**Running** (:func:`run_plan`) - executes the steps with :mod:`subprocess`
(compiles in parallel), streams every output line to a callback, parses
diagnostics and finally reads the ``size`` output.  The GUI runs this same
function in a worker thread; the ``forgem build`` command runs it directly.

:func:`generate_makefile` writes an equivalent stand-alone GNU Makefile for
people who prefer ``make`` or CI.
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable

from forgem.core.devices import get_device
from forgem.core.diagnostics import Diagnostic, SizeInfo, parse_line, parse_size
from forgem.core.project import Project, Target, file_kind
from forgem.core.toolchain import Toolchain
from forgem.core.paths import confined_path, portable_component
from pathlib import Path

STATE_FILE = ".forgem-state.json"
ARTIFACT_FILE = ".forgem-artifacts.json"


class CleanupError(ValueError):
    pass


def _managed_output(project: Project, target: Target) -> Path:
    root = Path(project.directory).resolve(strict=True)
    raw = (target.output_dir or f"build/{target.name}").replace("\\", "/")
    if ".." in raw.split("/"):
        raise CleanupError("unsafe clean output: parent traversal is not allowed")
    try:
        output = confined_path(root, root / raw)
        inputs = [project.path, *[project.abspath(source) for source in project.all_files()]]
        if target.linker_script:
            inputs.append(project.abspath(target.linker_script))
        if any(Path(source).resolve().is_relative_to(output) for source in inputs):
            raise ValueError("output contains project source files")
        return output
    except ValueError as exc:
        raise CleanupError(f"Cannot clean/manage output: {exc}. Choose a dedicated project output folder.") from exc


def _artifact_path(output: Path, relative: str) -> Path:
    parts = relative.replace("\\", "/").split("/")
    if (not relative or any(part in ("", ".", "..") for part in parts)
            or (len(parts) > 1 and parts[0] != "obj")
            or (len(parts) > 1 and Path(parts[-1]).suffix not in (".o", ".d"))
            or (len(parts) == 1 and relative != STATE_FILE
                and Path(relative).suffix not in (".elf", ".hex", ".bin", ".map"))):
        raise CleanupError(f"unsafe clean artifact record: {relative!r}")
    for part in parts:
        portable_component(part)
    return confined_path(output, output.joinpath(*parts))


def _artifact_record(project: Project, target: Target, output: Path) -> dict:
    record_path = output / ARTIFACT_FILE
    confined_path(output, record_path)
    try:
        record = json.loads(record_path.read_text(encoding="utf-8"))
        if (record["schema"] != 1 or record["project"] != str(Path(project.path).resolve())
                or record["target"] != target.name or not isinstance(record["files"], list)
                or not all(isinstance(item, str) for item in record["files"])):
            raise ValueError("ownership mismatch")
        for relative in record["files"]:
            _artifact_path(output, relative)
        return record
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise CleanupError(f"Cannot clean unmanaged output {output}: {exc}. "
                           "Build once to register generated artifacts; preserve other files.") from exc


def _record_artifacts(plan: BuildPlan) -> None:
    output = _managed_output(plan.project, plan.target)
    output.mkdir(parents=True, exist_ok=True)
    record_path = output / ARTIFACT_FILE
    previous = _artifact_record(plan.project, plan.target, output)["files"] if record_path.exists() else []
    files = {STATE_FILE, *previous}
    for step in plan.steps:
        if step.output:
            relative = Path(step.output).relative_to(output).as_posix()
            _artifact_path(output, relative)
            files.add(relative)
            if step.kind == "compile":
                files.add(str(Path(relative).with_suffix(".d")).replace("\\", "/"))
            elif step.kind == "link":
                files.add(str(Path(relative).with_suffix(".map")).replace("\\", "/"))
    record = {"schema": 1, "project": str(Path(plan.project.path).resolve()),
              "target": plan.target.name, "files": sorted(files)}
    _write_record(output, record)


def _write_record(output: Path, record: dict) -> None:
    from forgem.core.workspace import write_json_atomic
    record_path = confined_path(output, output / ARTIFACT_FILE)
    write_json_atomic(record_path, record, indent=None)


def owned_artifacts(project: Project, target_name: str | None = None) -> set[str]:
    """Output-relative files the target's ownership record says ForgeM generated.

    Empty when nothing was built yet; :class:`CleanupError` when the output folder or its
    record is unsafe or belongs to another project or target."""
    target = project.target(target_name)
    output = _managed_output(project, target)
    if not (output / ARTIFACT_FILE).exists():
        return set()
    return set(_artifact_record(project, target, output)["files"])


# --------------------------------------------------------------------- flags
def cpu_flags(target: Target) -> list[str]:
    """Architecture flags shared by compiler, assembler and linker."""
    flags = [f"-mcpu={target.cpu}", "-mthumb"]
    if target.float_abi in ("hard", "softfp") and target.fpu:
        flags += [f"-mfpu={target.fpu}", f"-mfloat-abi={target.float_abi}"]
    else:
        flags.append("-mfloat-abi=soft")
    return flags


def common_compile_flags(project: Project, target: Target) -> list[str]:
    """Defines, include paths, optimisation and debug info (all languages)."""
    flags = cpu_flags(target)
    if target.optimization:
        flags.append(target.optimization)
    if target.debug_info:
        flags.append("-g3")
    for d in target.defines:
        d = d.strip()
        if d:
            flags.append(f"-D{d}")
    for inc in target.include_paths:
        if inc.strip():
            flags.append(f"-I{project.abspath(inc.strip())}")
    return flags


def object_path(project: Project, target: Target, rel_source: str) -> str:
    """Where the object file for a source goes: ``<out>/obj/<path>.o``.

    ``../`` segments become ``__`` so objects never escape the build folder,
    and the full file name is kept (``main.c.o``) so ``main.c`` and ``main.s``
    cannot collide.
    """
    rel = rel_source.replace("\\", "/")
    if os.path.isabs(rel):
        rel = "_abs/" + rel.lstrip("/").replace(":", "")
    parts = ["__" if p == ".." else p for p in rel.split("/") if p not in ("", ".")]
    return os.path.join(project.output_dir(target), "obj", *parts) + ".o"


def compile_command(project: Project, target: Target, tc: Toolchain, rel_source: str) -> list[str]:
    """Full argv to compile/assemble one source into its object file."""
    src = project.abspath(rel_source)
    obj = object_path(project, target, rel_source)
    kind = file_kind(rel_source)
    flags = common_compile_flags(project, target)
    if kind == "c":
        compiler = tc.gcc or f"{tc.prefix}gcc"
        flags += [f"-std={target.c_standard}"] if target.c_standard else []
        flags += target.c_flags
    elif kind == "cxx":
        compiler = tc.gxx or f"{tc.prefix}g++"
        flags += [f"-std={target.cxx_standard}"] if target.cxx_standard else []
        flags += target.c_flags + target.cxx_flags
    elif kind == "asm":
        compiler = tc.gcc or f"{tc.prefix}gcc"
        if rel_source.endswith((".S", ".sx")):
            flags += ["-x", "assembler-with-cpp"]
        flags += target.asm_flags
    else:
        raise ValueError(f"{rel_source}: not a compilable file")
    dep = obj[:-2] + ".d"
    return [compiler, "-c", *flags, "-MMD", "-MP", "-MF", dep, "-o", obj, src]


def link_command(project: Project, target: Target, tc: Toolchain, objects: list[str]) -> list[str]:
    """argv for linking all objects into the ``.elf`` (and a ``.map`` file)."""
    sources = project.source_files(target)
    use_cxx = any(file_kind(f) == "cxx" for f in sources)
    linker = (tc.gxx if use_cxx else tc.gcc) or f"{tc.prefix}{'g++' if use_cxx else 'gcc'}"
    base = project.output_base(target)
    argv = [linker, *cpu_flags(target)]
    if target.linker_script:
        argv.append(f"-T{project.abspath(target.linker_script)}")
    if target.use_nano_specs:
        argv.append("--specs=nano.specs")
    if target.use_nosys_specs:
        argv.append("--specs=nosys.specs")
    argv += target.ld_flags
    argv += [f"-Wl,-Map={base}.map", "-Wl,--print-memory-usage"]
    argv += objects
    libs = []
    for lib in target.libraries:
        lib = lib.strip()
        if not lib:
            continue
        if lib.endswith(".a") or "/" in lib:
            libs.append(project.abspath(lib))
        else:
            libs.append(f"-l{lib[3:] if lib.startswith('lib') else lib}")
    argv += ["-Wl,--start-group", *libs, "-lc", "-lm", "-Wl,--end-group", "-o", base + ".elf"]
    return argv


# ---------------------------------------------------------------------- plan
@dataclass
class BuildStep:
    kind: str                 # compile | link | hex | bin | size
    argv: list[str]
    description: str
    output: str = ""
    source: str = ""
    cmd_hash: str = ""

    @property
    def command_line(self) -> str:
        return shlex.join(self.argv)


@dataclass
class BuildPlan:
    project: Project
    target: Target
    steps: list[BuildStep] = field(default_factory=list)
    up_to_date: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    state: dict[str, str] = field(default_factory=dict)

    @property
    def state_path(self) -> str:
        return os.path.join(self.project.output_dir(self.target), STATE_FILE)

    def save_state(self) -> None:
        os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
        with open(self.state_path, "w", encoding="utf-8") as fh:
            json.dump(self.state, fh, indent=0, sort_keys=True)

    @property
    def nothing_to_do(self) -> bool:
        return not any(s.kind in ("compile", "link", "hex", "bin") for s in self.steps)


def _hash(argv: list[str]) -> str:
    return hashlib.sha1("\0".join(argv).encode("utf-8")).hexdigest()


def _mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return -1.0


def read_depfile(path: str) -> list[str]:
    """Return every prerequisite listed in a GCC ``-MMD`` dependency file."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return []
    text = text.replace("\\\n", " ")
    deps: list[str] = []
    for line in text.splitlines():
        if ":" not in line:
            continue
        # split only on the first ': ' that is not a drive letter
        _, _, rest = line.partition(": ")
        if not rest and line.rstrip().endswith(":"):
            continue
        tokens = rest.replace("\\ ", "\0").split()
        deps.extend(t.replace("\0", " ") for t in tokens)
    return list(dict.fromkeys(deps))


def _object_is_stale(obj: str, src: str, cmd_hash: str, state: dict[str, str]) -> bool:
    t_obj = _mtime(obj)
    if t_obj < 0 or state.get(obj) != cmd_hash or _mtime(src) > t_obj:
        return True
    for dep in read_depfile(obj[:-2] + ".d"):
        t = _mtime(dep)
        if t < 0 or t > t_obj:
            return True
    return False


def load_state(project: Project, target: Target) -> dict[str, str]:
    path = os.path.join(project.output_dir(target), STATE_FILE)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def plan_build(project: Project, tc: Toolchain, target_name: str | None = None,
               rebuild: bool = False) -> BuildPlan:
    """Work out which steps a (re)build of ``target_name`` needs."""
    target = project.target(target_name)
    plan = BuildPlan(project, target, state={} if rebuild else load_state(project, target))
    sources = project.source_files(target)
    compilable = [f for f in sources if file_kind(f) in ("c", "cxx", "asm")]
    prebuilt = [project.abspath(f) for f in sources if file_kind(f) in ("object", "library")]
    if not compilable:
        plan.errors.append("The target has no C, C++ or assembler files to build.")
    if target.linker_script and not os.path.isfile(project.abspath(target.linker_script)):
        plan.errors.append(f"Linker script not found: {target.linker_script}")
    for f in compilable:
        if not os.path.isfile(project.abspath(f)):
            plan.errors.append(f"Source file not found: {f}")

    objects: list[str] = []
    for f in compilable:
        argv = compile_command(project, target, tc, f)
        obj = object_path(project, target, f)
        objects.append(obj)
        h = _hash(argv)
        if rebuild or _object_is_stale(obj, project.abspath(f), h, plan.state):
            plan.steps.append(BuildStep("compile", argv, f"Compiling {f}", obj, project.abspath(f), h))
        else:
            plan.up_to_date.append(f)

    base = project.output_base(target)
    elf = base + ".elf"
    link_argv = link_command(project, target, tc, objects + prebuilt)
    link_hash = _hash(link_argv)
    t_elf = _mtime(elf)
    inputs = objects + prebuilt + ([project.abspath(target.linker_script)] if target.linker_script else [])
    need_link = (rebuild or any(s.kind == "compile" for s in plan.steps) or t_elf < 0
                 or plan.state.get(elf) != link_hash or any(_mtime(i) > t_elf for i in inputs))
    if need_link:
        plan.steps.append(BuildStep("link", link_argv, f"Linking {os.path.basename(elf)}", elf, "", link_hash))
    objcopy = tc.objcopy or f"{tc.prefix}objcopy"
    for kind, ext, fmt in (("hex", ".hex", "ihex"), ("bin", ".bin", "binary")):
        if not getattr(target, f"make_{kind}"):
            continue
        out = base + ext
        if need_link or _mtime(out) < _mtime(elf) or _mtime(out) < 0:
            plan.steps.append(BuildStep(kind, [objcopy, "-O", fmt, elf, out],
                                        f"Creating {os.path.basename(out)}", out))
    size_tool = tc.size or (shutil.which(f"{tc.prefix}size") or "")
    if size_tool:
        plan.steps.append(BuildStep("size", [size_tool, "--format=berkeley", elf], "Program size", ""))
    return plan


def clean(project: Project, target_name: str | None = None) -> list[str]:
    """Remove only recorded generated files, refusing unsafe/unowned output paths."""
    target = project.target(target_name)
    output = _managed_output(project, target)
    if not output.exists():
        return []
    if not (output / ARTIFACT_FILE).exists():
        if not any(output.iterdir()):
            return []
        raise CleanupError(f"Cannot clean unmanaged output {output}. "
                           "Build once to register generated artifacts; preserve existing files.")
    record = _artifact_record(project, target, output)
    if not record["files"]:
        return []
    paths = [_artifact_path(output, relative) for relative in record["files"]]
    parents = set()
    for path in paths:
        confined_path(output, path)
        if path.exists():
            if not path.is_file():
                raise CleanupError(f"Cannot clean artifact that is not a file: {path}")
    for path in paths:
        if path.exists():
            path.unlink()
        parents.update(parent for parent in path.parents if parent.is_relative_to(output) and parent != output)
    for parent in sorted(parents, key=lambda path: len(path.parts), reverse=True):
        if parent.exists() and not any(parent.iterdir()):
            parent.rmdir()
    if set(output.iterdir()) == {output / ARTIFACT_FILE}:
        (output / ARTIFACT_FILE).unlink()
        output.rmdir()
    else:
        record["files"] = []
        _write_record(output, record)
    return [str(output)]


# ----------------------------------------------------------------------- run
@dataclass
class BuildResult:
    success: bool
    diagnostics: list[Diagnostic] = field(default_factory=list)
    size: SizeInfo | None = None
    elapsed: float = 0.0
    cancelled: bool = False
    steps_run: int = 0

    @property
    def errors(self) -> int:
        return sum(1 for d in self.diagnostics if d.severity == "error")

    @property
    def warnings(self) -> int:
        return sum(1 for d in self.diagnostics if d.severity == "warning")


class CancelToken:
    """Lets another thread stop a running build (kills running tools)."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._procs: set[subprocess.Popen] = set()
        self._lock = threading.Lock()

    def cancel(self) -> None:
        self._event.set()
        with self._lock:
            for p in list(self._procs):
                try:
                    p.kill()
                except OSError:
                    pass

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def _track(self, p: subprocess.Popen, add: bool) -> None:
        with self._lock:
            (self._procs.add if add else self._procs.discard)(p)


#: ``emit(kind, text)`` - kind is "cmd", "out", "info", "error" or "ok".
Emit = Callable[[str, str], None]


def _run_step(step: BuildStep, cwd: str, token: CancelToken) -> tuple[int, str]:
    if step.output:
        os.makedirs(os.path.dirname(step.output), exist_ok=True)
    try:
        p = subprocess.Popen(step.argv, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, errors="replace")
    except OSError as exc:
        return 127, f"cannot run {step.argv[0]}: {exc.strerror or exc}\n"
    token._track(p, True)
    try:
        out, _ = p.communicate()
    finally:
        token._track(p, False)
    return p.returncode, out or ""


def run_plan(plan: BuildPlan, emit: Emit, jobs: int = 0, verbose: bool = False,
             token: CancelToken | None = None) -> BuildResult:
    """Execute a plan, streaming output through ``emit``."""
    token = token or CancelToken()
    started = time.monotonic()
    result = BuildResult(success=False)
    cwd = plan.project.directory
    proj, tgt = plan.project, plan.target
    emit("info", f"Building target '{tgt.name}' of project '{proj.name}' for {tgt.device or tgt.cpu}")
    if plan.errors:
        for e in plan.errors:
            emit("error", e)
            result.diagnostics.append(Diagnostic("error", e))
        return result
    try:
        root = Path(plan.project.directory).resolve(strict=True)
        if Path(plan.project.output_dir(plan.target)).absolute().is_relative_to(root):
            _record_artifacts(plan)
        else:
            emit("info", "External build output is user-managed; Clean/Rebuild will refuse to delete it.")
    except (ValueError, OSError) as exc:
        result.diagnostics.append(Diagnostic("error", str(exc)))
        emit("error", str(exc))
        return result
    if plan.up_to_date:
        emit("info", f"{len(plan.up_to_date)} file(s) up to date")

    def handle_output(step: BuildStep, code: int, out: str) -> bool:
        for line in out.splitlines():
            emit("out", line)
            d = parse_line(line, cwd)
            if d:
                result.diagnostics.append(d)
        if code != 0:
            emit("error", f"{step.description} failed (exit code {code})")
            if not any(d.severity == "error" for d in result.diagnostics):
                result.diagnostics.append(Diagnostic("error", f"{step.description} failed", step.source))
            return False
        if step.cmd_hash and step.output:
            plan.state[step.output] = step.cmd_hash
        result.steps_run += 1
        return True

    compiles = [s for s in plan.steps if s.kind == "compile"]
    others = [s for s in plan.steps if s.kind != "compile"]
    ok = True
    jobs = jobs or (os.cpu_count() or 2)
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        futures = []
        for s in compiles:
            futures.append((s, pool.submit(_run_step, s, cwd, token)))
        for s, fut in futures:
            if token.cancelled:
                break
            emit("cmd", s.command_line if verbose else s.description)
            code, out = fut.result()
            ok = handle_output(s, code, out) and ok
    plan.save_state()
    if token.cancelled:
        emit("error", "Build cancelled")
        result.cancelled = True
        result.elapsed = time.monotonic() - started
        return result
    if ok:
        for s in others:
            if token.cancelled:
                result.cancelled = True
                break
            emit("cmd", s.command_line if verbose else s.description)
            code, out = _run_step(s, cwd, token)
            if s.kind == "size":
                for line in out.splitlines():
                    emit("out", line)
                result.size = parse_size(out)
                continue
            if not handle_output(s, code, out):
                ok = False
                break
        plan.save_state()
    result.success = ok and not result.cancelled and result.errors == 0
    result.elapsed = time.monotonic() - started
    if result.size:
        dev = get_device(tgt.device)
        emit("info", result.size.describe(dev.flash.size if dev else 0, dev.ram.size if dev else 0))
    summary = (f"{'Build finished' if result.success else 'Build FAILED'}: "
               f"{result.errors} error(s), {result.warnings} warning(s), {result.elapsed:.1f} s")
    emit("ok" if result.success else "error", summary)
    return result


def build(project: Project, tc: Toolchain, emit: Emit, target_name: str | None = None,
          rebuild: bool = False, jobs: int = 0, verbose: bool = False,
          token: CancelToken | None = None) -> BuildResult:
    """Plan + run in one call (convenience for the CLI)."""
    if rebuild:
        try:
            clean(project, target_name)
        except (ValueError, OSError) as exc:
            emit("error", str(exc))
            return BuildResult(False, diagnostics=[Diagnostic("error", str(exc))])
    plan = plan_build(project, tc, target_name, rebuild=rebuild)
    if plan.nothing_to_do and not plan.errors:
        emit("info", "Everything is up to date.")
    return run_plan(plan, emit, jobs=jobs, verbose=verbose, token=token)


# ------------------------------------------------------------------ Makefile
def generate_makefile(project: Project, tc: Toolchain, target_name: str | None = None) -> str:
    """Return the text of a GNU Makefile equivalent to the ForgeM build.

    Paths are written relative to the project folder so the Makefile can be
    committed alongside the project.
    """
    target = project.target(target_name)
    rel = lambda p: os.path.relpath(p, project.directory).replace(os.sep, "/")  # noqa: E731

    def relflags(flags: list[str]) -> list[str]:
        out = []
        for f in flags:
            if f.startswith("-I") and os.path.isabs(f[2:]):
                out.append("-I" + rel(f[2:]))
            elif f.startswith("-T") and os.path.isabs(f[2:]):
                out.append("-T" + rel(f[2:]))
            elif f.startswith("-Wl,-Map="):
                out.append("-Wl,-Map=$(OUT)/$(NAME).map")
            elif os.path.isabs(f) and f.endswith(".a"):
                out.append(rel(f))
            else:
                out.append(f)
        return out

    q = lambda items: " ".join(shlex.quote(i) for i in items)  # noqa: E731
    sources = [f for f in project.source_files(target) if file_kind(f) in ("c", "cxx", "asm")]
    prebuilt = [f for f in project.source_files(target) if file_kind(f) in ("object", "library")]
    common = relflags(common_compile_flags(project, target))
    lines = [
        f"# Makefile for target '{target.name}' of ForgeM project '{project.name}'.",
        "# Generated by ForgeM - regenerate it after changing project options.",
        "",
        f"PREFIX   ?= {tc.prefix}",
        "CC       := $(PREFIX)gcc",
        "CXX      := $(PREFIX)g++",
        "OBJCOPY  := $(PREFIX)objcopy",
        "SIZE     := $(PREFIX)size",
        "PYTHON   ?= python3",
        "",
        f"OUT      := {rel(project.output_dir(target))}",
        f"NAME     := {os.path.basename(project.output_base(target))}",
        f"COMMON   := {q(common)}",
        f"CFLAGS   := {q(([f'-std={target.c_standard}'] if target.c_standard else []) + target.c_flags)}",
        f"CXXFLAGS := {q(([f'-std={target.cxx_standard}'] if target.cxx_standard else []) + target.c_flags + target.cxx_flags)}",
        f"ASFLAGS  := {q(target.asm_flags)}",
    ]
    objs = []
    rules = []
    for f in sources:
        obj = rel(object_path(project, target, f))
        objs.append(obj)
        kind = file_kind(f)
        if kind == "c":
            recipe = "$(CC) -c $(COMMON) $(CFLAGS)"
        elif kind == "cxx":
            recipe = "$(CXX) -c $(COMMON) $(CXXFLAGS)"
        else:
            recipe = "$(CC) -c $(COMMON) " + ("-x assembler-with-cpp " if f.endswith((".S", ".sx")) else "") + "$(ASFLAGS)"
        rules += [f"{obj}: {f}", "\t@mkdir -p $(dir $@)", "\t@echo CC $<",
                  f"\t@{recipe} -MMD -MP -MF $(@:.o=.d) -o $@ $<", ""]
    link = relflags(link_command(project, target, tc, ["$(OBJS)"] + [rel(project.abspath(p)) for p in prebuilt]))
    link_flags = [a for a in link[1:] if not a.startswith("-o") and a != "-o" and not a.endswith(".elf")]
    use_cxx = any(file_kind(f) == "cxx" for f in sources)
    lines += [
        f"LDFLAGS   = {' '.join(shlex.quote(a) if a != '$(OBJS)' else a for a in link_flags)}",
        "",
        "OBJS := \\\n    " + " \\\n    ".join(objs),
        "",
        ".PHONY: all clean",
        "all: $(OUT)/$(NAME).elf" + (" $(OUT)/$(NAME).hex" if target.make_hex else "")
        + (" $(OUT)/$(NAME).bin" if target.make_bin else ""),
        "\t$(SIZE) $(OUT)/$(NAME).elf",
        "",
        f"$(OUT)/$(NAME).elf: $(OBJS){' ' + rel(project.abspath(target.linker_script)) if target.linker_script else ''}",
        f"\t$({'CXX' if use_cxx else 'CC'}) $(LDFLAGS) -o $@",
        "",
        "$(OUT)/$(NAME).hex: $(OUT)/$(NAME).elf",
        "\t$(OBJCOPY) -O ihex $< $@",
        "",
        "$(OUT)/$(NAME).bin: $(OUT)/$(NAME).elf",
        "\t$(OBJCOPY) -O binary $< $@",
        "",
        *rules,
        "clean:",
        f"\t$(PYTHON) -m forgem build {shlex.quote(rel(project.path))} "
        f"--target {shlex.quote(target.name)} --clean",
        "",
        "-include $(OBJS:.o=.d)",
        "",
    ]
    return "\n".join(lines)
