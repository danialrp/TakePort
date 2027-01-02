# TakePort agent guide

This repository contains TakePort by Danial Panah. Work from the checkout root. First determine whether it is a development clone or a live installation. An installed client and LaunchAgent execute the local Python files directly. A change there may affect the next scan within 20 seconds.

On a fresh checkout, follow [the setup instructions](README.md#install) through dependency installation and add requirements-dev.txt. Skip device configuration, agent installation and production deployment for routine development. The blank device.example.json is a template. Never request a user's real profile for test fixtures.

## First five minutes

1. Read [the user guide](README.md) and [the product requirements](specs/PRODUCT.md). Check [the data contracts](specs/CONTRACTS.md) before editing a key, filename, transport, timestamp, media rule or deletion check.
2. On a live installation, run `.venv/bin/python tools/doctor.py`. Inspect [operations](docs/OPERATIONS.md) if it reports drift. Distinguish an offline phone from a failed installation. Check current jobs and queue before restarting anything.
3. For the affected path, read the production code, corresponding tests and [implementation notes](docs/ARCHITECTURE.md). Reproduce the problem and record the evidence. Report in the requester’s language what you verified, what changed and what remains uncertain. Keep app text, project docs and command output in English.
4. Use temporary directories and simulated devices for development. For scanner changes, work on an isolated copy of source and tests or follow the pause procedure. Do not edit the service in the middle of a transfer, preview or deletion.
5. Use [the validation guide](VALIDATION.md) and [test matrix](docs/TESTING.md). Use a temporary HOME for build checks. On an authorized live deployment, rebuild for Swift, bundle metadata, icon or path changes. Rerun the doctor and confirm one full refresh in the installed app.

## Product and data boundaries

- Keep **TakePort**, **by Danial Panah**, the approved gold and navy mark and the English UI. Reserve gold for the app name and selected icons. Never tint the whole window with it. Preserve the selected import mode. Full temporary buffering supersedes the old preview picker.
- Honor the configured paired serial and Network transport throughout discovery, lockdown and AFC. Never add USB fallback, auto-pairing, a LAN HTTP listener or a broad filesystem scan.
- Manual imports are the default. An explicit checkbox opt-in covers new clips only. Never enable it as a test on the live profile. Keep the destination, queue, resumable files, history and user media intact.
- Preview is read-only. Import is read-only on the phone. Original camera media can only be deleted through the confirmed single-clip command. A separate confirmed cleanup is limited to unpublished TakePort staging. Keep Cancel as the safe default. Never replay an uncertain deletion or test it on personal media. A request to implement deletion grants no permission to delete recordings.
- Treat device identifiers, private paths, history, logs, media, loopback URLs and pairing material as sensitive. Exclude private state and build products from version control and shared reports. Keep the pairing relationship under macOS management.
- `state/` is private runtime storage. Existing installations may also contain old scripts. Do not execute local migration or patch utilities. Use only the production and test entry points documented here. Do not purge this directory when cleaning builds.
- Approval is required before replacing the approved artwork. Preserve the supplied source PNG. Keep user-selected Mac destinations outside the project when moving the code.

## Who owns what

| Work | Start with | Check before handoff |
|---|---|---|
| Native UI, alert, player, accessibility | Panel.swift, design/, build.sh | Manual mode, history, connected and offline states, preview, Cancel, colors, signed app |
| Device discovery and transfers | importer.py, test_importer.py, tests/test_service.py | Network at both layers, source stability, resume, disk reserve, collisions and history |
| Preview performance | prefetch.py, preview_store.py, tests/test_prefetch.py, tests/Playback.swift | Ordering, resume, verified local playback, free space, stalls, purge and boot isolation |
| iPhone deletion | delete_clip.py, tests/test_delete.py, DeleteControl in Panel.swift | One exact target, current identity, lock, refusal, no retry and Mac copy preserved |
| Send to iPhone | SendPhotos.swift, send_photos.py, coredevice_send.py, ios/ | Mixed queue order, exact receiver, locked delivery, read-only Check and duplicate protection |
| Shared files and system menus | Files.swift, shared_files.py, ios/SharedFiles.swift, ios/FilesView.swift, ios/Share | Manual start, scoped access, resume, collision safety, Finder handoff and signed extension |
| iPhone profile renewal | tools/renew_receiver.py, tests/test_renewal.py, docs/OPERATIONS.md | Private source snapshot, automatic signing, verified later expiry, same installation, sender lock and Wi-Fi only |
| Deployment and troubleshooting | tools/configure.py, install_agent.py, build.sh, tools/doctor.py | Paths in live job and signed bundle, dependencies, history integrity, actual refresh |

## Completion criteria

Report the tests run, device versus simulated coverage and unresolved limitations separately. Never infer completed playback from a window opening or a deletion from a button click. Update the product and technical specs with behavior changes, document deployment changes, and append dated evidence to VALIDATION.md for new measurements. Preserve useful measurements with the TakePort release and synthetic test conditions. Omit system builds, hardware specifications, personal account or device state, exact test timestamps and private media details. Keep project deployment targets and dependency pins. Inspect screenshots and their metadata separately. Run `python3 tools/check_public.py` on the staged snapshot before committing or pushing. Keep user media out of reports.

## Outgoing transfers in 1.6

Start with SendPhotos.swift, send_photos.py, coredevice_send.py, ios/README.md and the inbox contract. Use the receiver inbox exclusively for Photos transfers. Send general files only to the separate marked Shared directory described in the [2.0 handoff](#shared-files-handoff). Keep it separate from camera imports and deletion. Do not add a server or send to another device. Preserve explicit user selection and never replay a published job. Verify drag handling and Swift queue ordering in addition to Python tests. Test the real inbox with the injected save callback on Mac. Do not infer an iPhone build, permission prompt or successful Photos commit from that test. Keep local signing teams and provisioning data out of Git.

Keep import discovery independent from outgoing status. Exercise both wireless paths. The preferred Device Hub path requires the same configured device, no wired entry and paired localNetwork before each operation. Require receiver build 4 or later for a background-v1 manifest and launch only the configured TakePort receiver after publication. Legacy foreground paths still require a fresh heartbeat. Verify the signed receiver version with a scoped app inventory. Never use a launch acknowledgement as evidence of a Photos save. Never use Device Hub to browse other containers. Treat a lost commit acknowledgement as unconfirmed and use read-only Check.

## Receiver renewal handoff

- Read [operations](docs/OPERATIONS.md#optional-receiver-renewal), [contracts](specs/CONTRACTS.md#receiver-renewal) and [tests](docs/TESTING.md#personal-team-renewal). The optional renewal agent runs independently of the scanner. Pausing imports does not stop renewal.
- On a configured Mac, `.venv/bin/python tools/renew_receiver.py --status` reads private local state. The doctor checks the scanner. Keep status output and launchctl details local. Use synthetic fixtures in tests.
- Running the worker with no flags can install an update. Setup with `--enable` replaces the baseline, pins working-tree sources and loads the job. Adding `--now` can force an early renewal. The signing check can contact Apple. Reserve these actions for an authorized device run. Never approve Keychain prompts on someone else's behalf.
- Check both sides of the sender lock. Preserve pending jobs, require paired Wi-Fi, and verify the installed build before and after installation. A successful build alone cannot establish renewal. When the installation identity changes unexpectedly, inspect the installed version before setting a new baseline.
- Report test methods and results in aggregate. Omit device state, receipt counts, identifiers, account details, private timestamps, logs and local paths from Git. Verify both commit identities and the staged tree before pushing.

## Transfer recovery handoff

Read the [persistent queue contract](specs/CONTRACTS.md#persistent-queue-and-segmented-delivery-in-mac-16). Use Health.swift, health.py, tests/test_resume.py and tests/QueueHarness.swift. Protect the outgoing journal and queue during upgrades. Never publish either. Check the sender and renewal locks before live maintenance. Never replay a commit, infer successful delivery from wake, dismiss a user's unresolved row or clear staging as part of a test. Test cleanup only on synthetic fixtures.

## Visual review handoff

For Mac 1.7 read [visual review](specs/CONTRACTS.md#visual-review), Review.swift, ReviewMedia.swift, ReviewBrowser.swift and the preview session in Panel.swift. Run tests/test_review.py through unittest and the native batch integration in tests/test_service.py. Test interaction with disposable media and an isolated project root. Keep thumbnails local, marks private, shortcut handling scoped and trash single-target. Never apply reviews to another version or turn review filters into scanner policy. Preserve the existing receiver and renewal baseline.

## File management handoff

For Mac 1.8 start with [contracts](specs/CONTRACTS.md#file-management-in-18), Management.swift, management.py, preview_store.py, prefetch.py, importer.py and both send helpers. Follow [operations](docs/OPERATIONS.md#file-management-in-18) and the [test matrix](docs/TESTING.md#release-18). The active LaunchAgent executes the checkout. Pause only for idle deployment. Treat the settings, fingerprints, cache, storage snapshot and database as private. Preserve the user hold, original filenames by default and the explicit Send requirement. Never assume a duplicate badge authorizes deletion.

## Shared files handoff

For 2.0 read the [Files contract](specs/CONTRACTS.md#shared-files-in-20) and [test procedure](docs/TESTING.md#files-acceptance-in-20). Start with Files.swift, shared_files.py, ios/SharedFiles.swift, ios/FilesView.swift and ios/Share. Preserve the private queue, app identity, marker, explicit start, both signing profiles and retry receipt. AFC hard-link publication is unsupported on the tested phone. Keep exclusive publication in the iPhone app. Never use a replacing remote rename for the final filename. The hidden stage and a confirmed copy have different meanings. Avoid destructive cleanup. Report which system menus and device operations were exercised directly.

## Editing handoff

For Mac 2.1 start with [editing contracts](specs/CONTRACTS.md#editing-in-21), Review.swift, ReviewBrowser.swift, Panel.swift, EditDesk.swift and edit_export.py. Read [editing tests](docs/TESTING.md#editing-acceptance-in-21). Preserve the full-import shortcut, optional automatic processing, verified source checks and no-replace publication. Keep the receiver at 2.0 for this Mac-only update. Never run test exports on private media, commit generated XML or enable Auto Proxy on a live installation for testing. Separate validation against the Apple DTD from a real editor import.

For Mac 2.1 build 16, retain the queue scope and receipt checks when editing Files. Run the interrupted-publication and linked-file fixtures together. For edits, filter markers before rounding and rerun the variable-rate seek cases with a real encoder. See [build 16 regressions](docs/TESTING.md#build-16-regressions).

For wireless recovery, run the Device Hub cases in tests/test_files.py. Test missing Finder discovery separately from mixed transport, lost publication acknowledgement and stale data. Reuse only the paired receiver's marked Shared folder. Check both camera folders independently after reconnection. Avoid changing pairing or resetting system services during diagnostics.
