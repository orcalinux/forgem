# Develop ForgeM

Keep engineering logic separate from presentation. User workflows are documented
in the [User guide](../user-guide/index.md); internal contracts belong here.

- [Product vision](PRODUCT_VISION.md): the long-term scope of the Open Embedded Systems Engineering Platform, traced to queue tasks. Scope, not a claim of current support.
- [Current handoff](CURRENT_HANDOFF.md): where the last work session stopped and the next task. Read it before resuming.
- [Capability matrix](product-capabilities.md): what is verified, partial, missing or hardware-dependent.
- [Known issues](known-issues.md): open gaps a user can meet today, with workarounds.
- [Repository audit](../architecture/REPOSITORY_AUDIT.md): every subsystem classified with code and test evidence, technical debt.
- [Master roadmap and task queue](MASTER_ROADMAP.md): every task from the product direction, with status and evidence.
- [Phase 03 specification](phase-03-specification.md): the approved design for session records and the first vertical slice (VS-01), milestones M3.0 to M3.6.
- [Phase 04 specification](phase-04-specification.md): the design and acceptance criteria for the unified event and trace infrastructure (EVT-01), milestones M4.0 to M4.5; R1–R10 are owner-approved and R11 is deferred to M4.3.
- [Phase 04 maintenance proposal](phase-04-maintenance.md): planning-only proposals for GitHub Actions runtimes (REL-01), FreeRTOS in the real-engine job and the Windows event-loop stall (QA-01).
- [Release readiness](release-readiness.md): the checks to run before tagging a release.
- [Architecture](architecture.md): application layers, commands and visualization.
- [UI quality standard](ui-quality-standard.md): component acceptance contracts.
- [UI module registry](ui-module-registry.md): adoption matrix, exceptions and breakpoint architecture.
- [Documentation](documentation.md): strict build, offline resources and security.
- [Packaging](packaging.md): Debian installation layout and dependency policy.
- [Testing](testing.md): functional, visual and installed-package verification.
- [Roadmap](roadmap.md): unsupported advanced capabilities and prerequisites.

The repository's production-readiness queue tracks evidence and limitations. An
implemented panel or passing unit test alone is not proof of a complete workflow.
