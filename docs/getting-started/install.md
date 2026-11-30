# Install ForgeM

## Debian package

The packaging foundation is tested on **Debian 13 (trixie)** and **Ubuntu 26.04 LTS**,
both **amd64**, with distribution Python and Qt packages. Download a package produced
by the release process, then run:

```sh
sudo apt install ./forgem_0.4.0_all.deb
forgem
```

APT resolves the Python, PySide6 and WebEngine dependencies. No root `pip`
installation or project checkout is needed. The package architecture is `all`;
availability of its dependencies still depends on the distribution and CPU.
See [packaging and tested environments](../development/packaging.md) before using
another distribution. A package being buildable does not mean it is published.
Ubuntu 24.04 is not supported by this system-runtime package because its repositories
lack the required PySide6 WebEngine module. The source workflow below is separate.

## From source

Requires Python 3.10+, a graphical desktop, and PySide6 6.5+.

=== "Linux / macOS"

    ```sh
    git clone https://github.com/orcalinux/forgem.git
    cd forgem
    ./run.sh
    ```

    The first launch creates a local virtual environment and installs the application.
    Build offline documentation once with `scripts/build-docs.sh`.
    `./run.sh --install-command` adds a user command;
    `./run.sh --install-desktop` adds a Linux launcher.

=== "Windows"

    ```powershell
    py -m venv .venv
    .venv\Scripts\python -m pip install -e .
    .venv\Scripts\python main.py
    ```

    Generate documentation in a build environment using the pinned
    `requirements-docs.txt` and `python -m mkdocs build --strict`.

!!! note "Platform status"
    The application is designed for Linux, macOS and Windows. The Debian package
    and this verification pass concern Linux. They are not evidence of a tested
    Windows installer or macOS application bundle.

## Data and upgrades

Projects belong in your own working directories. Settings and recent-project
history live in your user configuration directory; packages do not replace them.
Removing the application does not remove your projects. Back up valuable projects
and settings before changing versions.

Continue with [toolchain setup](toolchains.md).
