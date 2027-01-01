<p align="center">
  <img src="design/TakePort.png" width="104" alt="TakePort clapperboard with a Wi-Fi play symbol">
</p>

<h1 align="center">TakePort</h1>
<p align="center"><strong>Fast, easy file transfers between iPhone and Mac over Wi-Fi.</strong><br>By <a href="https://github.com/danialrp">Danial Panah</a></p>

[![macOS checks](https://github.com/danialrp/TakePort/actions/workflows/macos.yml/badge.svg)](https://github.com/danialrp/TakePort/actions/workflows/macos.yml)

TakePort lets you browse files on a paired iPhone from your Mac and save the ones you want directly to Finder. Once you’ve set up Wi-Fi pairing, you can manage transfers from the Mac without opening the iPhone share sheet.

**Optimized for large files.** TakePort resumes interrupted transfers, reuses verified previews to avoid downloading the same file twice, and checks the completed copy against the original.

## Current support

The first release focuses on video. You can transfer recordings **from iPhone to Mac** and use the saved files in Final Cut Pro or another editor.

| iPhone apps | File types | Destination |
|---|---|---|
| MoviePro and Final Cut Camera | MOV, MP4, M4V, MXF | A Finder folder of your choice, organized by app |

The goal is to make Wi-Fi file transfer easy across more iPhone apps and file types. **Forks and contributions are welcome.** [Suggest an app or format](https://github.com/danialrp/TakePort/issues/new) or [help add support](CONTRIBUTING.md).

[Screenshots](#screenshots) · [Install](#install) · [Use TakePort](#use-takeport) · [How it works](#how-it-works) · [Troubleshooting](#troubleshooting) · [Contribute](#contribute) · [Developer guide](#developer-guide)

## Screenshots

**Browse takes over Wi-Fi.** Check which clips are ready, follow buffering progress and see where each camera app’s imports will go.

![TakePort on macOS showing six MoviePro and Final Cut Camera clips, preview progress and save locations](docs/TakePort.png)

**Preview before importing.** Open a ready clip, review it in the built-in player and choose **Import to Mac** to keep a copy.

![TakePort playing a sample sunset clip from the preview cache with Import to Mac and Delete from iPhone controls](docs/Preview.png)

*Captured in TakePort on macOS using a demo library, sample folders and a synthetic video.*

## Before you install

- **Scope** · TakePort reads the shared Documents directories exposed by the two supported camera apps. This version expects **both apps** to be installed and accessible. If either scan fails, the combined list stays at the last good snapshot. TakePort cannot browse the entire Files app, Photos library, iCloud Drive or arbitrary private app containers.
- **Wi-Fi only** · The scanner, previews, imports and deletions require the configured device's Network transport. Initial Finder pairing may require a cable. TakePort never falls back to USB.
- **Temporary downloads** · Opening the window starts downloading full-size previews, newest first. Manual mode controls permanent imports. It does not turn off the preview cache. Allow space for the recordings plus a 15 GiB free-space reserve. Large libraries can use substantial disk space and Wi-Fi bandwidth.
- **Permanent deletion** · A confirmed **Delete from iPhone** removes the original even when there is no saved Mac copy. TakePort has no undo. It never automatically deletes originals.

## Install

This is a **source build**. The signed local client uses the Python helpers in your checkout. Choose a permanent, private location on a Mac you control.

| Requirement | Details |
|---|---|
| Mac | macOS 14 or newer. See [validation](VALIDATION.md) for test scope and limitations. |
| Build tools | Xcode Command Line Tools, Git, Swift, Homebrew, uv and FFmpeg. The importer expects `/opt/homebrew/bin/ffprobe`. |
| iPhone | An unlocked, trusted device on the same Wi-Fi during setup. Both camera apps need to expose their Documents directories. |
| Storage | A writable destination with hard-link support, such as APFS. Keep at least 15 GiB free after the next transfer. |

### 1. Prepare the Mac and iPhone

If the Apple developer tools are missing, run `xcode-select --install` and finish the installer. Install [Homebrew](https://brew.sh/) if needed. Then run the following in Terminal.

```sh
brew install uv ffmpeg
swiftc --version
/opt/homebrew/bin/ffprobe -version
```

If Wi-Fi pairing is already set up, disconnect the cable and check that the iPhone is visible in Finder. Otherwise, connect your own iPhone once, unlock it and complete the trust prompts. Select the device in Finder, open **General**, enable **Show this iPhone when on Wi-Fi** and apply the setting. Disconnect the cable and keep both devices on the same Wi-Fi. [Apple's Finder setup guide](https://support.apple.com/en-gb/guide/mac-help/mchlada1d602/mac)

### 2. Clone and install dependencies

Run the remaining commands as your normal macOS login user. Keep this Terminal session in the project root.

```sh
umask 077
mkdir -p "$HOME/Developer"
git clone https://github.com/danialrp/TakePort.git "$HOME/Developer/TakePort"
cd "$HOME/Developer/TakePort"
mkdir -p state "$HOME/Movies/iPhone"
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
uv pip check --python .venv/bin/python
```

### 3. Configure one trusted iPhone

Make only the intended paired iPhone visible over Wi-Fi. The first command checks connectivity without changing the profile. The second creates a private, Git-ignored `device.json` with the discovered identifier. It refuses to overwrite an existing profile or choose between multiple devices.

```sh
.venv/bin/python tools/configure.py --check
.venv/bin/python tools/configure.py
```

If discovery fails, follow [Troubleshooting](#troubleshooting) before installing the service. The [example profile](device.example.json) shows the schema and intentionally contains no identifier.

### 4. Build, install and open

The build writes `~/Applications/TakePort.app`. It replaces an existing TakePort build there. The installer creates a login agent for the current user, starts the first scan and schedules checks every 20 seconds. Run the installer only once per profile.

```sh
zsh build.sh
.venv/bin/python install_agent.py
open "$HOME/Applications/TakePort.app"
```

Click **Refresh**, wait for the first scan, then run `.venv/bin/python tools/doctor.py` from the checkout. Confirm **Connected via Wi-Fi**, **Manual mode**, and the two save locations. The doctor's local checks and a successful phone scan are separate checks.

> Keep the checkout and `.venv` in place. The app is signed locally and is not notarized. The generated ZIP contains a client configured for the build machine. Build locally on each Mac.

## Use TakePort

| Goal | Action |
|---|---|
| Find a take | In **On iPhone**, select the source app or type part of a filename in **Search clips**. Recording time determines the order. |
| Review before importing | Click **Preview** to prioritize a clip. Playback starts muted once the complete file passes verification. Seek, unmute or go full screen using the native controls. Ready clips can play offline. |
| Save one clip | Choose **Import** in the list or **Import to Mac** in the player. **Cancel** withdraws a queued manual request. A partial can remain for resumption. |
| Find an import | Open **History → Details** for the recorded path, connection and time. Use **Show in Finder** for a file that still exists. |
| Change the destination | Use **Change folder…**. TakePort creates a subfolder per camera app for future imports. Earlier imports stay where they were saved. |
| Import future recordings | Check **Auto-import new clips**. Only new, previously unimported versions created from that time qualify. The login agent continues while the window is closed. Unchecking it preserves explicit requests. |
| Discard a take | Use the red trash control or **Delete from iPhone…** in the player. Verify the app, name, size and device path. **Cancel** is the default. The Mac import stays intact. |

The default folders are `~/Movies/iPhone/MoviePro` and `~/Movies/iPhone/Final Cut Camera`. A duplicate filename with different content gets a numbered suffix.

### Preview status

**Waiting → Connecting → Buffering → Verifying → Ready** shows the normal sequence. The header reports ready count, progress and buffered bytes. Selecting a different clip prioritizes it and preserves the earlier partial. Imports take priority over preview transfers.

A verified preview plays from a temporary local file. Quitting the app stops the preview worker. Reopening it can reuse files from the current boot. The scanner or app clears earlier boot sessions on the next run. Deleting an original removes its preview. A successful scan clears obsolete versions. Temporary files can disappear and are unsuitable as backups.

## How it works

```mermaid
flowchart LR
    P[Paired iPhone] -->|Wi-Fi| S[Scanner and importer]
    P -->|Wi-Fi| W[Preview worker]
    S --> C[Catalog and SQLite history]
    C --> U[SwiftUI window]
    W --> T[Verified temporary file]
    T --> V[AVPlayer]
    S -->|Manual or opted-in import| M[Finder folders]
    U -->|Confirmed single deletion| D[Deletion helper]
    D --> P
```

The Python helpers use [pymobiledevice3](https://github.com/doronz88/pymobiledevice3) and the iPhone's House Arrest and AFC services. The scanner recognizes nonempty MOV, MP4, M4V and MXF files. Playback depends on AVPlayer codec support. A version identifier ties each selection to its device, app, path, size and timestamps.

The importer can reuse a complete preview after checking it against the phone. It checks byte count, compares the AFC checksum, validates video metadata with ffprobe and records a SHA-256 digest in SQLite. It publishes completed files without overwriting different content. A deletion is a separate, immediate, single-file operation. It checks identity and verifies absence afterward. An uncertain deletion is never automatically retried.

## Troubleshooting

| Symptom | Check |
|---|---|
| **Offline** or no phone | Unlock the phone, verify Finder Wi-Fi visibility without the cable and run `.venv/bin/python tools/configure.py --check`. Only one Network device should be visible during setup. |
| **Check failed** or empty list | Check both camera apps, shared Documents access, an available destination, and the private log under **View log**. |
| **Paused** or **Low space** | Let active imports finish and check free space on both the startup volume and destination. |
| A preview takes time | The first playback waits for a full download. Check the percentage and verify that the network stays connected. |
| Delete outcome is uncertain | Refresh and inspect the phone before deciding what to do next. Do not automatically send another request. |
| Moved checkout or missing service | Run the doctor, then follow [operations and recovery](docs/OPERATIONS.md). |

## Contribute

Which files would you like to move over Wi-Fi next? We may add more apps and formats in future releases. You can help shape what comes next.

- [Open an issue](https://github.com/danialrp/TakePort/issues/new) with the app name, file extension and the workflow you want to support. Use a fictional filename and keep personal files private.
- [Fork TakePort](https://github.com/danialrp/TakePort/fork) to try a new file type, add an app that exposes shared documents, or improve transfer speed and reliability.
- [Send a pull request](https://github.com/danialrp/TakePort/compare) with a small, testable change. See the [contribution guide](CONTRIBUTING.md) for examples and checks.

## Developer guide

For an isolated test checkout, install the development requirements after step 2. No phone, real profile, login agent or live deletion is needed for the automated suite.

```sh
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python -m unittest -v
swiftc -parse-as-library -warnings-as-errors -typecheck Panel.swift -framework AVKit
```

| Documentation | Contents |
|---|---|
| [AGENTS.md](AGENTS.md) and [CLAUDE.md](CLAUDE.md) | Agent onboarding, code ownership, safe changes and handoff |
| [Product specification](specs/PRODUCT.md) · [Data contracts](specs/CONTRACTS.md) | Acceptance criteria, device identity, state and helper interfaces |
| [Architecture](docs/ARCHITECTURE.md) | Transfer, verification, cache lifecycle and deletion boundaries |
| [Operations](docs/OPERATIONS.md) | Installation, upgrade, relocation, rollback, stopping and uninstalling |
| [Testing](docs/TESTING.md) · [Validation](VALIDATION.md) | Reproduction steps, test scope and measured playback results |
| [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) | Review expectations and safe reporting |

**Privacy** · Never commit or attach your device profile, pairing records, private logs, recordings, generated builds or runtime state. Review the source before installing a login agent or pulling changes into a live checkout.
