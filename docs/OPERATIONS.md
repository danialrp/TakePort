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

The Mac build and iOS installation are separate. For locked delivery, use Mac 1.5 with iOS receiver 1.3 (build 4) or a compatible newer build. Before quitting the Mac client, resolve any **Unconfirmed** items with **Check**. The queue and its job IDs are held in memory.

Follow the [iPhone setup](../ios/README.md#install-on-iphone) with the existing signing team and bundle identifier. Keep the private team setting in the ignored local configuration. Rebuild and reinstall before a development profile expires. Verify add-only Photos access and wireless pairing in Device Hub. After a reboot unlock the phone once. Verify delivery with an approved test file and a matching save receipt. The local doctor checks the Mac installation and does not validate signing on the phone.

## Stop or uninstall

Quit the app and let active imports finish. Verify the label and paths with launchctl print before unloading the user job.

```sh
launchctl bootout "gui/$(id -u)/com.danial.iphone-import"
```

To keep it stopped after login, move only the matching plist in ~/Library/LaunchAgents to the Trash. Move ~/Applications/TakePort.app to the Trash if removing TakePort. Keep the checkout until you decide what to do with private history, settings and pending selections. Removing the checkout discards that profile. It can also contain source edits. Never remove ~/Movies/iPhone or the custom destination as part of uninstall. Those are the user's recordings.

The temporary cache is under the current user's DARWIN_USER_TEMP_DIR in com.danial.takeport.previews. Inspect it only after both the app and job have stopped. macOS may reclaim temporary data. If you uninstall before the next login, the TakePort scanner will no longer run its boot cleanup.
