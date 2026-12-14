# Renode

[Renode](https://renode.io) simulates microcontrollers and models peripherals such as GPIO,
UART, timers and interrupts. ForgeM
uses Renode for simulated debug sessions, `forgem simulate` and `forgem check --simulate`.
This page covers how ForgeM installs, starts, stops and reports on Renode. For choosing
between Renode and QEMU, see [Tool Manager and simulators](tools.md#simulators).

## Supported chips

- `renode:stm32f103` models STM32F103 GPIO, USART, timers and EXTI. ForgeM reads
  `usart1`, `usart2` and `usart3`.
- `renode:stm32f4` models STM32F4 RCC, GPIO, USART and timers. ForgeM reads `usart1`,
  `usart2` and `usart3`.
- `renode:nrf52840` models nRF52840 GPIO, UART and timers. ForgeM reads `uart0`.

These use the platform files that ship with Renode. ForgeM loads them through a small
wrapper that sets the NVIC's priority bits to the real chip's and adds a few register
models. Simulated peripherals and timing can differ from a physical board; a simulated run
is not evidence that the firmware works on hardware.

## Installing Renode

ForgeM works with **Renode 1.17.1**. `forgem engines` shows the version it found and
whether it is compatible.

- **Managed install (Linux x86-64):** **Tools → Simulator Manager → Install**, or
  `forgem tools install renode`. ForgeM downloads the portable build from Renode's GitHub
  release into its own tools folder. No administrator password is needed.
- **Your own install:** set the Renode path in **Tools → Simulator Manager**. ForgeM uses
  the path you set before anything it finds itself.

The managed install checks the archive before it unpacks anything:

- The archive's SHA-256 must equal the value pinned in ForgeM for that version. Renode
  publishes no checksum file, so the pinned value is GitHub's recorded digest of the
  release asset, confirmed by hashing the downloaded archive. A version without a pinned
  value is not downloaded.
- An archive that fails the check is deleted, and so is a partly downloaded `.part` file.
- After a successful unpack the archive is deleted. If unpacking does not finish, the
  archive is kept and **hashed again** before the next attempt reuses it. An archive that
  no longer matches is discarded and downloaded again.
- An earlier install left unfinished is removed from ForgeM's tools folder and installed
  again. Nothing outside that folder is touched.

## How ForgeM runs Renode

Every Renode run gets a fresh **work folder** that ForgeM creates and owns. It holds the
generated `.resc` script and platform wrapper, and on Linux Renode's temporary files too:
ForgeM points the Renode process's `TMPDIR` at a `tmp` folder inside the work folder, so
Renode's `renode-<pid>` folder and the .NET runtime's debug pipes and diagnostic sockets are
created there. Only the Renode process gets this setting; ForgeM's own temporary files are
unaffected. When the run ends, ForgeM stops Renode and deletes the work folder.

!!! note "Temporary files on macOS and Windows"
    The .NET runtime puts socket files in the temporary folder, and socket paths have a
    short length limit. When the work folder's path is too long for that (as under macOS's
    usual long `$TMPDIR`), ForgeM leaves Renode's temporary folder alone and Renode uses
    the system one. Containment is verified on Linux only; on other systems it is not
    claimed. ForgeM never deletes Renode files outside its own work folders.

Renode's GDB server and Monitor listen on every network interface. On Linux ForgeM starts
Renode in a private network so that only this computer reaches them; see
[Debugging](debugging.md#simulation-and-live-data) for when that is not possible.

ForgeM reads live memory for the [Logic Analyzer](logic-analyzer.md) through Renode's
Monitor, using one shared client for the Monitor's text protocol. Closing a session while a
Monitor command is waiting ends that command promptly instead of waiting for Renode to reply.

### Recording a simulation

Each recorded run uses a ForgeM-owned Renode configuration. ForgeM reads the effective
Renode configuration, retains compatible display and log settings, and tells you before
launch which settings it overrides or omits. The Monitor history stays in the temporary
work folder. The record lists the configuration source, its SHA-256 and allowlisted key
names. The original configuration is left in place. Unrecorded runs use Renode's normal
configuration.

Configure the target's `record.trace` and `record.peripheral_logs` requests separately.
For example, with both requested, `forgem simulate project.forgem --record
--capture trace,peripheral-logs` grants both for that invocation. Recording and the
individual capture grants are off by default. Inspect the results with `forgem records show
project.forgem RECORD_ID --json`.

- **Execution trace** uses Renode 1.17.1's raw binary `PCAndOpcode` format. Its clock is
  instruction order. The artifact contains executed code addresses and opcodes and can grow
  quickly. A crash, missing flush acknowledgement or size limit leaves the trace incomplete.
- **Peripheral log** retains access lines for the named bus peripherals you selected.
  Entries preserve Renode's virtual timestamp and host wall-clock time of day. Those
  timestamps are kept separate and carry no synchronization guarantee. The host entry
  includes no date or timezone. The saved log can contain private register values.

Both files and the serial output stay in the local project record. QEMU has a separate
recording path and does not provide these Renode artifacts.

### Several sessions at once

Several Renode runs can be active together, for example two `forgem check --simulate`
commands at once. Each run gets its own GDB port, Monitor port, work folder and temporary
folder, and each reads only its own serial output.

## When Renode crashes

If Renode exits by itself or is killed while the firmware runs, ForgeM reports the
simulation as failed. When the run is being [recorded](session-records.md), the record is
still finalized, with:

- `run_outcome: engine-crashed` and the verdict `fail`;
- the exit code or signal (`engine_exit`);
- Renode's last output lines (`engine_log_tail`): at most 40 lines, 300 characters per
  line and 8 KiB in total. ForgeM keeps fixed descriptions of recognized engine events
  and known log levels. Other text becomes `<redacted line>`, so the summary can be
  inspected without saving raw engine output, which may contain private values.

`forgem records show <project> <record-id>` prints them:

```text
record 20261213T153000Z-…: finalized, engine-crashed, verdict fail, …
  complete means the record was finalized, not that the run passed
  engine ended by signal 9
  engine's last 3 line(s), redacted:
    | Starting emulation
    | …
```

The output is kept only for a crash or a failed start; a run that ends normally stores no
engine output. A record whose ForgeM process itself crashed reads as **interrupted**
instead; see [Session records](session-records.md).

## Limits

- Managed install: Linux x86-64 only. On other systems install Renode yourself and set
  its path.
- Renode's temporary files are contained on Linux; on macOS they can stay in the system
  temporary folder (see above).
- Real-engine tests run on Linux, locally and in hosted CI, with test-authored firmware.
  Renode runs on Windows and macOS are not verified by ForgeM's tests.
