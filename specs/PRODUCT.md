# TakePort 2.1 product specification

**Owner and credit**  Danial Panah

**Platform**  Native SwiftUI apps for macOS and iOS, plus a per-user macOS scanner

**Purpose**  Make file transfers between iPhone and Mac fast and easy over Wi-Fi. Optimize large transfers by resuming interrupted downloads, reusing verified cached data and checking file integrity.

**iPhone to Mac**  Import video files from MoviePro and Final Cut Camera on iPhone into Finder folders on Mac. Users can then open the files in Final Cut Pro or another editor.

**Mac to iPhone**  Send selected photos and videos from TakePort 2.1 to Photos through TakePort 2.0 for iOS. The development-signed receiver can process a queue while locked through Xcode Device Hub after initial permission and the first unlock after boot. See [installation](../ios/README.md) and [device validation](../VALIDATION.md).

**Future scope**  Additional apps and file types are candidates for future releases. [Contributions and forks](../CONTRIBUTING.md) are welcome. Document the transfer direction and supported formats for each release.

## Acceptance criteria

| ID | Expected behavior | Evidence |
|---|---|---|
| TP-01 | Only the configured paired iPhone over Network qualifies. A USB-only or different device cannot supply media. | Importer discovery, session and deletion transport tests |
| TP-02 | Show nonempty visible MOV, MP4, M4V and MXF recordings shared by MoviePro and Final Cut Camera. Show name, source, size, recording time, status and newest-first order. | Scan tests and **On iPhone** |
| TP-03 | Keep the last successful list on disconnect, indicate its age and disable online-only actions. Search by name or app and filter by app. | Manual offline and search checks |
| TP-04 | Manual selection is the initial mode. An individual import can be cancelled. Auto-import requires an explicit check and only considers new, previously unimported recordings. | Agent and manual request tests |
| TP-05 | Preview without saving an import. Start muted. Prefetch full clips newest first on open. Show total and per-clip progress, prioritize explicit selections, verify before local playback and retain complete previews for replay. Offer native controls, Close and Import to Mac. Play an available Mac copy locally. | Prefetch tests, AVPlayer measurements and UI checks |
| TP-06 | Reserve 15 GiB of free space. Resume partial transfers, verify data and video metadata, preserve existing files and publish completed media under the correct app folder. | Transfer, collision and integration tests |
| TP-07 | Show save locations and allow changing the parent for future imports. Keep original destinations in History. Distinguish saved, moved and historically trashed Mac files. | SQLite mapping and History checks |
| TP-08 | Offer one red trash action per online clip and Delete from iPhone in the player when eligible. Identify source app, path, name and size before confirmation. Default to Cancel. Delete only the selected original, including when no Mac copy exists. | Isolated UI confirmation, deletion suite and device fixture report |
| TP-09 | Never queue, retry or automate phone deletion. Recheck identity, reject changes and uncertain states and verify removal. Preserve the Mac copy and import history. | Deletion guard tests and live device results |
| TP-10 | Keep English labels, left-to-right layout, TakePort by Danial Panah, the approved clapperboard artwork and gold for the TakePort title and selected icons only. Use semantic primary and secondary text, neutral controls, blue import actions, a red trash action and a green check beside the Ready label. | Bundle checks and native UI inspection |
| TP-11 | Purge verified deletions and superseded versions, keep user imports intact, isolate per boot, clean previous sessions at next scanner or app startup and reserve 15 GiB. | Store, deletion and simulated boot tests |
| TP-12 | Accept multiple Finder file URLs on all main tabs and via the native chooser. Preserve order, filter unsupported and duplicate paths, require a click to send and support stop after current. | QueueHarness, DragHarness and offline UI |
| TP-13 | Write only to TakePort’s own inbox on the configured paired iPhone via Network or Device Hub localNetwork. Require add-only Photos authorization and either a supported Device Hub background wake or a fresh foreground heartbeat. Verify size and SHA-256 before PhotoKit. Show saved only on a matching successful receipt. Check an uncertain result without retransmission. | Sender, inbox and fixture tests. Physical JPEG, MP4 and HEIC saves in VALIDATION.md. |
| TP-14 | One explicit Mac Send handles a mixed queue while the paired phone is locked, with no per-send iPhone action. Wake only after committing a complete upload. Check never republishes or wakes. | tests/test_background_send.py and four physical background receipts in VALIDATION.md |

