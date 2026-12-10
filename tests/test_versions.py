"""Version parsing, ordering and per-tool banners (real banners observed on Linux x86-64, 2026-12-09)."""

import pytest

from forgem.core.versions import extract, parse_version

BANNERS = {
    "arm-gcc": ("arm-none-eabi-gcc (15:14.2.rel1-1) 14.2.1 20241119\nCopyright (C) 2024 Free Software Foundation, Inc.",
                "14.2.1", "15:14.2.rel1-1", "20241119"),
    "gdb": ("GNU gdb (Debian 16.3-1) 16.3\nCopyright (C) 2024 Free Software Foundation, Inc.", "16.3", "Debian 16.3-1", ""),
    "openocd": ("Open On-Chip Debugger 0.12.0\nLicensed under GNU GPL v2", "0.12.0", "", ""),
    "pyocd": ("0.13.1\n", "0.13.1", "", ""),
    "renode": ("Renode v1.17.1\nbuild: 1.17.1+20261123gite91f8232b\nbuild type: Release\nruntime: .NET 10.0.15\n",
               "1.17.1", "", "1.17.1+20261123gite91f8232b"),
    "qemu": ("xPack QEMU emulator version 9.2.4\nCopyright (c) 2003-2024 Fabrice Bellard", "9.2.4", "xPack", ""),
    "arm-binutils": ("GNU objcopy (2.44-3+23+b1) 2.44\nCopyright (C) 2025", "2.44", "", ""),
    "make": ("GNU Make 4.4.1\nBuilt for x86_64-pc-linux-gnu", "4.4.1", "", ""),
}


@pytest.mark.parametrize("tool", sorted(BANNERS))
def test_real_banners_parse(tool):
    banner, version, vendor, build = BANNERS[tool]
    info = extract(tool, banner)
    assert str(info.version) == version and info.vendor == vendor and info.build == build


def test_vendor_banners_keep_the_vendor_and_the_upstream_version():
    gcc = extract("arm-gcc", "arm-none-eabi-gcc (Arm GNU Toolchain 14.2.Rel1 (Build arm-14.52)) 14.2.1 20241119")
    assert str(gcc.version) == "14.2.1" and gcc.vendor.startswith("Arm GNU Toolchain 14.2.Rel1")
    qemu = extract("qemu", "QEMU emulator version 8.2.2 (Debian 1:8.2.2+ds-0ubuntu1)")
    assert str(qemu.version) == "8.2.2" and qemu.vendor.startswith("Debian")
    assert str(extract("gdb", "GNU gdb 12.1").version) == "12.1"
    renode = extract("renode", BANNERS["renode"][0])
    assert renode.notes == ("runtime .NET 10.0.15",)


@pytest.mark.parametrize("tool,text", [
    ("gdb", ""), ("gdb", "garbage 12"), ("openocd", "OpenOCD something"), ("pyocd", "pyocd: error: unrecognized"),
    ("pyocd", "0.13.1\n0.13.2\n"), ("renode", "usage: renode [options]"), ("qemu", "qemu: not a version"),
    ("arm-gcc", "gcc: command not found"), ("nonexistent-tool", "1.2.3"), ("make", None),
])
def test_ambiguous_or_foreign_text_gives_no_version(tool, text):
    assert extract(tool, text).version is None


def test_release_numbers_compare_numerically_not_as_text():
    assert parse_version("9.2") < parse_version("10.0")
    assert parse_version("1.9.0") < parse_version("1.10.0")
    assert parse_version("2.0") == parse_version("2.0") and parse_version("2.0").key == parse_version("2.0.0").key
    assert "9.2" > "10.0", "plain strings would order these the wrong way round"


def test_prereleases_sort_before_the_release_and_in_order():
    order = ["1.0.0.dev1", "1.0.0a1", "1.0.0b2", "1.0.0rc1", "1.0.0rc2", "1.0.0", "1.0.1"]
    versions = [parse_version(text) for text in order]
    assert all(version is not None for version in versions)
    assert versions == sorted(versions, key=lambda v: v.key)
    assert parse_version("0.12.0-rc1") < parse_version("0.12.0")
    assert parse_version("0.12.0-rc1").prerelease and not parse_version("0.12.0").prerelease


def test_development_builds_are_flagged():
    assert parse_version("0.12.0+dev-00031-g1a2b3c").development
    assert parse_version("14.2.90.20240526-git").development
    assert not parse_version("14.2.1").development and not parse_version("v1.17.1").development


@pytest.mark.parametrize("text", ["", "abc", "v", ".1", "1..2", "x1.2", "1.2" + "9" * 200])
def test_unparsable_text_is_none(text):
    assert parse_version(text) is None
