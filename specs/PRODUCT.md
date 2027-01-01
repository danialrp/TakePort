# TakePort 1.3.1 product specification

**Owner and credit**  Danial Panah

**Platform**  Native macOS SwiftUI application and a per-user background scanner

**Purpose**  Make file transfers between iPhone and Mac fast and easy over Wi-Fi. Optimize large transfers by resuming interrupted downloads, reusing verified cached data and checking file integrity.

**Current release**  Import video files from MoviePro and Final Cut Camera on iPhone into Finder folders on Mac. Users can then open the files in Final Cut Pro or another editor.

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

## Scope and tradeoffs

The app sees recordings exposed through each supported app's shared Documents area. It cannot browse arbitrary private app storage, Photos or all locations shown in Files. Final Cut Camera is the iPhone capture app. Additional apps require confirmed bundle IDs, accessible shared files and separate review of recording completion behavior.

A preview still uses Wi-Fi bandwidth. Full-file preparation trades startup time and temporary disk space for independence from the network during playback. Decode support remains codec-dependent. A local copy can play offline. Deleting the phone original is irreversible in TakePort and does not create a Mac backup or promise an iOS recovery folder. There is no bulk delete or automatic cleanup of originals.

## Design source

Use [the approved PNG](../design/TakePort.png) for the header. Generate the icon representations through design/Icon.swift. macOS applies its own corner mask, so the packaging step fills transparent margins with matching gold to avoid a second dark frame. The in-window mark retains the original alpha.