## Transfer reliability in 1.6

| ID | Acceptance |
|---|---|
| TP-15 | Restore selection order and job identity after exit. Never auto-send on launch. Preserve unreadable state and refuse a mismatched configured device. |
| TP-16 | Resume only unpublished jobs. Skip complete matching Device Hub segments on receiver build 5 or newer. Require full SHA-256 verification before one PhotoKit transaction. Preserve legacy transports. |
| TP-17 | Show measured throughput and estimated remaining transfer time on imports, preview preparation and uploads when enough samples exist. Never count resumed bytes as new traffic. |
| TP-18 | Report independent camera and Device Hub health, receiver availability and signing status. Offer manual diagnostics and confirmed early renewal. |
| TP-19 | Group staging by ID, support explicit resume or confirmed discard, and protect committed, claimed and acknowledged jobs. Preserve source files. |

## Visual review in 1.7

| ID | Acceptance |
|---|---|
| TP-20 | Remember Grid or List. Display a poster, duration, oriented dimensions, FPS, codec, bitrate and supported HDR or Log tags for readable local video. Skim ten positions without opening a device connection. |
| TP-21 | Persist favorites, rejection, zero to five stars and sorted millisecond markers per clip version. Favorite and rejected are mutually exclusive. Support seeking and removing markers. Never change media during review. |
| TP-22 | Combine app and filename search with Favorites, Hide rejected, Rejected, Rated and With markers. Restrict selection to visible IDs after refresh. Support individual toggles, Command and Shift ranges. |
| TP-23 | Import Selected and Import Favorites add eligible current clips once. Skip offline, stale, rejected, queued and saved entries. Keep all existing requests. Disable trash during multi-selection. Preserve independent auto-import behavior. |
| TP-24 | Support the [review keys](../README.md#new-in-17--review-your-takes) in the active browser and player. Preserve text editing and system shortcuts. Navigation keeps the preview session order. |

## File management in 1.8

| ID | Acceptance |
|---|---|
| TP-25 | Support cache budgets, preload count including on demand, explicit priority, pause, resume, confirmed clearing and least-recently-used eviction under pressure. Protect active and requested clips. Retain the 15 GiB reserve and verify partial reuse. |
| TP-26 | Detect byte-identical renamed files in both directions. Require a live Mac match for optional reuse and a prior successful receipt scoped to this phone for outbound suppression. Offer an explicit Send Again. |
| TP-27 | Offer validated destination templates, recording date, project, app, original stem and stable take numbers. Reject traversal and symlink children. Leave historical locations unchanged. |
| TP-28 | Offer a native menu bar and quick panel with transfer controls, storage, queue, signing and connection state. Keep manual sending explicit, preserve unresolved jobs and fence published uploads. |

## Shared files in 2.0

| ID | Acceptance |
|---|---|
| TP-29 | Send one or multiple regular files from Mac to Files. Preserve bytes, queue order and original files. Require explicit start and verify completion on the phone. |
| TP-30 | List only immediate visible regular items in TakePort Shared, copy selected items to the current Mac destination under Shared, resume verified partials and prevent accidental replacement in both directions. |
| TP-31 | Offer a native iOS share extension and multi-file picker. Require access to the marked Shared folder, retain an authorized bookmark and report partial results. |
| TP-32 | Register Send via TakePort in Finder Services. Accept multiple local file URLs, show the Files queue and wait for Start Transfers. Keep supported media drops outside Files routed to Photos. |

## Editing in 2.1

| ID | Acceptance |
|---|---|
| TP-33 | Generate half-dimension ProRes Proxy media in batches and in project exports. Automatic creation for new camera imports is opt-in. Preserve audio channels and timecode when supported. |
| TP-34 | Set and reset persistent In and Out points in the player, step frames, preview a range and export a separate ProRes 422 trim. Preserve the full camera source and normal full-clip import behavior. |
| TP-35 | Name, seek to and remove millisecond markers without losing existing reviews. Translate in-range markers to the exported source clock. Preserve favorite, reject and star information. |
| TP-36 | Export selected ready clips to an event and sequential Final Cut Pro project in FCPXML 1.10. Support existing History entries, optional proxies, progress, cancellation, unique destinations and explicit opening. |

## Outgoing Photos queue behavior

| State | Required action |
|---|---|
| Queued or Paused | Wait for an explicit Send. A paused pre-publication failure stops the batch. |
| Connecting, Sending or Verifying & saving | Keep the current row active. Stop After Current leaves the remaining files queued. |
| Saved to Photos | Show success only for the matching job after PhotoKit confirms the transaction. |
| Failed | Show the receiver rejection. The next queued item may proceed. |
| Unconfirmed | Stop the batch. Offer a read-only Check and preserve the job ID across launches. |

The private queue persists across launches. Clearing rows or quitting does not cancel a published job on iPhone. An acknowledged save may still be visible in Photos even if its row is removed from the Mac.

## Scope and tradeoffs

The app sees recordings exposed through each supported app's shared Documents area. It cannot browse arbitrary private app storage, Photos or all locations shown in Files. Final Cut Camera is the iPhone capture app. Additional apps require confirmed bundle IDs, accessible shared files and separate review of recording completion behavior.

A preview still uses Wi-Fi bandwidth. Full-file preparation trades startup time and temporary disk space for independence from the network during playback. Decode support remains codec-dependent. A local copy can play offline. Deleting the phone original is irreversible in TakePort and does not create a Mac backup or promise an iOS recovery folder. There is no bulk delete or automatic cleanup of originals.

## Design source

Use [the approved PNG](../design/TakePort.png) for the header. Generate the icon representations through design/Icon.swift. macOS applies its own corner mask, so the packaging step fills transparent margins with matching gold to avoid a second dark frame. The in-window mark retains the original alpha.

## Optional receiver maintenance

A Mac login job can renew a configured Personal Team iPhone receiver automatically during the last three days of its profile. The job must leave import mode and media unchanged, avoid interrupting a sender, and require a later expiry and a verified wireless installation. No unattended installation on another phone, downgrade, fresh install or silent Apple Account login is supported. No action is required in the receiver for routine renewal. See [operations](../docs/OPERATIONS.md#optional-receiver-renewal) for prerequisites and exceptions.

### Acceptance criteria

- Setup is optional and independent of automatic camera imports. An import-only installation needs no receiver signing job.
- Check at login and every three hours. Routine checks before the final 72 hours skip the device. During the window, retry when Wi-Fi returns or a transfer finishes.
- Renew the reviewed receiver in place on the configured paired iPhone. Require an idle inbox, a valid signature, more than 72 hours of remaining validity and a strictly later expiration. Preserve outstanding media jobs and reject a changed installation.
- Expose local status and the next window. On persistent failure within 36 hours of expiry, request a notification at most every 12 hours. A person may need to resolve Apple Account or Keychain prompts.
- Allow removal of the renewal job independently of camera imports, saved files and the installed receiver.

## 2.1 maintenance acceptance

Files must preserve queued work across a temporary loss or change of the configured phone. Resume must handle a completed download interrupted during publication without overwriting another file. Editing must retain markers just inside a trim, exclude markers just outside it and verify the full requested frame count for variable-rate input.

When Finder has no entry for the configured phone, offer Shared transfers over the paired Device Hub connection. Refuse wired and mixed routes. Keep the existing start and pause controls. Verify the destination before reporting success, preserve unfinished AFC copies, and keep camera access independent from Shared and Photos availability.
