# Independent verification of the M4.2 hosted record

31 December 2026. The GitHub API reported run `52993793697`, attempt 3,
completed successfully on exact commit
`ef37536ff78997bbd352c8c004b17a461e8ea786`.

- All eight job results were read back. Seven carry their attempt-1
  timestamps. Both macOS cancellation annotations report that no hosted runner
  acquired the job.
- The 426 manifest digests come from the tested commit's Git blobs. They match
  the working tree except `mkdocs.yml`, which carries the owner's separate,
  uncommitted navigation entry and is not bound by any task verification.
- Every source and test bound by FND-07, USER-08, TRK-01, ENG-01, ENG-02,
  REN-01, REN-07, DEV-01, VS-01 and CORE-02 matches the manifest.
- The skip reasons in each transcript add up to its pytest skip total.
- A scan of this directory found no local or runner home paths, account names
  or access-token patterns.

Manifest SHA-256:
`15b1e9fb2f6a4c5daa58385854efe1f34bb515892a54b38e5a5737c01a5c3391`.
