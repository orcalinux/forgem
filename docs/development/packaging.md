# Debian packaging

## Strategy

The initial package uses **distribution Python and PySide6**, installed under
`/usr/share/forgem`, with `/usr/bin/forgem` as the launcher. This avoids bundling
another Chromium/Qt runtime, keeps security updates with APT, and preserves the
distribution's LGPL/source mechanisms. It requires repositories with compatible
PySide6/WebEngine modules; it is not a universal Ubuntu/Debian package.

The initial tested targets are **Debian 13 (trixie)** and **Ubuntu 26.04 LTS**,
both on **amd64** in clean containers using X11/Xvfb. Older distributions without
compatible PySide6 modules are not supported by this package. In particular,
Ubuntu 24.04's configured repositories do not provide the required PySide6
WebEngine module. Do not install Qt5 bindings or mix pip Qt wheels into the system
runtime to work around that.

These tests establish installation and virtual-display behavior, not physical
desktop, Wayland, ARM64, Windows or macOS verification. The package's `all`
architecture means the application payload is Python and static resources;
it does not establish compatibility with every CPU or distribution.

## Dependency classes

| Class | Contents | Distribution |
|---|---|---|
| Runtime | Python, Qt Core/Gui/Widgets/SVG/Quick/WebEngine | APT dependencies |
| Application resources | ForgeM Python, icons/fonts/notices, generated documentation | Inside `.deb` |
| Documentation build | MkDocs, Material, Pymdown, Pygments | Isolated build venv only |
| Package build | dpkg-deb, shell, Python; optional Lintian | Build host |
| Engineering recommended | GCC/Binutils, GDB, OpenOCD | APT recommendations |
| Engineering optional | pyOCD, Renode/QEMU, vendor packs | Selected workflow, separately installed |

No maintainer script runs pip, changes system Python or adds repositories.

## Build and inspect

```sh
scripts/build-docs.sh
scripts/build-deb.sh
dpkg-deb --info dist/forgem_0.4.0_all.deb
dpkg-deb --contents dist/forgem_0.4.0_all.deb
sudo apt install ./dist/forgem_0.4.0_all.deb
```

`scripts/release.sh` runs tests, strict documentation generation and packaging
locally. It does not publish a release.
Packaging metadata, launcher and staging rules live in `packaging/debian/`.
Version comes from the application metadata. `SOURCE_DATE_EPOCH` controls package timestamps.
For a repeatable clean install, offline launch/build/Help, reinstall and purge check:

```sh
scripts/test-deb.sh debian:13 shots/debian-package
scripts/test-deb.sh ubuntu:26.04 shots/ubuntu-package
```

This needs Docker and downloads test dependencies before disconnecting the container
network. It runs the GUI as an unprivileged user with normal sandboxing.
It also opens Help through an actual IDE action and a modal Settings Help button,
checks that WebEngine was lazy, and exercises Help teardown and reparenting.

## Layout and lifecycle

- `/usr/share/forgem/forgem`: application package and local assets.
- `/usr/share/forgem/documentation-site`: prebuilt offline site.
- `/usr/bin/forgem`: Python launcher independent of the checkout and working directory.
- `/usr/share/applications/forgem.desktop` and hicolor icons: desktop integration.
- `/usr/share/doc/forgem`: license, third-party notices and packaging changelog.

Install/upgrade replaces system application files only. User settings, profiles,
recent projects and source files remain in user-owned locations. Purge must not
delete those locations.

## Release gates

Use a clean Debian container for APT resolution, CLI and Xvfb Help rendering.
Repeat with `--network none` after dependency installation. Check real global search,
both themes, upgrade/reinstall and purge preservation. Run Lintian. Containers
cannot verify a real desktop launcher, compositor, physical probe or multi-monitor behavior.
Record those limitations rather than inferring success.

Audit licenses and QtWebEngine security updates for every supported distribution.
Do not copy pip wheels into a distro Qt process. See [legal notices](../legal/index.md).

Lintian currently reports duplicate bundled JetBrains Mono fonts and informational
notices about private font/documentation locations and retained license texts.
The documentation renderer deliberately restricts resources to its site root, so
symlinking its fonts to arbitrary system paths would break that security boundary.
Retain the notices and report these findings; do not hide them with blanket overrides.
Splitting common font resources into distribution font dependencies needs a separate
resource-origin review.
