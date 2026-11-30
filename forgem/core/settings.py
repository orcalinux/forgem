"""Per-user application settings, stored as JSON.

Location: ``$FORGEM_CONFIG_DIR`` if set (used by the tests), otherwise
``$XDG_CONFIG_HOME/forgem`` (usually ``~/.config/forgem``).  The folder also
holds installed CMSIS packs (``packs/``) and user-added devices
(``devices/*.json``).
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields


def default_config_dir(platform: str | None = None, env: dict | None = None) -> str:
    """The platform's usual place for application settings.

    * Windows: ``%APPDATA%\\ForgeM``
    * macOS: ``~/Library/Application Support/ForgeM``
    * Linux and other Unix: ``$XDG_CONFIG_HOME/forgem`` (``~/.config/forgem``)
    """
    import sys
    plat = platform or sys.platform
    env = os.environ if env is None else env
    home = os.path.expanduser("~")
    if plat.startswith("win"):
        root = env.get("APPDATA") or os.path.join(home, "AppData", "Roaming")
        return os.path.join(root, "ForgeM")
    if plat == "darwin":
        return os.path.join(home, "Library", "Application Support", "ForgeM")
    xdg = env.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
    return os.path.join(xdg, "forgem")


def config_dir() -> str:
    """Folder for ForgeM's settings, packs and user devices (created on demand).

    ``FORGEM_CONFIG_DIR`` overrides the platform default on every system."""
    base = os.environ.get("FORGEM_CONFIG_DIR") or default_config_dir()
    os.makedirs(base, exist_ok=True)
    return base


@dataclass
class Settings:
    """Everything the user can change in *Tools > Settings*."""

    #: Folder with arm-none-eabi-* tools ("" = search PATH and common places).
    toolchain_dir: str = ""
    #: Tool name prefix (normally ``arm-none-eabi-``).
    toolchain_prefix: str = "arm-none-eabi-"
    #: Explicit GDB executable ("" = auto: <prefix>gdb, then gdb-multiarch).
    gdb_path: str = ""
    openocd_path: str = ""
    pyocd_path: str = ""
    #: QEMU for Arm (``qemu-system-arm``) used by the simulator ("" = auto).
    qemu_path: str = ""
    #: Renode (whole-chip simulator with peripherals) ("" = auto).
    renode_path: str = ""
    #: Extra OpenOCD script search folder (passed with ``-s``).
    openocd_scripts_dir: str = ""
    #: ``"system"`` (follow the desktop), ``"dark"`` or ``"light"``.
    theme: str = "dark"
    #: Size of the whole interface in percent (applied when ForgeM starts).
    ui_scale: int = 100
    #: Main window size/position and panel layout (Qt's saveGeometry/saveState, base64).
    window_geometry: str = ""
    window_state: str = ""
    editor_font_family: str = "Monospace"
    editor_font_size: int = 11
    #: Temporary editor zoom as a percentage of the configured font size.
    editor_zoom: int = 100
    #: Wrap long lines at the editor width (View > Word Wrap).
    editor_word_wrap: bool = False
    #: Show spaces and tabs as faint marks (View > Show Whitespace).
    editor_show_whitespace: bool = False
    tab_width: int = 4
    #: Save open editors automatically before building.
    save_before_build: bool = True
    #: Number of parallel compile jobs (0 = number of CPUs).
    parallel_jobs: int = 0
    recent_projects: list[str] = field(default_factory=list)
    shortcuts: dict[str, str] = field(default_factory=dict)
    #: Public CMSIS-Pack index used by the pack manager.
    pack_index_url: str = "https://www.keil.com/pack/index.pidx"

    # ------------------------------------------------------------------ I/O
    @staticmethod
    def file_path() -> str:
        return os.path.join(config_dir(), "settings.json")

    @classmethod
    def load(cls) -> "Settings":
        try:
            with open(cls.file_path(), "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError):
            return cls()
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in names})

    def save(self) -> None:
        with open(self.file_path(), "w", encoding="utf-8") as fh:
            json.dump(asdict(self), fh, indent=2)

    def add_recent(self, path: str, limit: int = 10) -> None:
        path = os.path.abspath(path)
        self.recent_projects = [path] + [p for p in self.recent_projects if p != path]
        del self.recent_projects[limit:]
