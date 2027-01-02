# TakePort

Read [AGENTS.md](AGENTS.md) first. It is the shared project instruction file. Follow its links to the specifications, operating procedures and test matrix. A live checkout may run both the camera scanner and the optional iPhone renewal agent. Preserve private state and check for active work before making changes.

For signing work, follow the [renewal handoff](AGENTS.md#receiver-renewal-handoff). Start with isolated tests. Keep setup, live provisioning and Keychain actions separate from routine development. Review the [publication checklist](SECURITY.md#before-publishing) before committing.

For Mac 1.6 or 1.7 and receiver 1.4 see [transfer recovery](AGENTS.md#transfer-recovery-handoff). Keep queued jobs, partials and publication markers private and intact. Include Health.swift when type-checking the Mac client.

For the Mac 1.7 browser follow [the review handoff](AGENTS.md#visual-review-handoff). Include the three Review Swift sources in builds and use disposable fixtures for UI tests.

For Mac 1.8 use the [file management handoff](AGENTS.md#file-management-handoff). Keep the main window and menu on the same queue. Validate cache and template behavior with isolated profiles.

For 2.0 follow the [Shared files handoff](AGENTS.md#shared-files-handoff). Test both native queues and the receiver with its embedded Share extension. Keep Files and Photos publication separate.

For Mac 2.1 use the [editing handoff](AGENTS.md#editing-handoff). Include EditDesk.swift in Mac builds. Exercise both cached and imported inputs with synthetic media and check the actual rendered files.

For the 2.1 maintenance update, check the [Shared recovery contract](specs/CONTRACTS.md#shared-recovery-when-finder-discovery-is-empty). Run tests.test_files with the native Files harness, including absent, wired and mixed discovery. Verify the app never replays publication or switches a transfer mid-job. Review the [build 16 regressions](docs/TESTING.md#build-16-regressions) for queue scope and editing precision.
