# Bounded Renode Monitor reconnect investigation

The paired real-transport benchmark initially failed after the QEMU block
when it attempted repeated Renode sampling on one simulator instance:
`the Renode Monitor did not show its prompt`. No production changes were
made to obtain that first result. The separate fresh-engine trials passed
both implementations. A bounded comparison on two fresh Renode 1.17.1
instances (one accepted-baseline sampler and one hardened sampler) then
reproduced the same result: each first acquisition succeeded, each second
connection timed out while waiting for its prompt. The original comparison
results and logs are preserved.

The following independent socket observation used a private Renode instance,
the stock STM32F103 platform and the read-only `version` command. After
one normal client was closed, a second TCP connection delivered only these
telnet negotiation bytes during a one-second read:

```
ff fd 00 ff fd 1f ff fb 01 ff fb 03 ff fc 22
```

It did not deliver the usual banner or `(forgem)` prompt. Sending the
read-only ASCII `version\n` then returned:

```
version\n\rRenode, version 1.17.1 (1.17.1+20261123gite91f8232b)\r\n\r(forgem)\x20
```

This distinguishes the prompt-less reconnect behavior from sampler
processing overhead, a failed connection, or an unresponsive simulator.
The accepted implementation waited for a startup prompt that this connection
did not emit unsolicited.

The narrow correction in the shared Monitor client recognizes a quiet
negotiation-only startup after a bounded wait, issues one `version` probe
and requires the command echo, version response and terminating prompt
before readiness. It does not treat silence as readiness, bypass the
original startup limit, retry arbitrary commands, open a second transport,
or change GDB ownership. Existing initial banner and prompt parsing remain
in use; the probe does not run on an empty socket or on an ordinary
textual startup. Deterministic successful and invalid-response tests plus
two consecutive real reconnects are added to the existing Monitor suite.
This is directly relevant to repeated live producer disposal/recreation.
Final focused and full regression evidence must cover this correction,
not only the earlier 1,872-pass snapshot.
