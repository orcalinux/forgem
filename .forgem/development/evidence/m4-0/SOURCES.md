# M4.0 official-source research record

Read on 29 December 2026 for the [Phase 04 specification](../../../../docs/development/phase-04-specification.md)
and the [Phase 04 maintenance proposal](../../../../docs/development/phase-04-maintenance.md).

## Access results

- **search**: read from search-result text; the page itself was not opened.
- **API**: read through the GitHub REST API (`gh api`).
- **download**: the file was downloaded into a fresh temporary directory and only hashed. Nothing
  was extracted, executed or installed.
- **local**: read from a tool on this machine.
- **not opened**: cited by name only.

No ecosystem below was installed or integrated during M4.0. An entry is a design input, not a
compatibility claim. Version-specific behaviour is stated only where the source names that version.

## Event and trace ecosystems

| Topic | URL | Version named by the source | Access | Implication |
|---|---|---|---|---|
| Renode execution tracing (user docs) | https://renode.readthedocs.io/en/latest/advanced/execution-tracing.html | `latest` docs, not 1.17.1-specific | search | Binary PCAndOpcode format exists. The byte layout ForgeM relies on comes from the reader source and the existing `scan_trace` tests on 1.17.1, not from these docs |
| Renode execution tracing (alternate docs path) | https://renode.readthedocs.io/en/latest/advanced/execution-tracing/execution-tracing.html | `latest` | search | Same content family; noted because both paths appear in search results |
| Renode regression test `tests/unit-tests/execution-tracing.robot` | OpenSecura mirror, one of several commits: https://opensecura.googlesource.com/3p/renode/renode/+/ad1587240e56e2002fd0446b5fd29c574d4bf7f4/tests/unit-tests/execution-tracing.robot | Mirror commit, **not** mapped to the 1.17.1 tag | search | Upstream tests the binary trace signature and multi-instruction blocks. The 1.17.1 references stay those recorded in the Phase 03 sources; not re-verified here |
| Renode trace reader test `tests/tools/execution_tracer_reader.robot` | https://opensecura.googlesource.com/3p/renode/renode/+/a7471bfed49c9122aebfb336dce6e5caea7043c8/tests/tools/execution_tracer_reader.robot | Mirror commit, not mapped to 1.17.1 | search | The reader has its own upstream test. Phase 03 decision 5 still applies: the reader is used in tests only, never vendored |
| Renode tracing blog (Antmicro) | https://antmicro.com/blog/2022/09/execution-tracing-in-renode | September 2022, before 1.17.1 | search | Background only; no version guarantee |
| Renode metrics and profiling docs | https://renode.readthedocs.io/en/latest/execution-tracing/metrics-and-profiling.html | `latest` | search | Opcode counting and profiling are a separate Renode facility; a possible future derived-metrics producer, not M4.x scope |
| QEMU tracing | https://sources.debian.org/src/qemu/1%3A10.0.3%2Bds-2/docs/devel/tracing.rst | QEMU 10.0.3 (Debian) | search | Backends chosen at build time. The pinned xPack QEMU 9.2.4 backends are unverified; a future producer must probe them (QEMU-02) |
| Perfetto clock sync | https://perfetto.dev/docs/concepts/clock-sync | Current docs | search | Per-packet clock IDs plus snapshot packets; conversion at import. Matches the explicit clock-mapping object (§4) |
| Common Trace Format | https://diamon.org/ctf/ | CTF2-SPEC-2.0 (March 2024) and v1.8.3 | search | Stream, clock-class and packet concepts map to stream descriptors and clock descriptors |
| Babeltrace 2 | https://man7.org/linux/man-pages/man7/babeltrace2-intro.7.html | Babeltrace 2 (CTF 2 from 2.1) | search | Possible offline converter; not a dependency |
| Zephyr tracing | https://docs.zephyrproject.org/latest/services/tracing/index.html | `latest` | search | CTF backend needs the TSDL `metadata` file; future importer goes through CTF |
| FreeRTOS trace hook macros | https://FreeRTOS.org/rtos-trace-macros.html | Current docs | search | Hooks such as `traceTASK_SWITCHED_IN` give executed scheduler events. Sampled current-task data must never use the scheduler-event type |
| VCD | IEEE 1364-2005 §18 | 2005 | not opened | `transition-series` with an `hdl-sim` timescale |
| GTKWave formats (FST, VCD, LXT2, GHW) | https://gtkwave.github.io/gtkwave/intro/formats.html | Current docs | search | FST is block-based with random access; no standalone spec found. Any import goes through a library after license review |
| Surfer waveform viewer | https://ics.jku.at/files/2025CAV_Surfer.pdf | CAV 2025 paper | search | Reads VCD, FST and GHW; possible external viewer for exports |
| sigrok session format | https://sigrok.org/wiki/File_format:Sigrok/v3 | srzip v3 | search | ZIP-based session files |
| libsigrokdecode API | https://sigrok.org/api/libsigrokdecode/0.5.3/ | 0.5.3 | search | Decoder API changed incompatibly at 0.5.0; decoders are Python and GPL. Any binding stays optional pending license review |
| pcapng | https://www.ietf.org/archive/id/draft-ietf-opsawg-pcapng-06.html | Internet-Draft 06 (not an RFC) | search | Per-interface timestamp resolution fits descriptor clock resolution; no RFC number claimed |
| Verilator and cocotb | https://docs.cocotb.org/en/development/simulator_support.html | cocotb development docs | search | Verilator writes VCD or FST (SAIF from 5.042), one per build |
| Verilator FAQ | https://veripool.org/guide/latest/faq.html | `latest` | search | Same waveform-output facts |
| SystemC tracing | https://hdl.telecom-paris.fr/systemc/doxygen/ | SystemC 3.0.0 Doxygen (third-party host) | search | `sc_create_vcd_trace_file`; VCD output. Not the IEEE 1666 text |
| SQLite WAL | https://www.sqlite.org/wal.html | WAL since 3.7.0 | search | WAL mode and its network-filesystem caveat; candidate for derived indexes only (§6) |
| SQLite on this machine | `python3 -c "import sqlite3; print(sqlite3.sqlite_version)"` | SQLite 3.46.1, Python 3.13.5 | local | Baseline for the M4.3 benchmark host; hosted runner versions must be recorded separately |

