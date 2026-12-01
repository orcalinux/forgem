"""ForgeM - Open Embedded Systems Engineering Platform (Arm Cortex-M today).

The package is split into layers so that everything except ``forgem.ui`` can be
used (and unit-tested) without Qt:

* ``forgem.core``      - project format, device database, templates, toolchain
                         detection, build planning, compiler diagnostics, flashing.
* ``forgem.debug``     - GDB/MI parser and a transport-agnostic GDB controller.
* ``forgem.svd``       - CMSIS-SVD parser (peripheral register descriptions).
* ``forgem.packs``     - CMSIS-Pack (.pack/.pdsc/.pidx) reading and downloading.
* ``forgem.importers`` - converters from other project formats (.uvprojx).
* ``forgem.ui``        - the PySide6 desktop application.
* ``forgem.cli``       - the ``forgem`` command-line entry point.
"""

__version__ = "0.4.0"
APP_NAME = "ForgeM"
