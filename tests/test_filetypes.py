"""Built-in file and folder icon theme classification and rendering."""

from __future__ import annotations

import hashlib
import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from forgem.ui import filetypes, themes  # noqa: E402


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    themes.apply_theme(application, "dark")
    return application


@pytest.mark.parametrize("path,expected", [
    ("src/main.c", "file_c"),
    ("src/main.C", "file_c"),
    ("src/engine.cpp", "file_cpp"),
    ("src/engine.cxx", "file_cpp"),
    ("include/board.h", "file_header"),
    ("include/api.hpp", "file_cpp_header"),
    ("startup/startup_stm32f103.s", "file_startup"),
    ("startup/startup_stm32f103.S", "file_startup"),
    ("src/boot.S", "file_asm"),
    ("src/tool.py", "file_python"),
    ("ld/STM32F103.ld", "file_ld"),
    ("ld/application.ld.in", "file_ld"),
    ("out/app.elf", "file_elf"),
    ("out/app.axf", "file_elf"),
    ("out/app.hex", "file_hex"),
    ("out/app.bin", "file_bin"),
    ("out/app.srec", "file_srec"),
    ("obj/main.o", "file_object"),
    ("lib/libdsp.a", "file_library"),
    ("out/app.map", "file_map"),
    ("out/app.lst", "file_list"),
    ("device/STM32F103.svd", "file_svd"),
    ("packs/Vendor.pack", "file_pack"),
    ("packs/Vendor.pdsc", "file_pdsc"),
    ("demo.uvprojx", "file_keil"),
    ("blinky.forgem", "file_forgem"),
    ("FreeRTOSConfig.h", "file_rtos"),
    ("system_stm32f4xx.c", "file_system"),
    ("CMakeLists.txt", "file_cmake"),
    ("Makefile", "file_make"),
    ("openocd.cfg", "file_openocd"),
    ("probe.gdb", "file_gdb"),
    ("settings.toml", "file_toml"),
    ("data.yaml", "file_yaml"),
    ("device.xml", "file_xml"),
    ("docs/README.md", "file_markdown"),
    ("LICENSE", "file_text"),
    ("run.sh", "file_shell"),
    (".gitignore", "file_git"),
    ("build/output.log", "file_log"),
    ("data/samples.csv", "file_csv"),
    ("assets/board.png", "file_image"),
    ("docs/manual.pdf", "file_pdf"),
    ("release/source.tar.gz", "file_archive"),
    ("data/unknown.zzz", "file_unknown"),
])
def test_file_type_registry(path, expected):
    assert filetypes.icon_name(path) == expected


def test_ordinary_c_file_is_not_magic_rtos_or_startup():
    assert filetypes.classify("freertos/tasks.c").icon == "file_c"
    assert filetypes.classify("build/generated/main.c").icon == "file_c"
    assert filetypes.classify("startup_notes.c").icon == "file_c"


def test_folder_roles_and_open_variants():
    assert filetypes.folder_type("src")[0] == "folder_src"
    assert filetypes.folder_type("Inc")[0] == "folder_include"
    assert filetypes.folder_type("FreeRTOS")[0] == "folder_rtos"
    assert filetypes.folder_type("Build")[0] == "folder_build"
    assert filetypes.folder_type("Third Party")[0] == "folder_library"
    assert filetypes.folder_type("Unknown")[0] == "folder_generic"


def _hash(icon):
    image = icon.pixmap(QSize(18, 18)).toImage()
    assert not image.isNull()
    return hashlib.sha256(bytes(image.bits())).hexdigest()


def test_file_icons_render_at_the_production_size(app):
    for path in ("src/main.c", "include/board.h", "ld/app.ld", "out/app.elf",
                 "FreeRTOSConfig.h", "README.md", "unknown.zzz"):
        icon = filetypes.file_icon(path)
        assert not icon.isNull()
        assert not icon.pixmap(QSize(18, 18)).isNull()


def test_file_type_icons_have_distinct_rendered_silhouettes(app):
    icons = [filetypes.file_icon(name) for name in
             ("main.c", "main.cpp", "board.h", "app.ld", "app.elf", "app.hex",
              "app.bin", "app.map", "app.svd", "app.json", "app.md")]
    hashes = {_hash(icon) for icon in icons}
    assert len(hashes) == len(icons)


def test_folder_icons_have_closed_and_open_rendering(app):
    closed = filetypes.folder_icon("src", False)
    opened = filetypes.folder_icon("src", True)
    assert _hash(closed) != _hash(opened)