## Maintenance track

| Topic | URL | Version | Access | Result |
|---|---|---|---|---|
| Node 20 deprecation | https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/ | 19 Sep 2025 | search | Announcement; dates in later editor's notes moved |
| Node 20 removal | https://github.blog/changelog/2026-09-24-node-20-is-no-longer-available-in-github-actions/ | 24 Sep 2026 | search | Opt-out removed; not contractual dates |
| actions/checkout | https://github.com/actions/checkout/releases | v7.0.1, commit `3d3c42e5aac5ba805825da76410c181273ba90b1`; v4 tags `node20` | API | `runs.using` read from each tag's `action.yml` |
| actions/setup-python | https://github.com/actions/setup-python/releases | v7.1.0, commit `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` | API | As above |
| actions/cache | https://github.com/actions/cache/releases | v6.1.0, commit `55cc8345863c7cc4c66a329aec7e433d2d1c52a9` | API | As above |
| Hosted run annotations | GitHub REST `actions/runs/52614001023` jobs and `check-runs/<id>/annotations` | Run on `3d5b742` | API | Saved, sanitized, in `hosted-52614001023-jobs.json` |
| CMSIS-FreeRTOS repository and release | https://github.com/ARM-software/CMSIS-FreeRTOS/releases/tag/v11.3.3 | v11.3.3 (30 Nov 2026) | API | Asset 6,308,618 bytes, `sha256:edba5e0d…6a58d7b`; `LICENSE` reads `Apache-2.0 AND MIT` |
| CMSIS-FreeRTOS pack (GitHub asset) | Release asset `ARM.CMSIS-FreeRTOS.11.3.3.pack` | 11.3.3 | download | Hash matches; see `cmsis-freertos-hash.txt` |
| CMSIS-FreeRTOS pack (Keil) | https://www.keil.com/pack/ARM.CMSIS-FreeRTOS.11.3.3.pack | 11.3.3 | download | Byte-identical hash to the GitHub asset |
| Keil pack listing | https://www.keil.arm.com/packs/cmsis-freertos-arm/versions/ | Listing | search | Confirms 11.3.3 is published |

## Not verified

- No Renode 1.17.1 or QEMU 9.2.4 tracing behaviour was re-tested during M4.0.
- No `latest` documentation page is treated as a 1.17.1 or 9.2.4 guarantee.
- The OpenSecura mirror commits are not mapped to Renode release tags; they show that the tests
  exist, not what 1.17.1 contains.
