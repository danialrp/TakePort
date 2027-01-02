# File, process and data contracts

Paths below are relative to the project root unless a prefix is shown. The production profile is private to the current macOS user. Treat changes to these names or field types as migrations affecting multiple processes.

## Configuration and identity

- `device.json` holds `serial` and an informational `apps` mapping. The runtime allowlist is `importer.APPS`. The UI also names the apps in `Panel.swift`. Update all three together and test discovery, preview, destinations and deletion if scope changes.
- `com.MirageLabs.MoviePro` maps to `MoviePro`. `com.apple.FinalCutApp.companion` maps to `Final Cut Camera`.
- A clip ID is the lowercase 64-character SHA-256 hex digest of Python's default JSON serialization of the ordered list containing serial, bundle, full device path and the version tuple. The tuple contains size, modification timestamp and birth timestamp, in that order. Use `key_for` directly. This identifies a file version by metadata. It is not a content digest.
- Remote paths start at `/Documents/`. Ignore empty names, dot-prefixed names, slash and NUL in components. Traverse directories to depth eight. Only accept positive-size regular media. Never strip a folder component when targeting a device file. Local publishing uses the basename with safe collision handling.
- JSON timestamps are Unix seconds. The view uses local time. Source creation time drives sorting and the automatic cutoff. Source modification time drives recent-recording checks. Import completion time drives History.

## Shared files in state/

