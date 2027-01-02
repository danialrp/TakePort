# How TakePort works

## Process map

```text
macOS launchd → .venv/bin/python importer.py → paired iPhone over Network
                       ↕                           ↕
              state/ and SQLite          House Arrest + AFC Documents
                       ↕                           ↕
TakePort.app → Panel.swift → prefetch.py → verified temp file → AVPlayer
                 ├─ ReviewBrowser.swift → Review.swift and ReviewMedia.swift
                 ├─ confirmed action → delete_clip.py → one device file
                 └─ SendPhotos.swift → send_photos.py → TakePort iOS inbox
                                            ↳ Device Hub or foreground AFC
                       Mac queue ← matching receipt ← PhotoKit save
```

The installed app reads TakePortProjectRoot from its signed Info.plist. The build records the current project directory there. Python modules derive the same root from their own file path. The LaunchAgent is generated from install_agent.py. A scanner starts at login, on the 20-second schedule or when Refresh asks launchctl to kickstart the job. The app can close while the scanner remains available. The user-facing name and the older launchd label deliberately differ.

## Import pipeline

1. Take an exclusive nonblocking lock. Exit quietly on contention or pause. Resolve the configured destination and create .incoming there. Record a live PID for progress reporting.
2. Match the configured serial in the Network inventory. Connect without auto-pairing. Check transport on the phone and each app service. Scope each session to the app's shared Documents tree. Build the catalog and a snapshot of outstanding requests. Preserve cached data on scan errors.
3. Match the version key to the queue or automatic cutoff. Wait eight seconds if any pending item is less than 30 seconds old. Skip if metadata has changed or the modification is less than 15 seconds old. A MoviePro MOV with a trailing eight-byte empty wide atom is treated as still recording. This is an observed heuristic, so retain stability and content checks.
4. Require remaining bytes plus 15 GiB free. Compare the last 64 KiB of an existing partial with the source before appending. Read at most 4 MiB per iteration with a 45-second read timeout. Recheck permission and pause between reads. The scanner has a 240-second watchdog reset by transfer progress.
5. Flush, fsync and recheck source version. Compare size and the device AFC SHA-1 checksum. Use ffprobe with local file protocol only and require a video stream with positive duration. Preserve modification time. Record SHA-256 for local comparisons. File identity and content integrity are separate checks.
6. Check permission again. Publish via a hard link with a collision suffix when needed. Commit the import and destination together. Rebuild the history view. Clear the completed request. Only a successful scan of both apps can retire obsolete selections from the original snapshot.

## Preview and performance in 1.3

Panel.swift starts one prefetch.py worker when the window opens. A separate process lock prevents duplicate readers. The worker monitors its parent, handles a single clip at a time and yields to imports. It reads the last catalog in decreasing creation time, skips locally saved copies and promotes the open player selection. A partial stays under the same version key after a priority change or connection failure. The worker retries transient preview failures after a delay. It never creates import requests.

The worker enforces the same paired serial, Network checks, media version, allowed app and recording-stability checks as the scanner. It writes up to 4 MiB per read and resumes at the exact existing length. It validates the complete local SHA-1 against AFC, checks final metadata and publishes via atomic rename. A short-lived store lock protects creation, publication and cleanup. A fresh catalog check under that lock prevents an obsolete download from republishing after deletion. Low disk space pauses a candidate to maintain the 15 GiB reserve.

The native player waits for Ready and uses a local file URL. There is no Wi-Fi dependency during playback. Partial files are never played. No HTTP server is needed. The historical preview.py and HTTP tests remain for comparisons only. The old Quick Start and Smooth settings are no longer used. Closing the preview clears focus without cancelling the background queue.

A normal Import can copy a ready preview into a new .incoming file and verify the result against the live source. The scanner still validates media and records a durable import. Cache cleanup cannot remove the published copy. An existing import partial follows the regular resume pipeline.

preview_store.py isolates bytes by macOS user and boot session. The scanner clears previous boot media on startup, including offline runs. A successful catalog update removes vanished and superseded IDs. Verified deletion drops complete and partial data immediately. If an earlier crash left data behind, the next successful catalog reconciliation removes it. An open file descriptor may briefly retain disk blocks until the reader closes.

## Deletion boundary

Only the Swift confirmation launches delete_clip.py. It tries the scanner lock for up to five seconds, exits early during active transfer contention and uses a 22-second execution timeout. A catalog match requires exactly one ID, known bundle, label, basename and allowed path. The helper checks the paired Network session, folder types, regular-file type, metadata, age, MoviePro recording marker and explicit queue. It rechecks metadata after 350 ms.

