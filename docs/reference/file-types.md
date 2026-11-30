# Built-in file icon theme

No extension or icon font is needed. `forgem.ui.filetypes` classifies files
centrally and the local vector icon system renders them in both themes.
Exact filenames and compound suffixes take precedence over general extensions.
Unknown files have a reliable fallback.

![Project Explorer](../assets/screenshots/tree-dark.png#only-dark)
![Project Explorer](../assets/screenshots/tree-light.png#only-light)

| Family | Examples |
|---|---|
| C / C++ / headers | `.c`, `.cpp`, `.cc`, `.cxx`, `.h`, `.hpp`, `.hh`, `.hxx` |
| Assembly / Python | `.s`, `.S`, `.asm`, `.py` |
| Linker / artifacts | `.ld`, `.lds`, `.elf`, `.axf`, `.hex`, `.bin`, `.srec`, `.o`, `.a`, `.map` |
| Embedded metadata | `.svd`, `.pack`, `.pdsc`, `.uvprojx`, `.forgem`, `.gdb`, `.cfg` |
| Build/configuration | CMakeLists.txt, Makefile, JSON, YAML, TOML, XML, INI |
| Documentation/data | Markdown, text, logs, CSV, images, PDF |
| Special roles | `FreeRTOSConfig.h`, reliable startup/system filename rules |

Folder roles include source, include, startup, drivers, middleware, CMSIS, RTOS,
configuration, documentation, tests, examples and generated output.
Collapsed/expanded states retain the folder identity.

Icons classify files; they do not establish that a source file is built, a format
can be edited safely, or an artifact is current. Project groups/build configuration
determine compilation.