| File | Producer | Meaning |
|---|---|---|
| clips.json | Successful scanner or verified deletion | Array with id, app, bundle, path, name, size, time, imported. A stale snapshot may remain offline. |
| clip-reviews.json | Mac review browser | Private versioned review map and layout. See [visual review](#visual-review). |
| history.sqlite | Importer | Durable imports and location records. Preserve this even if media moves. |
| history.json | Importer | Rows with id, app, name, path, size, seconds, via, time and optional trash. Swift also checks actual existence. |
| trashed.json | Historical migration | Maps original Mac paths to recorded Trash events. The phone delete command does not write this file. |
| last-check.json | Scanner | connection, errors, checked. A recent Network result with zero errors enables online actions. The UI considers an active transfer online. |
| running.json, progress.json | Scanner | pid and started, plus active name, app, done, total and updated in the progress file. Check process liveness before interpreting stale files. |
| destination.txt | UI | Absolute destination parent with no trailing newline. Fallback is ~/Movies/iPhone. The directory must exist. |
| request-&lt;id&gt; | UI and scanner | One explicit import. Cancel removes it. Completion or a successful scan that retires an old version clears it. |
| auto-since | UI | Optional epoch cutoff. Absence means manual mode. Turning off automatic imports leaves explicit requests. |
| paused, lock | Operator and helpers | Existence of paused stops scanning. The advisory flock on lock serializes scans and deletions. File existence alone does not mean busy. |
| preview-cache.json | prefetch.py | Worker pid, boot UUID and entries keyed by ID. Each entry has phase and done in bytes. The UI accepts its own worker PID only. |
| preview-focus.json | Swift UI | Current app pid and selected ID. A different app PID is ignored. |
| prefetch.lock | Worker | One background preview worker across window restarts. |
| preview-&lt;UUID&gt;.json.playing | Player | Temporary marker after media time advances, Cache or Local. |
| import.log, agent-error.log | Scanner and launchd | Rotating application log and launch stderr. Can contain private paths. |
| bench/, migration/ | Local validation | Historical measurements, test logs and pre-move inventory. Never production configuration. |

JSON snapshot publication writes a temporary sibling and replaces the target. The Swift UI normally polls once per second and suspends its main refresh during preview. The preview has a separate timer. The legacy smoothPlayback preference is unused in 1.3.

## Temporary preview files

Resolve the per-user temporary directory through getconf DARWIN_USER_TEMP_DIR. Under com.danial.takeport.previews, use the current kern.bootsessionuuid as a directory name. A private store.lock guards short metadata operations. Partials use the clip ID plus .part. A complete file uses the same ID and the original lowercase video extension. Never use a source filename or the import destination for cleanup. Purge only recognized regular files. Prior boot cleanup runs on the next scanner or window start without requiring a connected phone.

## Durable history and publication

`imports` has source TEXT PRIMARY KEY, app TEXT, filename TEXT, bytes INTEGER, sha256 TEXT, duration REAL, transport TEXT and imported REAL. `destinations` has source TEXT PRIMARY KEY and path TEXT. Missing legacy destination rows resolve under the default root, independent of later folder changes. Transport Network displays as Wi-Fi. Legacy provenance remains unchanged.

Partial data lives under the destination root at `.incoming/<id>.part`. The scanner publishes by hard link on the same filesystem, records both tables in a transaction and removes the partial link. Publication and SQLite are separate operations. Identical existing content can be reused after interruption. Never blindly delete partials or reconstruct history from the current destination.

## Helper interfaces

- Scanner takes no CLI arguments. launchd runs it at login and every 20 seconds. A busy or paused invocation can exit successfully without a fresh scan. Inspect last-check.json and timestamps as well as exit status.
- The native window passes its PID to prefetch.py. Progress stays local. Ready allows an offline file URL. Waiting, Connecting, Buffering, Verifying, Low space, Paused, Retrying and Offline describe pending work. The old preview.py command is a historical benchmark subject only.
- The deletion helper requires the explicit confirmation flag, ID, app label and full device path supplied as separate process arguments by Swift. Exit 0 means verified success, 2 means refusal, 3 means contention, 4 means uncertain outcome and 5 covers other failures. For any uncertain result, refresh and inspect before taking further action. No scheduled deletion, shell evaluation or recursive remove is part of the interface.

## TakePort inbox v1

The Mac passes one JSON object to send_photos.py over stdin. Fields are an uppercase UUID string id, absolute path, byte size, inode, modified time in Unix seconds and check boolean. Mac 1.5 adds background=true to request Device Hub discovery. Mac 1.6 adds durable=true for local publication protection and transport tracking. A read-only Check on a known Device Hub route uses the protected inbox directly, without requiring an app inventory or the original source file. Stdout is line-delimited JSON with phase, done and message. A check reads the result only. No source paths go into arguments or the iPhone manifest.

The Photos sender writes only to /Documents/TakePortInbox in com.danial.takeport.receiver. The foreground AFC path uses VendDocuments. The paired device serial and Network must match at discovery, lockdown and AFC. The camera app allowlist is independent.

- receiver.json contains version 1 and time in Unix seconds. Accept up to 12 seconds of clock skew. Only the active, authorized receiver writes the heartbeat.
- A fresh UUID.part directory holds media.EXT and manifest.json with id, name (original basename), ext (lowercase), size and lowercase SHA-256 hex sha256. Publish with a directory rename to UUID.ready. The receiver claims UUID.working exactly once and ignores staging and previous claims.
- UUID.json contains id and status, either saved or failed. The receiver emits saved only after PhotoKit succeeds. If publication or acknowledgement is ambiguous, stop and allow a read-only Check. An orphaned working directory requires manual review. A receipt is not proof of ongoing presence if someone later changes Photos.
- The Mac queue persists locally. Reopening never initiates a transfer. Explicit retry of the same queued UUID may resume an unpublished .part. Require a regular file, a matching local prefix against the AFC file hash, a stable source and an unambiguous stage. The receiver always verifies the complete SHA-256. Never append to a published job. Receipt files are small and persist in the iPhone sandbox. A crash, failed validation or insufficient space may leave staging data. Do not recursively remove unverified directories.

### Foreground Device Hub publication in receiver 1.1

When the configured device has no usbmux entry, require an exact paired localNetwork match in CoreDevice before each app container operation. For new sends, receiver.json must also contain direct=true. Copy UUID.payload, recheck local file metadata and remote size, then publish the same manifest as UUID.commit. The receiver ignores isolated payloads, claims the job as UUID.working, verifies the media and returns the usual UUID.json receipt. Check is read-only on either path. Legacy single-payload uploads do not support partial resume. Never overwrite a staged UUID or retry a possibly delivered commit automatically.

### Locked delivery in receiver 1.3

Use Device Hub when the Mac requests background delivery and exactly one matching receiver with bundle build 4 or later is installed. Require the configured paired localNetwork device and reject any wired entry before each operation. Use the same UUID.payload and UUID.commit contract with delivery set to background-v1. This explicit flag replaces the heartbeat requirement on this path. Publish the commit after source and payload checks, then launch the receiver without activation with background content fetching enabled. No launch for a read-only Check. Never switch delivery paths after publication.

The background consumer ignores unmarked commits and foreground ready directories. It uses the same working claim, validation and PhotoKit transaction. A boolean background in the receipt identifies which consumer ran. Only a matching saved receipt confirms success. An interrupted or ambiguous save remains unconfirmed. The foreground receiver can also consume a pending background commit when opened.

### Persistent queue and segmented delivery in Mac 1.6

The private atomic `state/send-queue.json` contains schema version 1, a destination fingerprint and ordered jobs with original paths, sizes, inode numbers, modification times and phases. Preserve IDs. A changed destination or corrupt snapshot blocks sending. Launch restores pre-publication work as paused. Under `state/outgoing/` a per-ID route keeps partials on their original service. A durable publication marker precedes the AFC rename or Device Hub commit. Interrupted publication or a missing response requires read-only Check. A dismissed row has no effect on the receiver.

For Device Hub background delivery to receiver build 5 or newer, the Mac fingerprints the source. Each segment is named `UUID.SHA256.INDEX.ATTEMPT.tpchunk`. INDEX is a zero-based eight-digit decimal and ATTEMPT contains twelve lowercase hex characters. Segment size is 8 MiB below 128 MiB and 32 MiB otherwise. Skip only regular complete segments matching the UUID, source digest, index and expected size. A short attempt is ignored. The manifest adds `block` in bytes to the earlier commit contract. The receiver checks coverage, claims once, assembles in index order, verifies the full digest and size and returns the existing receipt format.

Cleanup is separate from sending. Diagnostics are read-only. After confirmation, serialize cleanup with sending and renewal, recheck the inbox and publish `UUID.discard` containing the same id and action `discard-staging`. The receiver rejects committed, ready, working or acknowledged IDs. Only recognized temporary items are eligible. No recursive deletion. The Mac confirms absence before dropping the paused row.

## Receiver renewal

The optional `tools/renew_receiver.py` worker owns private `state/renewal/`. Its atomic status.json uses Unix seconds for checked, expires, candidate and renewed. A candidate expiry does not advance expires. The worker advances expires after a successful scoped install response and a matching post-install inventory. The sender CLI holds a shared flock on state/receiver-install.lock during each job. Renewal requires a nonblocking exclusive lock during final preflight, installation and verification. Renewal never publishes a media job, changes pairing, or requests a new device registration. Store the job, input snapshot, build products and provisioning data locally only.

### Local state and command behavior

| Entry | Contract |
|---|---|
| `--enable INSTALLED_APP` | Verify the signed device artifact against the configured destination and installed version. Pin a new baseline and load or start the login job. `--now` is valid only with setup. |
| `--status` | Read recorded local results and show times in the Mac’s local time zone. No signing or installation. |
| `--test-signing` | Build and verify a local copy against the configured device. Requires setup and no pending candidate. No installation or expiry change. |
| `--renew-now` | Request one early check with the existing pinned baseline. |
| No flags | Run one scheduled check. A due check can sign and install the receiver. |

`source` identifies the private input snapshot. `target` binds the configured phone and team. `install` identifies the observed app location. `version` contains the receiver version and build. The worker compares these values to prevent unintended replacement. All fingerprints remain private. A status of `Current` means the recorded window has not opened. It conveys no live connectivity result.

The worker defers when the receiver heartbeat is at most 15 seconds old or an inbox entry ends in `.part`, `.payload`, `.working`, `.ready`, `.commit`, `.tpchunk` or `.discard`. A sender paused by installation can be retried after the lock is released. A published job with uncertain status still requires a read-only receipt check.

## Visual review

The Mac writes `state/clip-reviews.json` atomically with owner-only permissions. Version 1 has integer `version`, Boolean `grid` and a `reviews` dictionary keyed by the scanner's lowercase 64-character hexadecimal clip ID. Values hold Boolean `favorite` and `rejected`, integer `stars` from 0 to 5 and an ascending unique integer array `markers` in milliseconds. Zero clears a rating. New points within 100 ms of an existing point are ignored. Empty reviews are omitted. An unknown schema or invalid entry prevents overwriting the original file. Never export the file, even without filenames.

The default layout is Grid. Selection, filters, playhead and decoded images are transient. A changed clip version receives a new ID. A missing clip can leave a dormant review. The scanner ignores these marks. Batch actions create ordinary request files with exclusive creation and no symlink following. No batch action removes a request. The scanner decides transfer order, rechecks stability and publishes each verified copy independently.

## File management in 1.8

All of these records are local to the private state directory. They must stay outside Git and public diagnostics.

| Record | Semantics |
|---|---|
| management.json | Atomic version 1. Integer limit in decimal GB (0 disables), count from -1 (all) through 0 (on demand) to 999, paused Boolean, priority as empty or one catalog ID, project, folders, filename and reuse Boolean. Defaults preserve 1.7 behavior. |
| preview-cache.json | Adds used bytes, including partials, and an optional duplicate Boolean for Ready entries. The worker's current PID and boot checks still apply. |
| clear-cache | One-shot request consumed by the preview worker under the private store lock. Buffering stays paused until resumed. |
| transfer-hold | Persistent user hold independent of maintenance pause. Do not remove as part of deployment. |
| phone-storage.json | Last successful Network reading of available data bytes and check time. Hide after 70 seconds or while disconnected. |
| history.sqlite | Additive takes and duplicates tables keyed by source. Global sequence allocations share the import transaction. The original imports and destinations schema remains compatible. History rows can carry an optional duplicate label. |
| sent.sqlite | Stores job, hashed destination, file SHA-256 and confirmed-save flag. Only saved rows suppress a repeat. The send queue has optional detectDuplicates and allowDuplicate fields and a terminal duplicate phase. A fresh explicit override retains the publication fence. |

Templates are relative, with zero to five folder components. Date uses local recording time. The name token excludes the last extension. Take numbers have at least three digits. Only the original extension is appended. Reject unexpected tokens, dot-prefixed or oversized components, separators inside a component, and symlinks below the chosen root. Never interpret templates as shell commands.

## Shared Files in 2.0

- Files.swift stores a private state/files-queue.json with a canonical uppercase job UUID, direction, size, source modification time, name and a SHA-256 scope for the configured phone. Mac sources include the absolute path and inode. Active entries reopen blocked. Unreadable or mismatched queues stay untouched. Adding, dropping, sharing and launching never start a transfer.
- shared_files.py reads one JSON request from stdin. Actions are list, send and get. Newline JSON events carry list items, progress, blocked or complete. Only a verified target yields complete. The worker takes receiver-install.lock shared and outgoing.lock exclusive. It refuses missing, mixed and non-Network devices and checks the paired serial again. The only remote root is /Documents/Shared in the receiver's Documents service. The regular .takeport-v2 marker must contain exactly the ten bytes of TakePort 2.
- An upload resumes a hidden .tp-UUID.partial only after checking the source and comparing the existing prefix to AFC's SHA-1 result. The Mac publishes a small .publish request after verifying the entire stage. It contains id, name, size and sha256. SharedFiles.swift checks the UUID, regular file, byte count and SHA-256. It uses exclusive native rename, reuses equal content or numbers collisions. A .receipt with the actual name is written atomically. The Mac checks identity, size, hash and the final AFC file before completion. A lost response can be checked by resuming the same job. A submitted request may finish after pause.
- Downloads validate listing metadata and an existing partial prefix against the remote range. Recheck remote version, digest and local staged bytes before publishing by exclusive hard link. Reserve 15 GiB on Mac. Destination filesystems must support hard links. Hidden partials are separate from the preview cache. Removing a queue row does not delete remote or staged data.
- The extension uses scoped folder access and a local bookmark. It verifies the marker on reuse. It copies provider files while their URLs are valid. A Files operation never imports into Photos, records a camera History event or requests remote media deletion.

## Editing in 2.1

Review schema 1 adds optional inMS, outMS and labels. Times are integer milliseconds relative to the original video. A missing In starts at zero and a missing Out runs to the end. Labels are keyed by the decimal string of an existing marker. Deleting a marker deletes its name. Resetting a trim retains every marker. Rendering rounds both boundaries to the nearest video frame and excludes Out. Zero-frame ranges are refused.

EditDesk.swift sends a JSON object with ids, mode (project, trim or proxy), title and proxies on stdin to edit_export.py. Only canonical clip keys are accepted. A source must match a History destination and digest or a current-boot Ready preview of the catalogued size. Source paths are resolved by the worker. Requests cannot supply media paths. The local worker holds edit-export.lock and reports working with fraction, complete with location, or failed with a message. The private auto-proxy.json records the opt-in cutoff and completed keys. Automatic jobs use full-length imports, oldest first. Manual trims respect the current proxy option.

Edits contains numbered, never-replaced project directories. Only completed output is published by exclusive rename on the destination volume. Retain the 15 GiB reserve and refuse linked folders. FCPXML references permanent media by absolute file URL. The first clip sets the sequence frame duration. Each following duration rounds to that timeline grid. Source markers are measured on the source frame grid, translated for trims and expressed as rational seconds. Emit a browser rating for favorite or reject, a keyword for stars, and markers in both browser and timeline. Standalone proxies ignore review ranges. Editing does not create camera import records.

### Mac 2.1 build 16 clarifications

- Check the configured phone scope before Files queue mutations and persistence. A completion event needs a nonempty location and the exact expected byte count. A Shared receipt must identify the requested name or a numbered collision variant. If the Mac stops after linking a download, resume may remove the partial name only after matching the two links, final name, size, remote version and content. Never truncate a multiply linked partial.
- Select markers in the original millisecond interval including In and excluding Out before rounding to the frame grid. Clamp selected markers to the rendered range. Align variable-rate renders to the requested start and retain the output frame-count check.
- Files retries an absent paired device twice during discovery only. Reject mixed or wired routes immediately. Never retry a write as part of connection recovery.

### Shared recovery when Finder discovery is empty

After three empty checks for the configured phone, Files may select the paired local-network Device Hub route before starting a job. A wired or mixed entry, a failed pairing check or an interrupted AFC operation never triggers a switch during a transfer. Recheck the transport on each Device Hub command. Only the receiver's marked Documents/Shared is eligible. Never redirect camera, deletion or preview operations to this route.

Verify the directory, marker and regular entries. A new upload uses a private verified snapshot and the same hidden stage, publication request and native SHA-256 receipt as AFC. Confirm by reading back the published file. Reuse an existing full stage only after verification. Never overwrite an existing partial or replay a submitted request. Downloads compare two full reads and check size and modification time before exclusive local publication. Preserve the free-space reserve. Device Hub timestamps can have lower precision. Refresh and reselect if the listing and the active route disagree.