The command issues one nonrecursive AFC remove and verifies absence with both exists and the parent directory listing. Only then does it update the catalog. There is no transaction spanning the last stat and device removal. A disconnect or a failed catalog write may leave an ambiguous result. Refresh, compare the phone list and report uncertainty. Never issue a second deletion automatically. History, Mac files and the automatic import flag are outside this operation.

## Maintenance notes

- Treat the installed app, Python environment and loaded agent as one deployment. A rebuilt app cannot repair an old launchd job.
- Production imports run the project files. A repository checkout with a different schema or file naming convention can affect live data immediately.
- audit.py is a strict historical comparison tool. It can report an expected failure on an unimported clip in manual mode. It reads remote content and requires a reachable phone. Use tools/doctor.py for local health checks.
- Tests in test_importer.py provide the shared Phone fixture. Keep it discoverable when reorganizing tests. tests/bench.py loads its subject as executable Python. Use trusted local modules only.

## Mac to Photos in 1.5

Panel.swift attaches PhotoDrop to the main window. SendPhotos.swift restores the order of asynchronously loaded Finder URLs, validates the local selection, and snapshots queued IDs on explicit Send. Each item runs send_photos.py. The foreground AFC path creates a Network-only lockdown and Documents session. The sender reads 2 MiB blocks, rechecks the original and publishes only a complete job. Failed connections pause the queue. For a manual retry using the same ID, the sender compares the remote partial with the corresponding local prefix using the AFC file hash. It appends only after this check. The complete SHA-256 still covers the original prefix and all new bytes. A missing receipt after 180 seconds is unconfirmed. Check only reads a receipt.

