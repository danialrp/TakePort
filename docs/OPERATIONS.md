# Installation and operations

## Existing installation

Run these checks first. They do not start an import or send device commands.

```sh
cd "$HOME/Developer/TakePort"
.venv/bin/python tools/doctor.py
uv pip check --python .venv/bin/python
launchctl print "gui/$(id -u)/com.danial.iphone-import"
```

An idle job between scans is normal. Review the last exit code and the age of state/last-check.json. The doctor checks the loaded paths, local permissions, configuration, database, destination, signature and build archive. It reads the last recorded scan. Offline with zero errors means the scanner did not see the configured Network device. A stale snapshot or errors require investigation. A flag or PID file alone does not prove a process is alive.

## Environment and clean setup

The Mac app requires macOS 14 or later. Install Apple's command-line build tools, uv, ffmpeg and ffprobe. The importer expects /opt/homebrew/bin/ffprobe. Tests locate ffmpeg on PATH. Use a signed-in macOS GUI session for launchd and the native app.

For a clean project with no existing environment, run from its root.

```sh
umask 077
mkdir -p state "$HOME/Movies/iPhone"
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt -r requirements-dev.txt
uv pip check --python .venv/bin/python
.venv/bin/python -m unittest -v
```

On a new installation, follow the [pairing and configuration steps](../README.md#install). Run `.venv/bin/python tools/configure.py --check`, then `.venv/bin/python tools/configure.py` to create the profile when exactly one trusted Network device is present. The [example profile](../device.example.json) shows the schema. Never overwrite an existing device profile or share its contents.

Wi-Fi device visibility and the macOS pairing relationship are prerequisites independent of this folder. Check pairing and Wi-Fi sync on the owner's Mac if the device is missing. The application never switches to USB. Do not copy system pairing records into the project or print the identifier in a report.

## Build and install

Close the idle TakePort window and quit the app before replacing the executable. Check for current user work first.

```sh
zsh build.sh
codesign --verify --strict "$HOME/Applications/TakePort.app"
```

This command writes to ~/Applications/TakePort.app, compiles Swift with warnings as errors, generates the icon, signs locally and prepares dist/TakePort.zip and dist/com.danial.iphone-import.plist. The archive contains the macOS client and resources. It depends on the signed-in user's project path and Python environment. Rebuild at a different location. The package is locally signed and has no notarization.

Only on a fresh installation with no existing agent file, run the following.

```sh
.venv/bin/python install_agent.py
```

It writes a private LaunchAgent with exclusive creation and loads it at once. A restored profile may contain outstanding imports or an automatic cutoff. Inspect them before loading the service. On an existing installation use the render-only command to inspect proposed changes without loading them.

```sh
.venv/bin/python install_agent.py --render
plutil -lint dist/com.danial.iphone-import.plist
```

## Maintenance and relocation

If receiver renewal is enabled, [disable its separate job](#optional-receiver-renewal) before relocating the checkout, changing the live worker or uninstalling. Preserve the signed receiver artifact and private state. After a move, review the new checkout and run renewal setup from its new path using the matching artifact.

1. Record the current import mode, destination, pending work and preference. Finish active work and quit the idle UI. The background job is separate. Check for prefetch.py, delete_clip.py and importer.py processes before moving files.
2. For scanner-only maintenance, create state/paused if absent and record ownership of the flag. Wait for any active process to stop. Pausing affects imports and scans. It does not stop a running player or authorize deleting anything. Remove only a pause flag you created. Refresh when ready.
3. For moving the entire tree, unload the matching idle user job first with `launchctl bootout "gui/$(id -u)/com.danial.iphone-import"`. Verify the label and current path before unloading. Preserve private configuration, all state, hidden files and user destinations. Record checksums while the scanner is stopped. Preserve any existing pause flag.
4. Move the project into an empty destination. Verify the inventory and SQLite integrity. Python entry scripts may embed absolute interpreter paths. Recreate the virtual environment from both pinned requirements in a clean directory if necessary. Retain the previous environment until verification succeeds. Rebuild the client from the new root.
5. Compare the rendered plist to the existing file. For this project only, replace the old unloaded configuration after checking identity and paths. Keep a private rollback copy until validation succeeds. Install with mode 600, then load the updated file.

```sh
label=com.danial.iphone-import
agent="$HOME/Library/LaunchAgents/$label.plist"
install -m 600 "dist/$label.plist" "$agent"
launchctl bootstrap "gui/$(id -u)" "$agent"
```

6. Verify doctor output, the loaded path, a complete scan and the user-visible history, settings and destinations. Check for a second scheduled scan. The old source path must no longer be needed.
7. If deployment fails, stop the new job, keep the newest user state, restore the verified root, environment and matching agent configuration, rebuild the app there and reload only that job. Avoid restoring stale snapshots over newer imports.

## Troubleshooting

| Observation | What to check |
|---|---|
| Offline · Last known list | Confirm the phone is awake and on the same Wi-Fi. Check the existing trust relationship and Network visibility. Retry Refresh. |
| No successful scans | Inspect state/paused, destination availability, state/import.log and state/agent-error.log locally. Confirm the active user job and last exit. |
| Import waits or stops | Check queue, free space, recording age, source changes, MoviePro marker and filesystem hard-link support. Leave .incoming intact for resumption. |
| Black frame or stalls | Check native codec support, Wi-Fi throughput, current transfers and helper status. Check for Ready, verify the temporary file and compare local playback. A partial should resume when Wi-Fi returns. |
| Delete unavailable or uncertain | Check connection, active transfer, current version and queue. Refresh and inspect on the phone before any new user decision. |
| History shows moved media | Check the original destination, historical Trash mapping and volume mounts. Do not reset the database or start a bulk reimport. |
| Wrong app paths | Compare TakePortProjectRoot, the rendered plist, the live job and .venv/bin launchers. Rebuild and reload via the relocation procedure. |

## Updating an existing installation

Finish active work and quit the client. Unload the user job using step 3 above. Review the proposed changes and any migration notes before updating the checkout. Keep device.json, state/ and the import destination. Reinstall the pinned dependencies, run the tests and rebuild. Compare the new agent configuration and follow steps 5 and 6 above. Never run the fresh installer over an existing plist.

### Upgrading the iPhone receiver

The Mac build and iOS installation are separate. For resumable locked delivery use Mac 1.6 or newer with receiver 1.4 (build 5) or newer. Earlier build 4 supports locked single-payload transfers. Before quitting the Mac client, resolve any **Unconfirmed** items with **Check**. Mac 1.6 saves queued rows locally. Finish the previous version’s in-memory queue before upgrading.

Follow the [iPhone setup](../ios/README.md#install-on-iphone) with the existing signing team and bundle identifier. Keep the private team setting in the ignored local configuration. For a manual upgrade, disable the renewal job first, install the new build, then run renewal setup again with its exact signed artifact. The worker keeps the version selected at setup. Verify add-only Photos access and wireless pairing in Device Hub. After a reboot unlock the phone once. Verify delivery with an approved test file and a matching save receipt. The local doctor checks the Mac installation and does not validate signing on the phone.

## Stop or uninstall

If enabled, [stop the renewal job](#optional-receiver-renewal) separately. Quit the app and let active imports finish. Verify the label and paths with launchctl print before unloading the user job.

```sh
launchctl bootout "gui/$(id -u)/com.danial.iphone-import"
```

To keep it stopped after login, move only the matching plist in ~/Library/LaunchAgents to the Trash. Move ~/Applications/TakePort.app to the Trash if removing TakePort. Keep the checkout until you decide what to do with private history, settings and pending selections. Removing the checkout discards that profile. It can also contain source edits. Never remove ~/Movies/iPhone or the custom destination as part of uninstall. Those are the user's recordings.

The temporary cache is under the current user's DARWIN_USER_TEMP_DIR in com.danial.takeport.previews. Inspect it only after both the app and job have stopped. macOS may reclaim temporary data. If you uninstall before the next login, the TakePort scanner will no longer run its boot cleanup.

## Optional receiver renewal

Use this only for a development receiver installed with Xcode automatic signing on one paired iPhone. The user must be signed in on this Mac. Use a reviewed checkout with a matching installed iPhone build. Run the following from the checkout, replacing the example path with the exact signed iPhone app used for that installation.

```sh
.venv/bin/python tools/renew_receiver.py --enable "/path/to/Debug-iphoneos/TakePort.app"
.venv/bin/python tools/renew_receiver.py --status
launchctl print "gui/$(id -u)/com.danial.takeport.renew"
```

To locate the signed app, open the iPhone target’s build products in Xcode and choose the device build you installed. Use the app bundle in the iPhone build products folder. The Mac app and simulator build cannot serve as the baseline.

Setup reads the expiry from the supplied signed app, verifies the configured phone, bundle, team and installed version, and pins the installation URL by hash. Device inventory cannot independently read the embedded expiry. Supply the right artifact even if two builds have the same version number. The local team file should contain only the DEVELOPMENT_TEAM assignment. Setup snapshots tracked iOS build inputs from the working tree and the ignored team setting. Check the source before opting in. Rerun setup after manually installing a new version. A changed or missing installation blocks replacement. Add `--now` at setup only for an intentional early renewal test.

With the paired iPhone available, run `tools/CheckSigning.command` to build and sign a local copy with Xcode. This does not install the copy or update the recorded expiration. Review any Keychain request on the Mac itself. Repeat the check to distinguish a one-time approval from reusable access. Never paste passwords into the terminal or send them to a maintainer.

The separate login LaunchAgent runs at load and every three hours. The Mac must be awake, logged in and online during at least one check in the final 72 hours. Keep the configured phone paired and reachable over Wi-Fi, without a cable. Xcode must be signed in and able to use its key in the login keychain. macOS may request permission. A persistent grant to codesign applies to other uses of that key too. No password is stored by TakePort. Apple may require renewed login or new agreements.

Only stale Xcode-managed Personal Team profiles for this precise app, team and single device are held aside during a build. The worker restores them on exit or at the next start after an interruption. Avoid concurrent manual builds of this target. It requests automatic provisioning, checks the signature and requires a strictly later expiry outside the renewal window. It installs in place without launching the app or writing to Photos. Busy senders and staged files defer installation. Inspect orphan jobs using the receiver guide before intervening. A pending build can be reused on retry. A lost installation acknowledgement followed by an unexpected installation URL requires manual verification.

The status command reports the last check, the last successful renewal when known, the next window and expiration in local time. It reads the local record without contacting the phone. Check the job separately with the launchctl command above.

| Result | Next step |
|---|---|
| Configured | The baseline is recorded. Check that the login job loaded. |
| Current | No renewal is due. This check skips the phone. |
| Renewed over Wi-Fi | The installer acknowledged the receiver and a second inventory matched. |
| Device unavailable or busy | Keep both devices on Wi-Fi, disconnect the cable and let transfers finish. The job retries at the next interval. |
| Signing failed or timed out | Check the Xcode account and Keychain locally. Run the signing check when no installation is pending. |
| Installation changed | Verify the installed app and its matching artifact before repeating setup. |

The worker requests a macOS notification when failures persist within 36 hours of expiry, at most once per 12 hours. Notification display depends on local settings. Inspect the private state/renewal/last-build.log for signing errors. Never publish local status, logs, profiles, builds, snapshots or agent files. If signing has expired, try the worker while connected. If needed, reinstall from Xcode with the same account and run setup again. Avoid uninstalling the app.

To disable, wait until the worker is idle, then unload and move only this job out of the login directory.

```sh
job="$HOME/Library/LaunchAgents/com.danial.takeport.renew.plist"
launchctl bootout "gui/$(id -u)" "$job"
mv "$job" state/renewal/disabled.plist
```

This leaves the camera scanner, phone app and media intact.

## Diagnosing transfers in 1.6

Open Health and choose Run Diagnostics. A cached paired device can remain listed when the app inventory is unreachable. Check Finder discovery for camera imports separately from Device Hub for sending. The inbox check never requests Photos access. A live save receipt is required for delivery confirmation.

Use Transfer recovery to resume or discard only eligible staging. If renewal is waiting for a partial, finish the send or explicitly discard that upload. Resolve pending saves using Check. Never remove a working claim to force a retry. Use Renew Now only after verifying the configured baseline and when the sender is idle. A failed early attempt leaves the normal schedule in place.

## Review browser in 1.7

Upgrade the Mac app with the normal build procedure. The scanner, phone receiver and signing job need no migration. Preserve private state, including clip-reviews.json. A missing file starts with empty reviews. If a review warning appears, quit the Mac client and preserve the original before any repair. Check permissions and free space. Restore a known good private copy if available.

If a thumbnail is missing, check for Ready or On Mac, file availability, matching size, video stream and codec support. Both media tools must be executable. The decoder searches /opt/homebrew/bin, /usr/local/bin and /opt/local/bin. Missing HDR or Log tags leave that label blank. For a disabled batch action, check Wi-Fi, active filters, saved files, existing requests and rejection marks.

## File management in 1.8

Build from the checkout root and upgrade the Mac client, scanner, preview worker and sender together while idle. Keep the existing receiver and renewal installation. Preserve all private state, especially the queue, sent.sqlite, history.sqlite, management.json, transfer-hold and outgoing journal. No manual database migration is needed.

- On demand leaves existing complete previews available. Over limit means one clip cannot fit or protected files occupy the budget. Increase the limit, release priority or import directly. On low space, free storage on the relevant volume. Clearing previews pauses buffering to avoid an immediate refill.
- If a template is invalid, correct it in Settings. If the file itself cannot be read, quit the client, preserve the original privately and restore a valid snapshot. Do not discard requests.
- A Duplicate badge refers to a matching prior Mac copy. Reused entries share the same destination. Use History to inspect it. A duplicate send refers to a past confirmed receipt, even if a user later removed that photo. Use Send Again only when another save is intended.
- Pause Transfers is independent of Pause Buffering. Resume Transfers restores scanner eligibility. Outbound jobs wait for explicit action. Closing the window stops background preview preparation. Open the window again to restart it.

## Shared files in 2.0

Install both targets as one signed iPhone app and repeat the renewal setup with that build. The worker verifies both signatures, matching app versions, bundle identifiers and provisioning scopes. It schedules against the earlier expiration. Keep both targets and the extension plist in the private source snapshot. Run --test-signing after a local upgrade to validate the pinned build without reinstalling.

- Diagnose Camera access separately from the receiver in Health. If Finder drops its Wi-Fi entry, Shared can still use the paired Device Hub. Refresh after discovery returns. A camera scan requires the Finder network entry even if a Shared or Photos transfer succeeded.
- Device Hub copies whole files. Allow space for a temporary upload snapshot or two download copies plus the normal reserve. Progress and pause apply between operations. If a partial exists, reconnect Finder and resume the same job. Recheck the listing after a route change if timestamps differ.
- For an absent Shared directory, open TakePort on iPhone, then refresh on Mac. If the share sheet asks for access again, select On My iPhone → TakePort → Shared. Only the marked folder is accepted.
- For a missing Finder service, verify NSRequiredContext declares FilePath and run the doctor. Open the rebuilt app once. Check System Settings → Keyboard → Keyboard Shortcuts → Services under files and folders.
- When confirmation times out, leave the same file in place, open the receiver and use Resume. Check the destination before starting a new job. To avoid stranding a partial, finish interrupted jobs before removing a row, moving the destination or changing phones. Hidden files in Shared are transfer state. Avoid manual cleanup during active or uncertain work.
- A queue tied to another phone stays protected. Restore the original configuration before resolving pending work. Do not copy queue files or receipts into support reports.

## Editing in 2.1

Upgrade the Mac app with build.sh. Keep the 2.0 receiver, its signing snapshot and existing transfer state. Confirm ffmpeg and ffprobe are installed, including the prores_ks encoder. No additional network service is required. Final Cut Pro is optional for generating the XML.

- For Preview required, let the temporary clip finish buffering. Under a small cache budget, import the desired originals first. If a clip changes during export, refresh and check the source. Never modify History to force a match.
- For insufficient space, reduce the selection or skip proxies. ProRes may require considerably more storage than the originals. The worker leaves 15 GiB free and uses a separate staging folder under Edits. Quit only after export finishes or cancellation is acknowledged. A hard crash can leave an unpublished hidden directory. Inspect it privately before cleanup.
- Automatic proxies require the main window and a new camera import after opt-in. Transfers on hold defer new automatic work. If an automatic job fails, fix the cause and choose Retry Auto Proxy. Use Edit… for previously imported clips. Completed exports survive preview cleanup.
- For offline media after a move, relink original and proxy media in Final Cut Pro. An XML file references local paths. Share media and metadata only with intended collaborators. Verify the timeline, color and audio in the editor, especially with variable frame rates, HDR or unusual timecodes.
