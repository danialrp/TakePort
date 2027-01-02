<p align="center">
  <img src="design/TakePort.png" width="104" alt="TakePort clapperboard with a Wi-Fi play symbol">
</p>

<h1 align="center">TakePort</h1>
<p align="center"><strong>Fast, easy file transfers between iPhone and Mac over Wi-Fi.</strong><br>By <a href="https://github.com/danialrp">Danial Panah</a></p>

[![macOS checks](https://github.com/danialrp/TakePort/actions/workflows/macos.yml/badge.svg)](https://github.com/danialrp/TakePort/actions/workflows/macos.yml)

Exchange files with your iPhone, import camera clips into Finder or send media to iPhone Photos over Wi-Fi. After [one-time setup](ios/README.md#install-on-iphone), select files on your Mac and click **Send to iPhone**. The iPhone can stay locked.

**Large camera imports.** TakePort resumes interrupted downloads, reuses verified previews and checks the completed copy against the original.

## New in 2.1 · Prepare for editing

This Mac update works with the existing TakePort 2.0 iPhone app. Editing runs locally on a complete preview or a verified import. The phone original stays intact. A temporary preview still transfers the entire clip over Wi-Fi.

1. In **On iPhone**, open **Preview** or **Play**. Position the playhead and click **Set In** or **Set Out**. The frame buttons step backward or forward. **Play Range** previews your selection. **Reset** clears only the trim.
2. Press **M** to mark a moment. Click the pencil or a marker name to edit its label. Click its time to seek. Ratings, marker names and ranges survive relaunch.
3. Choose **Import Trim** to save only the marked range as ProRes 422 with PCM audio when present. A trimmed master can be larger than compressed camera footage. **Import Full Clip**, the **I** shortcut and normal batch imports still preserve the full original.
4. To prepare a project, select one or several ready clips, then click **Edit…**. Choose **Final Cut Pro**, name the project and confirm **Export Project**. The list shows the timeline order and the range for each clip. To use a previous import, choose **History → Details → Prepare for Editing…**.
5. The result appears under **Edits** inside your Mac import destination. **Show in Finder** opens the folder. **Open in Final Cut Pro** passes TakePort.fcpxml to an installed copy of Final Cut Pro. You can also use **File → Import → XML** there. Keep the Media and Proxies folders in place. If you move them, relink the media.

The export includes an event and a sequential project. Favorites and rejections become ratings. Stars become searchable keywords such as “TakePort 4 of 5”. Named markers are positioned relative to each exported range. Explicitly selected rejected clips are included in the project with their reject rating. Untrimmed files are copied byte for byte. Trimmed clips are rendered. Turn off **Include half-size ProRes Proxy media** to skip proxies, or choose **Proxies only** for full-length proxy files without XML.

**Auto Proxy** is off by default. Turn it on to generate half-resolution ProRes Proxy files for new camera imports and for **Import Trim**. Leave the main window open for automatic processing. Previously imported clips stay untouched. **Cancel** stops the current export and **Retry Auto Proxy** resumes queued automatic work after a failure. Each completed export gets its own folder. See [editing recovery](docs/OPERATIONS.md#editing-in-21) and [validation limits](VALIDATION.md).

## New in 2.0 · Shared files

Install TakePort 2.0 or later on Mac. Install TakePort 2.0 on iPhone and open it once. Use the same paired Wi-Fi connection as camera imports. Shared is an exchange folder. Each transfer copies selected files and leaves the originals in place.

| Task | Steps |
|---|---|
| Mac to iPhone Files | Open **Files** on Mac. Drop one or more files, or click **Choose Files…**. Review the queue and click **Start Transfers**. Look in **Files → Browse → On My iPhone → TakePort → Shared**. |
| Finder shortcut | Select files, right-click and choose **Send via TakePort** (sometimes under **Services**). This opens the Files queue for review. Click **Start Transfers** when ready. |
| From another iPhone app | Share file attachments to **TakePort → Save to Shared**. The first time, select **On My iPhone → TakePort → Shared** when asked. You can also use **Files → Add Files…** inside TakePort or copy into Shared with Apple Files. |
| iPhone to Mac | In the Mac **Files** tab, click **Refresh**, select items, click **Queue Downloads** and then **Start Transfers**. **Open in Finder** opens the Shared folder under your current Mac import destination once created. |

PDFs, archives, audio, images, videos and other regular files keep their original bytes. Zip folders first. Hidden files, links and subfolders are excluded. Same-name conflicts get a numbered copy when the contents differ. **Pause** keeps partial data. **Resume** checks it before continuing. Removing a queue entry only clears its local record. Finish pending jobs before clearing them.

If Finder loses sight of the phone, **Files** can use Device Hub over the same paired Wi-Fi connection. This backup route checks whole files and can take longer. Pause takes effect between copies. Partial transfers started through Finder still need Finder for byte-level resume. Camera access uses Finder independently.

Dropping only supported media outside **Files** opens the Photos queue. Dropping mixed file types or using the Finder service prepares a Files transfer. Sending an image to Shared leaves it in Files. To save it in the gallery, use **Send to iPhone** instead. [Setup and recovery](ios/README.md#shared-files)

## New in 1.8 · File management

Use **Settings** (gear icon or ⌘ comma) to manage local storage and new imports. The original app folders and filenames remain the defaults.

- **Smart Cache** lets you choose 10, 25, 50 or 100 GB, or keep No limit. Preload all clips, a number of recent clips, or only requested previews. Click **Apply Settings**. Right-click a clip and choose **Buffer First** to pin its priority. An open preview takes precedence. Selecting **Newest first** removes the pin.
- **Pause Buffering** keeps partial files. **Resume Buffering** continues them. **Clear Cache** asks for confirmation, pauses buffering and clears eligible temporary media. It leaves Mac imports, iPhone originals, active previews and queued import sources alone. Ready previews still play while paused. Import can continue from partial preview bytes after checking the overlap and validating the final file.
- **Duplicate detection** compares the content of ready previews with previous Mac imports, including files with different names. The Duplicate label is advisory. Import verifies the match again. Enable **Reuse identical Mac copies across folders** to keep one existing copy and two History entries pointing to the same file. Moving that copy affects both entries. By default each requested destination is honored.
- **Send to iPhone** skips a matching file previously confirmed saved to Photos by this Mac for the configured phone since 1.8. Use **Send Again** for another copy. This history survives Clear Queue and cannot see deletions in Photos. Earlier sends and files saved by other apps are outside this check.
- **Smart Organization** generates folder and filename patterns with `{project}`, `{date}`, `{app}`, `{name}` and `{take}`. Choose **Project & date** for `{project}/{date}/{app}/Take-{take}` with the original extension, or **Original names** to restore the previous layout. A blank folder pattern saves directly under the destination. Take numbers are global on this installation, starting at 001 for new assignments. Existing files stay in place.
- **Menu bar** shows connection, available iPhone and Mac destination space, preview usage, pending requests, transfer rates and remaining signing time. Use the clapperboard to open TakePort, choose files, pause or resume transfers and open Settings. The same panel is available beside the app name. Closing the main window leaves the menu available until Quit. A pause takes effect at a safe checkpoint. Published saves may finish. Resume restores camera transfers. Click Send or Resume explicitly for outbound jobs.

[Cache and duplicate troubleshooting](docs/OPERATIONS.md#file-management-in-18)

## New in 1.7 · Review your takes

Open **On iPhone** and choose Grid or List. The Mac remembers the layout. When a full preview or Mac copy is available, move across the thumbnail to skim ten positions. Duration, dimensions, frame rate, codec and bitrate come from the file. HDR and Log labels require explicit metadata. You can still select and import while previews are preparing.

Click a clip to select it. Use **⌘ click** to toggle, **Shift click** for a range or the circle on each card. **Import Selected** queues eligible clips from the selection. **Import Favorites** uses all favorites matching your current app, search and review filters. Both skip rejected, saved and already queued clips. For example, favorite three takes and filter by MoviePro to import just the MoviePro favorites.

| Shortcut | Action |
|---|---|
| Space | Open a preview or pause and resume playback |
| ← / → | Previous or next visible take, including in the player |
| F / X | Toggle favorite or reject. Reject keeps the file. Press X again to restore. |
| 1–5 / 0 | Rate or clear the rating |
| M | Add a marker at the playhead. Click its timestamp to jump back or its × to remove it. |
| I | Import eligible selected takes or the current preview |
| ⌘ A / Esc | Select all visible clips, clear selection or dismiss the player |

Use the keyboard button for a reminder. F, X and ratings apply to the selection in the browser and the current clip in the player. Review marks stay on this Mac. They do not cancel pending requests, modify originals or change the automatic import setting. For selective imports, keep **Auto-import new clips** off. Trash is disabled during multi-selection.

## Transfer recovery introduced in 1.6

- **Keep your send queue.** Quit or restart the Mac and return to the same selection. A restored queue waits for your explicit action.
- **Resume large uploads.** With receiver 1.4 and Device Hub, Pause stops at a segment boundary. Resume skips complete segments of the unchanged file. The receiver verifies the assembled video or photo before saving.
- **Track transfers.** See estimated speed and remaining time as bytes arrive. A short transfer can finish before a second sample. Photos verification and saving are separate from upload time.
- **Open Health.** Check camera access, paired Wi-Fi, Device Hub, receiver build, signing and renewal. Use **Run Diagnostics** to refresh. Review unfinished uploads in **Transfer recovery**. **Renew Now** requires an existing [renewal setup](docs/OPERATIONS.md#optional-receiver-renewal) and confirmation.

Upgrade the [receiver](ios/README.md) to 1.4 or newer for segmented transfers and recovery. Older receivers retain their earlier send behavior.

## Current support

**iPhone → Mac** · Import camera recordings for Final Cut Pro or another editor.

**Mac → iPhone** · Drop photos or videos into the Mac window, review the queue and send them one at a time to Photos. This direction requires [TakePort for iPhone](ios/README.md), a separate native iOS 17+ build with add-only Photos permission. With TakePort 2.1 on Mac and 2.0 on iPhone and Xcode Device Hub, the iPhone can stay locked after [one-time setup](ios/README.md#locked-delivery). See [device tests](VALIDATION.md).

| iPhone apps | File types | Destination |
|---|---|---|
| MoviePro and Final Cut Camera | MOV, MP4, M4V, MXF | A Finder folder of your choice, organized by app |
| TakePort 2.0 for iPhone | Regular files in both directions | iPhone Shared or Mac Shared |
| TakePort for iPhone | JPG, JPEG, PNG, GIF, HEIC, HEIF, MOV, MP4, M4V | iPhone Photos, subject to codec support |

The goal is to make Wi-Fi file transfer easy across more iPhone apps and file types. **Forks and contributions are welcome.** [Suggest an app or format](https://github.com/danialrp/TakePort/issues/new) or [help add support](CONTRIBUTING.md).

[Screenshots](#screenshots) · [Install](#install) · [Use TakePort](#use-takeport) · [How it works](#how-it-works) · [Troubleshooting](#troubleshooting) · [Contribute](#contribute) · [Developer guide](#developer-guide)

## Screenshots

**Browse takes over Wi-Fi.** Check which clips are ready, follow buffering progress and see where each camera app’s imports will go.

![TakePort on macOS showing six MoviePro and Final Cut Camera clips, preview progress and save locations](docs/TakePort.png)

**Preview before importing.** Open a ready clip, review it in the built-in player and choose **Import to Mac** to keep a copy.

![TakePort playing a sample sunset clip from the preview cache with Import to Mac and Delete from iPhone controls](docs/Preview.png)

*Captured in TakePort on macOS using a demo library, sample folders and a synthetic video.*

## Before you install

- **Camera imports** · TakePort reads the shared Documents directories exposed by the two supported camera apps. This version expects **both apps** to be installed and accessible. If either scan fails, the combined list stays at the last good snapshot. TakePort cannot browse the entire Files app, Photos library, iCloud Drive or arbitrary private app containers.
- **Wi-Fi only** · Camera operations use the configured phone’s Network transport. Sending prefers [Xcode Device Hub over Wi-Fi](ios/README.md#locked-delivery) for the same paired iPhone. Camera discovery may independently show Offline. Initial Finder pairing may require a cable. TakePort never falls back to USB.
- **Temporary downloads** · Opening the window starts downloading full-size previews, newest first. Manual mode controls permanent imports. It does not turn off the preview cache. Allow space for the recordings plus a 15 GiB free-space reserve. Large libraries can use substantial disk space and Wi-Fi bandwidth.
- **Permanent deletion** · A confirmed **Delete from iPhone** removes the original even when there is no saved Mac copy. TakePort has no undo. It never automatically deletes originals.

## Install

This is a **source build**. The signed local client uses the Python helpers in your checkout. Choose a permanent, private location on a Mac you control.

| Requirement | Details |
|---|---|
| Mac | macOS 14 or newer. See [validation](VALIDATION.md) for test scope and limitations. |
| Build tools | Xcode Command Line Tools, Git, Swift, Homebrew, uv and FFmpeg. The importer expects `/opt/homebrew/bin/ffprobe`. |
| iPhone | An unlocked, trusted device on the same Wi-Fi during setup. Both camera apps need to expose their Documents directories for the camera library. |
| Send to Photos | Full Xcode, iOS 17 or later, Developer Mode and a signed [iPhone receiver](ios/README.md). Locked delivery uses Xcode Device Hub. |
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

### 5. Enable Shared and Photos

For Shared or Photos transfers, [install the iPhone app](ios/README.md#install-on-iphone) with your own signing team. Only sending to the gallery needs add-only Photos permission. Pair the device in Xcode and disconnect the cable. Unlock the phone once after each reboot. You can skip this step if you only import clips.

### Keep the iPhone receiver signed (optional)

With a free Personal Team, the receiver needs a new provisioning profile every seven days. [Enable automatic renewal](docs/OPERATIONS.md#optional-receiver-renewal) once using the signed iPhone app you installed. A separate Mac login agent checks every three hours. Starting three days before expiry it can sign and reinstall the same receiver over paired Wi-Fi, even with the Mac app closed. Leave the Mac awake and signed in, Xcode online and the iPhone reachable during that window. Account or Keychain prompts may need your attention.

After setup, check the recorded expiry and the next renewal window from the project folder.

```sh
.venv/bin/python tools/renew_receiver.py --status
```

## Use TakePort

| Goal | Action |
|---|---|
| Send to Photos | Allow add-only Photos access once on iPhone. On Mac, drop supported media onto any tab except **Files** or use **Send to iPhone → Choose Files…**. Click **Send to iPhone** and wait for **Saved to Photos**. See [setup and recovery](ios/README.md). |
| Find a take | In **On iPhone**, select the source app or type part of a filename in **Search clips**. Recording time determines the order. |
| Review before importing | Click **Preview** to prioritize a clip. Playback starts muted once the complete file passes verification. Seek, unmute or go full screen using the native controls. Ready clips can play offline. |
| Save one clip | Choose **Import** in the list or **Import to Mac** in the player. **Cancel** withdraws a queued manual request. A partial can remain for resumption. |
| Find an import | Open **History → Details** for the recorded path, connection and time. Use **Show in Finder** for a file that still exists. |
| Change the destination | Use **Change folder…**. By default TakePort creates a subfolder per camera app for future imports. Earlier imports stay where they were saved. |
| Import future recordings | Check **Auto-import new clips**. Only new, previously unimported versions created from that time qualify. The login agent continues while the window is closed. Unchecking it preserves explicit requests. |
| Discard a take | Use the red trash control or **Delete from iPhone…** in the player. Verify the app, name, size and device path. **Cancel** is the default. The Mac import stays intact. |

The default folders are `~/Movies/iPhone/MoviePro` and `~/Movies/iPhone/Final Cut Camera`. A duplicate filename with different content gets a numbered suffix.

### Preview status

**Waiting → Connecting → Buffering → Verifying → Ready** shows the normal sequence. The header reports ready count, progress and buffered bytes. Opening a different preview prioritizes it and preserves the earlier partial. Imports take priority over preview transfers.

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
    F[Finder service] --> Q[Files queue]
    U --> Q
    Q <-->|Paired Wi-Fi| H[TakePort Shared on iPhone]
    E[iOS Share extension] --> H
    U -->|Manual send over Wi-Fi| I[TakePort iOS inbox]
    I -->|Verified file| A[Photos]
    A -->|Receipt via TakePort| U
```

The Python helpers use [pymobiledevice3](https://github.com/doronz88/pymobiledevice3) and the iPhone's House Arrest and AFC services. The scanner recognizes nonempty MOV, MP4, M4V and MXF files. Playback depends on AVPlayer codec support. A version identifier ties each selection to its device, app, path, size and timestamps.

The importer can reuse a complete preview after checking it against the phone. It checks byte count, compares the AFC checksum, validates video metadata with ffprobe and records a SHA-256 digest in SQLite. It publishes completed files without overwriting different content. A deletion is a separate, immediate, single-file operation. It checks identity and verifies absence afterward. An uncertain deletion is never automatically retried.

## Troubleshooting

| Symptom | Check |
|---|---|
| **Unconfirmed** after sending | Click **Check** in the restored queue to look for a receipt without uploading again. See [outgoing recovery](ios/README.md#recovery) before retrying. |
| Renewal needs attention | Check the [renewal status and recovery steps](docs/OPERATIONS.md#optional-receiver-renewal). Keep the existing receiver installed. |
| Locked delivery unavailable | Confirm the receiver is signed and current, the iPhone is paired in Xcode and Photos access is enabled. For foreground delivery, open TakePort on the iPhone. |
| **Offline** in the camera library | Unlock the phone, verify Finder Wi-Fi visibility without the cable and run `.venv/bin/python tools/configure.py --check`. Only one Network device should be visible during setup. |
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
swiftc -parse-as-library -warnings-as-errors -typecheck Panel.swift SendPhotos.swift Health.swift Review.swift ReviewMedia.swift ReviewBrowser.swift Management.swift Files.swift EditDesk.swift -framework AVKit
```

| Documentation | Contents |
|---|---|
| [AGENTS.md](AGENTS.md) and [CLAUDE.md](CLAUDE.md) | Agent onboarding, code ownership, safe changes and handoff |
| [iPhone receiver](ios/README.md) | Signing, Shared files, Share extension, locked Photos delivery and recovery |
| [Product specification](specs/PRODUCT.md) · [Data contracts](specs/CONTRACTS.md) | Acceptance criteria, device identity, state and helper interfaces |
| [Architecture](docs/ARCHITECTURE.md) | Transfer, verification, cache lifecycle and deletion boundaries |
| [Operations](docs/OPERATIONS.md) | Installation, upgrade, relocation, rollback, stopping and uninstalling |
| [Testing](docs/TESTING.md) · [Validation](VALIDATION.md) | Reproduction steps, test scope and measured playback results |
| [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) | Review expectations and safe reporting |

**Privacy** · Never commit or attach your device profile, pairing records, private logs, recordings, generated builds or runtime state. Review the source before installing a login agent or pulling changes into a live checkout.