The native SwiftUI receiver uses [add-only PhotoKit access](https://developer.apple.com/documentation/photos/phaccesslevel/addonly). The inbox is in the receiver’s [shared Documents container](https://developer.apple.com/documentation/bundleresources/information-property-list/uifilesharingenabled). Inbox.swift claims jobs, verifies SHA-256 and size, and calls the PhotoKit adapter in TakePort.swift. Successful and rejected transactions return a receipt. The receiver removes validated temporary media after recording the result. See [protocol and recovery](../specs/CONTRACTS.md#takeport-inbox-v1). There is no LAN listener, USB fallback, DCIM manipulation or access to existing Photos assets.

For an explicit Mac Send, coredevice_send.py first checks the paired localNetwork device and the TakePort installation using Xcode devicectl. With receiver 1.3 or later, the Mac can transfer while the receiver is suspended. On older versions the foreground Device Hub path requires a recent heartbeat when Finder discovery is unavailable. A payload and a separate commit record replace the AFC directory rename on this path. The queue uses an indeterminate progress indicator until the copy returns. The Send tab reports transfer state independently of camera discovery.

After each background commit the Mac requests a nonactivating launch via Device Hub. TransferDelegate handles both cold launch and subsequent fetch callbacks, with a single drain for overlapping callbacks. It consumes only background-v1 commits and never generates a foreground heartbeat. The iPhone asks for add-only permission on first foreground use. Existing authorization is checked again before each Photos transaction. The queue waits for the receipt before moving to the next item. The Mac and iPhone do not require a persistent LAN listener or cloud push service.

## Optional iPhone receiver renewal

The camera scanner and the renewal worker have independent login jobs. The renewal worker shares the sender's CoreDevice transport and installation lock. It never opens a media job. See [operations](OPERATIONS.md#optional-receiver-renewal) for setup and [state contracts](../specs/CONTRACTS.md#receiver-renewal) for persistence.

1. **Setup.** Verify the supplied signed app and its embedded Personal Team profile. Match the configured iPhone, bundle, team and installed version. Pin the installation location by hash and snapshot the tracked iOS build inputs plus local signing settings. A checkout change alone cannot replace the pinned receiver.
2. **Schedule.** Serialize workers with a nonblocking file lock. Recover temporarily held profiles. Outside the renewal window a normal check exits before device discovery. Inside it, check the paired wireless device, installation fingerprint and idle inbox.
3. **Sign.** Reuse a verified pending build when eligible. Otherwise, temporarily move only matching profiles with insufficient validity, request Xcode automatic provisioning and restore the cache. Verify the signature and require the same app version and build plus an expiry later than both the baseline and the next 72 hours.
4. **Install.** Take the exclusive sender lock, repeat device and inbox checks and update in place. Require a matching installation acknowledgement and a fresh scoped inventory. Only then record the expiry of the verified artifact. A lost acknowledgement can require review if the installation location changed.
5. **Recover.** Retry transient failures on the next check. Near expiry, request a local notification. Preserve the existing receiver, pending media, settings and import history throughout.

## Mac 1.6 transfer lifecycle

SendPhotos.swift owns an atomic private queue. The sender persists a publication marker before either transport can make an upload eligible for Photos. Recovery starts with a receipt check for any ambiguous state. Device Hub segments allow large sends to resume without reopening Photos. Legacy receivers still use their previous transport. See [the transport contract](../specs/CONTRACTS.md#persistent-queue-and-segmented-delivery-in-mac-16).

Health.swift renders snapshots from health.py. Diagnostics distinguish scanner freshness, Device Hub availability, receiver inventory and optional renewal. The exclusive outgoing lock coordinates cleanup with individual sends. Both take a shared installation lock. The renewal worker takes the exclusive installation lock for final checks and installation.

## Visual review

ReviewBrowser.swift renders visible tiles in a lazy grid with one column for List. Review.swift owns selection, conflict handling, review persistence, physical key mapping and batch eligibility. The player freezes navigation order on open and replaces its player per ID. Focus cleanup checks the original ID so an outgoing player cannot remove another clip's priority. The search field, attached dialogs and inactive windows keep their own key handling.

ReviewMedia.swift uses a single background operation queue. Visible hover frames take priority over outstanding posters. Canceled requests skip pending decode work. The decoder accepts regular files of the expected size from History or the ready preview cache. It rechecks identity before and after decoding. File-only ffprobe and FFmpeg read the first video stream. Hover seeks to the center of each tenth of the duration. Artwork lives in two in-memory caches with cost limits of 12 MiB for posters and 8 MiB for hover frames. No thumbnail worker connects to the phone.

## Mac 1.8 file management

Management.swift shares one PhotoQueue and preference model across the main window and MenuBarExtra. The menu reads private snapshots and destination volume statistics. The scanner optionally asks the paired Network session for available data storage. An unavailable reading cannot block imports. The send worker consults transfer-hold before publishing. The independent camera worker checks it between chunks.

The cache planner reserves complete sizes for the focused clip, manual priority and newest eligible recordings. It skips oversize files and limits automatic work. Explicit previews and pins work on demand. A store lock protects eviction and clearing. Previous completed previews can remain outside the preload window until pressure requires eviction. Opening a cached preview updates recency. A separate local comparison task checks similarly sized history candidates against verified ready previews and invalidates matches on file changes.

The importer copies a snapshot of a partial preview only when no import checkpoint exists. Normal resume checks the last 64 KiB, verifies the full device checksum and source version, then probes video and computes SHA-256. A match with a prior verified Mac file can avoid a second permanent copy. Reuse does not promise to eliminate the initial Wi-Fi transfer. Outgoing SHA-256 detection runs inside the sender lock before upload. Only a matching saved receipt, including a later successful Check, confirms the local ledger. Device Hub reuses the computed fingerprint and rechecks file identity before and after transfer.

## Shared files and system entry points

Panel routes drops to the existing Photos queue or a separate FileQueue. FinderService handles Send via TakePort on launch and while the window is open or closed. A pending callback buffers incoming file URLs until the main scene attaches. Both queues use the same transfer hold and compete for the outgoing worker lock.

The Mac uses the paired receiver's Documents service over Wi-Fi. On iPhone the app creates a marked Shared directory, handles file imports and publishes verified uploads in the foreground or via a background fetch. The Share extension runs in its own sandbox and asks the user for that folder through a document picker. This works without an App Group entitlement. The Mac only lists the first directory level. A refresh is read-only. See the [transfer contract](../specs/CONTRACTS.md#shared-files-in-20).

The Files worker chooses its wireless route before it touches file data. Network AFC is preferred for resumable transfers. If the configured phone stays absent from Finder discovery, HubExchange uses the existing Device Hub checks for the same paired receiver. It verifies the Shared marker, makes a private upload snapshot, and reads back the published file. For downloads, it compares two independent reads because the whole-file route lacks an AFC checksum operation. Both routes use the same local publication and collision rules. Camera operations retain their original network-only Documents sessions.

## Local editing

ReviewStore persists decisions by clip version. TrimBar edits the current player range. EditSetup presents a fixed snapshot of the selection. EditDesk is shared across the main window, player and History. It starts one local worker and consumes newline JSON progress asynchronously. The scanner, Photos queue, Shared service and iPhone app have no editing responsibilities.

The export worker reads History in SQLite read-only mode or checks the preview manifest. It verifies source identity and available space, creates a private working directory, renders or copies media, probes outputs and publishes the completed directory. FFmpeg reads only local media. ProRes outputs use 10-bit 4:2:2 with PCM audio. A proxy uses the rendered trim when applicable. Full project copies are digest-checked. See the [editing contract](../specs/CONTRACTS.md#editing-in-21).
