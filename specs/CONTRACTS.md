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
