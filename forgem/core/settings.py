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

#: Version of the settings file written by this ForgeM (bumped when a migration is needed).
SETTINGS_VERSION = 2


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
    #: Tab and indentation insert spaces (False: a tab character).
    editor_insert_spaces: bool = True
    #: Enter keeps the indentation of the line above (and indents after ``{``).
    editor_auto_indent: bool = True
    editor_highlight_current_line: bool = True
    editor_indent_guides: bool = True
    editor_match_brackets: bool = True
    #: A miniature of the file beside the scroll bar.
    editor_minimap: bool = True
    #: Text cursor width in pixels (1-4).
    editor_cursor_width: int = 2
    #: Hover a name for its declaration and documentation.
    editor_hover_info: bool = True
    #: Show suggestions while typing (Ctrl+Space always works).
    editor_auto_completion: bool = True
    #: Pause before automatic suggestions, in milliseconds.
    editor_completion_delay: int = 140
    #: ``"preserve"`` (keep each file's own), ``"lf"`` or ``"crlf"`` when saving.
    editor_line_endings: str = "preserve"
    editor_trim_trailing_whitespace: bool = False
    editor_final_newline: bool = False
    #: While halted, hovering a variable in the editor shows its current value.
    debug_hover_values: bool = True
    #: Open the most recent project when ForgeM starts without a project argument.
    reopen_last_project: bool = True
    #: Save open editors automatically before building.
    save_before_build: bool = True
    #: Number of parallel compile jobs (0 = number of CPUs).
    parallel_jobs: int = 0
    recent_projects: list[str] = field(default_factory=list)
    shortcuts: dict[str, str] = field(default_factory=dict)
    #: Workspace trust: project file path -> fingerprint of the findings the user accepted
    #: (see :mod:`forgem.core.trust`).  Kept here, never in the project.
    trusted_projects: dict[str, str] = field(default_factory=dict)
    #: Public CMSIS-Pack index used by the pack manager.
    pack_index_url: str = "https://www.keil.com/pack/index.pidx"
    #: Schema version of this file (see :data:`SETTINGS_VERSION` and :meth:`migrate`).
    settings_version: int = 0

    # ---------------------------------------------------------------- schema
    @classmethod
    def defaults(cls) -> "Settings":
        return cls(settings_version=SETTINGS_VERSION)

    @staticmethod
    def migrate(data: dict) -> dict:
        """Bring an older settings file up to :data:`SETTINGS_VERSION`.

        Version 0/1 files (ForgeM 0.4.0 and earlier) have no version field; their
        values are kept as they are and the new preferences take their defaults."""
        data = dict(data)
        version = data.get("settings_version", 0)
        if not isinstance(version, int) or version < 2:
            data["settings_version"] = 2
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Settings":
        """Settings from a (possibly old, hand-edited or damaged) dictionary.

        Unknown keys are ignored; a value of the wrong type falls back to the default
        for that key alone, so one bad entry never discards the rest."""
        base = cls.defaults()
        data = cls.migrate(data)
        values = {}
        for f in fields(cls):
            if f.name not in data:
                continue
            value, default = data[f.name], getattr(base, f.name)
            if isinstance(default, bool):
                ok = isinstance(value, bool)
            elif isinstance(default, int):
                ok = isinstance(value, int) and not isinstance(value, bool)
            else:
                ok = isinstance(value, type(default))
            if ok:
                values[f.name] = value
        result = cls(**{**{f.name: getattr(base, f.name) for f in fields(cls)}, **values})
        result.settings_version = SETTINGS_VERSION
        return result.validated()

    def validated(self) -> "Settings":
        """Clamp numeric preferences and reset impossible choices to their default."""
        d = Settings()
        self.ui_scale = min(200, max(75, self.ui_scale))
        self.editor_font_size = min(40, max(6, self.editor_font_size))
        self.editor_zoom = min(250, max(60, self.editor_zoom))
        self.tab_width = min(16, max(1, self.tab_width))
        self.editor_cursor_width = min(4, max(1, self.editor_cursor_width))
        self.editor_completion_delay = min(2000, max(0, self.editor_completion_delay))
        self.parallel_jobs = min(128, max(0, self.parallel_jobs))
        if self.theme not in ("system", "dark", "light"):
            self.theme = d.theme
        if self.editor_line_endings not in ("preserve", "lf", "crlf"):
            self.editor_line_endings = d.editor_line_endings
        self.trusted_projects = {k: v for k, v in self.trusted_projects.items()
                                 if isinstance(k, str) and isinstance(v, str) and k and v}
        return self

    def copy(self) -> "Settings":
        import copy
        return copy.deepcopy(self)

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
            return cls.defaults()
        if not isinstance(data, dict):
            return cls.defaults()
        return cls.from_dict(data)

    def save(self) -> None:
        """Write atomically: a crash mid-save never leaves a truncated settings file."""
        self.settings_version = SETTINGS_VERSION
        path = self.file_path()
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(asdict(self), fh, indent=2)
        os.replace(tmp, path)

    def add_recent(self, path: str, limit: int = 10) -> None:
        path = os.path.abspath(path)
        self.recent_projects = [path] + [p for p in self.recent_projects if p != path]
        del self.recent_projects[limit:]
