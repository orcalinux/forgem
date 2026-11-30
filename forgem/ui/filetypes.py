"""ForgeM's built-in file and folder icon registry.

Classification is deliberately centralized and deterministic: exact filenames
and compound suffixes are checked before ordinary extensions, with project
roles (startup, RTOS, linker, generated artifacts) taking precedence only when
the evidence is reliable.  The icon painters live in :mod:`forgem.ui.icons`;
this module owns the data and the rules that choose them.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import PurePosixPath


@dataclass(frozen=True)
class FileType:
    identifier: str
    label: str
    icon: str


def _ft(identifier: str, label: str, icon: str) -> FileType:
    return FileType(identifier, label, icon)


C = _ft("c", "C source", "file_c")
CPP = _ft("cpp", "C++ source", "file_cpp")
HEADER = _ft("header", "C header", "file_header")
CPP_HEADER = _ft("cpp_header", "C++ header", "file_cpp_header")
ASM = _ft("asm", "Assembly source", "file_asm")
PYTHON = _ft("python", "Python source", "file_python")
LINKER = _ft("linker", "Linker script", "file_ld")
ELF = _ft("elf", "ELF executable", "file_elf")
HEX = _ft("hex", "Intel HEX image", "file_hex")
BIN = _ft("bin", "Binary image", "file_bin")
SREC = _ft("srec", "Motorola S-record", "file_srec")
OBJECT = _ft("object", "Object file", "file_object")
LIBRARY = _ft("library", "Static library", "file_library")
MAP = _ft("map", "Linker map", "file_map")
LIST = _ft("list", "Build listing", "file_list")
SVD = _ft("svd", "CMSIS-SVD device description", "file_svd")
PACK = _ft("pack", "CMSIS-Pack", "file_pack")
PDSC = _ft("pdsc", "CMSIS-Pack description", "file_pdsc")
KEIL = _ft("keil", "Keil project", "file_keil")
FORGEM = _ft("forgem", "ForgeM project", "file_forgem")
RTOS = _ft("rtos", "FreeRTOS configuration", "file_rtos")
STARTUP = _ft("startup", "Startup code", "file_startup")
SYSTEM = _ft("system", "System initialisation", "file_system")
CMAKE = _ft("cmake", "CMake build file", "file_cmake")
MAKE = _ft("make", "Make build file", "file_make")
OPENOCD = _ft("openocd", "OpenOCD configuration", "file_openocd")
GDB = _ft("gdb", "GDB script", "file_gdb")
CONFIG = _ft("config", "Configuration", "file_config")
JSON = _ft("json", "JSON data", "file_json")
YAML = _ft("yaml", "YAML data", "file_yaml")
TOML = _ft("toml", "TOML data", "file_toml")
XML = _ft("xml", "XML data", "file_xml")
MARKDOWN = _ft("markdown", "Markdown document", "file_markdown")
TEXT = _ft("text", "Text document", "file_text")
SHELL = _ft("shell", "Shell script", "file_shell")
GIT = _ft("git", "Git metadata", "file_git")
LOG = _ft("log", "Log file", "file_log")
CSV = _ft("csv", "Delimited data", "file_csv")
IMAGE = _ft("image", "Image", "file_image")
PDF = _ft("pdf", "PDF document", "file_pdf")
ARCHIVE = _ft("archive", "Archive", "file_archive")
UNKNOWN = _ft("unknown", "File", "file_unknown")


EXTENSIONS: dict[str, FileType] = {}


def _register(types: FileType, *extensions: str) -> None:
    for extension in extensions:
        EXTENSIONS[extension.lower()] = types


_register(C, ".c")
_register(CPP, ".cpp", ".cc", ".cxx", ".c++")
_register(HEADER, ".h", ".inc")
_register(CPP_HEADER, ".hpp", ".hh", ".hxx")
_register(ASM, ".s", ".asm")
_register(PYTHON, ".py", ".pyw")
_register(LINKER, ".ld", ".lds", ".sct", ".icf")
_register(ELF, ".elf", ".axf", ".out")
_register(HEX, ".hex", ".ihex")
_register(BIN, ".bin", ".img")
_register(SREC, ".srec", ".s19", ".s28", ".s37", ".mot")
_register(OBJECT, ".o", ".obj")
_register(LIBRARY, ".a", ".lib")
_register(MAP, ".map")
_register(LIST, ".lst", ".dis", ".su")
_register(SVD, ".svd")
_register(PACK, ".pack")
_register(PDSC, ".pdsc")
_register(KEIL, ".uvprojx", ".uvproj", ".uvoptx", ".uvopt")
_register(FORGEM, ".forgem")
_register(CMAKE, ".cmake")
_register(MAKE, ".mk", ".mak")
_register(GDB, ".gdb")
_register(OPENOCD, ".cfg")
_register(CONFIG, ".ini", ".conf", ".properties", ".ioc", ".lock")
_register(JSON, ".json", ".jsonc")
_register(YAML, ".yaml", ".yml")
_register(TOML, ".toml")
_register(XML, ".xml", ".xsd")
_register(MARKDOWN, ".md", ".markdown", ".mdown", ".rst")
_register(TEXT, ".txt", ".text")
_register(SHELL, ".sh", ".bash", ".zsh", ".fish", ".ps1", ".bat", ".cmd")
_register(LOG, ".log")
_register(CSV, ".csv", ".tsv")
_register(IMAGE, ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg", ".ico", ".tif", ".tiff")
_register(PDF, ".pdf")
_register(ARCHIVE, ".zip", ".7z", ".rar", ".gz", ".bz2", ".xz", ".tar", ".tgz")


EXACT_NAMES: dict[str, FileType] = {
    "freertosconfig.h": RTOS,
    "cmakelists.txt": CMAKE,
    "makefile": MAKE,
    "gnumakefile": MAKE,
    "openocd.cfg": OPENOCD,
    ".gdbinit": GDB,
    ".gitignore": GIT,
    ".gitattributes": GIT,
    ".gitmodules": GIT,
    "license": TEXT,
    "licence": TEXT,
    "copying": TEXT,
    "readme": MARKDOWN,
    "changelog": MARKDOWN,
}


COMPOUND_SUFFIXES: tuple[tuple[str, FileType], ...] = (
    (".ld.in", LINKER),
    (".tar.gz", ARCHIVE),
    (".tar.bz2", ARCHIVE),
    (".tar.xz", ARCHIVE),
)


def classify(path: str) -> FileType:
    """Choose the file type represented by *path*.

    The function never touches the filesystem, so it is safe for unsaved paths,
    search results and synthetic test data.  A reliable special role wins over
    the extension; an unfamiliar compound suffix falls back to its final
    extension.
    """
    normalized = str(path).replace("\\", "/")
    name = PurePosixPath(normalized).name
    lower = name.casefold()
    if lower in EXACT_NAMES:
        return EXACT_NAMES[lower]
    if lower.startswith("freertosconfig.") and lower.endswith(".h"):
        return RTOS
    if lower.startswith("readme.") or lower.startswith("changelog."):
        return MARKDOWN
    if lower.startswith("license.") or lower.startswith("licence.") or lower.startswith("copying."):
        return TEXT
    vendor_marks = ("stm32", "nrf", "sam", "gd32", "lpc", "kinetis", "efm32", "msp", "tm4c", "xmc", "imx")
    if (lower.startswith("startup") and lower.endswith((".c", ".s", ".asm"))
            and (any(mark in lower for mark in vendor_marks)
                 or lower in {"startup.c", "startup.s", "startup.asm", "startup_crt0.c"})):
        return STARTUP
    if (lower.startswith(("system_", "system-")) and lower.endswith((".c", ".s"))
            and any(mark in lower for mark in vendor_marks)):
        return SYSTEM
    for suffix, file_type in COMPOUND_SUFFIXES:
        if lower.endswith(suffix):
            return file_type
    extension = PurePosixPath(lower).suffix
    if extension == ".s":
        # .S is assembly too; the case matters only to the compiler.
        return ASM
    return EXTENSIONS.get(extension, UNKNOWN)


FOLDER_TYPES: dict[str, tuple[str, str]] = {
    "src": ("folder_src", "Source"),
    "source": ("folder_src", "Source"),
    "sources": ("folder_src", "Source"),
    "app": ("folder_src", "Source"),
    "application": ("folder_src", "Source"),
    "inc": ("folder_include", "Headers"),
    "include": ("folder_include", "Headers"),
    "includes": ("folder_include", "Headers"),
    "headers": ("folder_include", "Headers"),
    "startup": ("folder_startup", "Startup"),
    "driver": ("folder_driver", "Drivers"),
    "drivers": ("folder_driver", "Drivers"),
    "bsp": ("folder_driver", "Board support"),
    "hal": ("folder_driver", "Hardware abstraction"),
    "freertos": ("folder_rtos", "FreeRTOS"),
    "rtos": ("folder_rtos", "RTOS"),
    "os": ("folder_rtos", "RTOS"),
    "middleware": ("folder_middleware", "Middleware"),
    "middlewares": ("folder_middleware", "Middleware"),
    "cmsis": ("folder_cmsis", "CMSIS"),
    "pack": ("folder_pack", "Device pack"),
    "packs": ("folder_pack", "Device packs"),
    "config": ("folder_config", "Configuration"),
    "configs": ("folder_config", "Configuration"),
    "conf": ("folder_config", "Configuration"),
    "settings": ("folder_config", "Configuration"),
    "doc": ("folder_docs", "Documentation"),
    "docs": ("folder_docs", "Documentation"),
    "documentation": ("folder_docs", "Documentation"),
    "test": ("folder_tests", "Tests"),
    "tests": ("folder_tests", "Tests"),
    "testing": ("folder_tests", "Tests"),
    "example": ("folder_examples", "Examples"),
    "examples": ("folder_examples", "Examples"),
    "samples": ("folder_examples", "Examples"),
    "build": ("folder_build", "Build output"),
    "out": ("folder_build", "Build output"),
    "obj": ("folder_build", "Build output"),
    "objects": ("folder_build", "Build output"),
    "generated": ("folder_build", "Generated output"),
    "lib": ("folder_library", "Libraries"),
    "libs": ("folder_library", "Libraries"),
    "library": ("folder_library", "Libraries"),
    "libraries": ("folder_library", "Libraries"),
    "vendor": ("folder_library", "Vendor code"),
    "third_party": ("folder_library", "Third-party code"),
    "third-party": ("folder_library", "Third-party code"),
    "external": ("folder_library", "External code"),
    "assets": ("folder_assets", "Assets"),
    "resources": ("folder_assets", "Resources"),
    "res": ("folder_assets", "Resources"),
}


def folder_type(name: str) -> tuple[str, str]:
    """Return ``(icon_name, readable_role)`` for a directory/group name."""
    value = str(name).strip().casefold().replace(" ", "_")
    return FOLDER_TYPES.get(value, ("folder_generic", "Folder"))


def icon_name(path: str) -> str:
    return classify(path).icon


def file_icon(path: str):
    from forgem.ui.icons import icon
    return icon(icon_name(path))


def folder_icon(name: str, expanded: bool = False):
    from forgem.ui.icons import icon
    icon_name_, _role = folder_type(name)
    if expanded:
        icon_name_ += "_open"
    return icon(icon_name_)


def tooltip(path: str) -> str:
    kind = classify(path)
    return f"{kind.label} · {os.path.basename(str(path))}"
