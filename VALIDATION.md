# Validation and known limits

## Automated checks

Run [the development checks](docs/TESTING.md) from a fresh checkout. The suite uses temporary profiles, mock device services and generated media. The [macOS workflow](.github/workflows/macos.yml) installs pinned dependencies, runs the tests and builds the locally signed client under an isolated home. It does not load a real login agent, configure a phone or publish a binary.

Before publication, all 78 automated tests passed from a clean export of the staged files. The client built and passed local signature verification under a separate home directory without a device profile or login agent.

The application requires macOS 14 or later. Results describe specific test scenarios and may vary with the operating system, media and network.

## Playback measurements

A 4K60 HEVC test clip took 39.26 seconds to fetch and verify over Wi-Fi in one cold run. The current player waits for the full temporary file. The following measurements start **after** the file is ready. They exclude initial transfer and window startup.

| Trial | Time to playback | Seek | Largest sampled frame gap | Logged stalls |
|---|---:|---:|---:|---:|
| Play seven seconds, seek to 16 s and play seven more | 0.35 s | 0.22 s | 0.152 s | 0 |
| Continuous playback through 30 s | 0.32 s | — | 0.118 s | 0 |

These are individual observations from [the AVPlayer harness](tests/Playback.swift). A gap between sampled frames is distinct from a stall in the playback log. Performance varies with source format, hardware and system load.

## Device and UI coverage

- The native app was checked with Wi-Fi discovery, manual selection, automatic preview preparation, prioritization, local replay while offline, cancellation, and both light and dark appearance fixtures.
- Earlier controlled tests used a unique generated MOV in each supported app. The test verified the uploaded data, deleted only the sample, checked absence using two device reads and compared the pre-existing file version identifiers. The pre-existing media were not used as deletion targets.
- Tests for cleanup after verified deletion, interrupted transfers, concurrent changes and previous boot sessions use isolated profiles. A simulated boot boundary does not validate a physical reboot.
- A previous HTTP streaming helper is retained as a benchmark reference. The current player reads local files. Legacy measurements are not a prediction for a cold download.

## Remaining limits

The suite cannot establish device behavior for every iOS release, permissions change, camera app version, sleep cycle, codec or volume type. The client depends on the source checkout, a local Python environment, system pairing, the shared app directories and a writable destination with hard links.

## TakePort 1.4 local validation

- All 91 Python tests passed. Branch-aware coverage was 89% across the six named modules and 87% for send_photos.py. Generated PNG and MP4 files went through a simulated AFC service and the real Swift inbox with an injected save callback. A corrupt payload never reached that callback.
- The Swift queue harness passed file URL loading, ordering, filtering, explicit start, stop after current and resume. In the isolated AppKit drag harness, one gesture queued One.png and Two.mp4. Repeating the gesture kept two rows and skipped two duplicates. A separate Mac app test selected both fixtures through the file chooser and verified a disconnected device left the first file paused and the second queued. No claim of a live Finder-to-phone transfer.
- The signed Mac 1.4 build, archive, receiver type checks and project files passed local validation. The later tests below cover real Photos transfers.

## Mac-to-iPhone reliability recheck

- Reproduced a failed manual retry when an interrupted upload left a nonempty .part. The retry now validates the existing unpublished prefix before appending. The injected link loss left 2,097,152 bytes of a 2,097,169-byte source. The second attempt sent exactly 17 bytes. Removing the queue row or closing the Mac window loses the in-memory job ID.
- All 109 unittest cases passed, including 31 outgoing transfer and pipeline cases. Python branch-aware coverage was 92% overall. send_photos.py exercised 197 statements and 80 branches with zero missed. This measures the Python sender, not either platform or radio reliability. The native queue harness also passed five consecutive runs.
- The new pipeline traversed native file URL providers, PhotoQueue, its helper subprocess, the production Python sender and the production Swift inbox, substituting a local AFC fixture and a verifying callback for Photos. It checked a generated MOV larger than 160 MiB with a Persian filename, ordered mixed batches, an acknowledgement lost after save, a read-only status check and continuing without duplicate publication. The separate unit cases cover interrupted writes, malformed replies, stale heartbeats, changed files and partial integrity.
- The installed Mac client loads the sender from its checkout at each send. The Mac build, signature and iPhone project syntax checks passed.

## iOS build checks

Debug and Release builds passed for a generic iOS destination with code signing disabled. Checks covered the executable, asset catalog, bundle ID, file sharing, deployment target and add-only Photos usage string.

## First physical iPhone Photos transfer

Installed the development-signed receiver over the local network and verified its presence on the paired iPhone. With the receiver active and Network as the sole transport, ran the production sender sequentially with two synthetic 1280 × 720 fixtures, a 71,962-byte JPEG followed by a 1,417,632-byte five-second H.264 MP4. Each returned a successful PhotoKit save receipt. A separate read of the phone inbox confirmed both matching receipts and no remaining staging, ready or working folders for these jobs. This run used the sender helper directly. Finder drag handling and interrupted transfers were tested separately. The app has add-only permission, so visual inspection in the iPhone Photos app remains with the device owner.

## macOS Send button to a physical iPhone

The earlier JPEG and MP4 were confirmed in Photos. A separate HEIC job paused in the Mac queue while usbmux returned no device and Device Hub still reported the configured paired phone on localNetwork. After installing receiver 1.1 over Wi-Fi, one click on Send to iPhone in the running Mac client delivered the original HEIC. The queue showed Saved to Photos. A separate read found the new saved receipt and no staging leftovers for this job. Outgoing transfers worked independently of camera discovery.

The live run used the updated sender before the Mac UI rebuild. The 1.4.1 build separates outgoing status from camera discovery and shows indeterminate progress when byte counts are unavailable. All 114 automated tests and the native Swift queue harness passed. The isolated build, installed signature and local doctor checks passed. Lost acknowledgement and incomplete copy cases used synthetic fixtures.

## Retest and locked-device experiment

The HEIC was confirmed in Photos. The 114 automated tests passed again with 89% branch-aware coverage across seven Python modules, including 98% for send_photos.py and 71% for coredevice_send.py. The native queue harness, dependency check, macOS type checks and isolated signed build passed. Both unsigned iOS hardware builds (Debug and Release) succeeded. The installed Mac 1.4.1 signature and LaunchAgent checks passed. There was no live deletion or forced network interruption.

Two AVPlayer runs used a local synthetic 1080p30 H.264 clip, four seconds of playback on each side of a seek to eight seconds. The runs delivered 242 sampled frames each, first frames at 281 and 216 ms, seeks at 51 and 50 ms, and zero reported stalls. These values exclude network transfers.

An isolated inbox harness rejected an unrelated job ID, ignored a payload without a commit and prevented replay. A device test verified a synthetic image by reading it back from the receiver inbox. A separate background launch test confirmed a PhotoKit save with a matching receipt. These initial experiments used a single file.

Seven more regression cases covered Device Hub commands, wireless routing, container checks, invalid replies, source changes, timeouts and configuration errors. All 121 tests passed. Branch-aware coverage reached 93% across seven Python modules and 100% in both outgoing sender modules.

## Mac 1.5 and iPhone 1.3 locked delivery

Installed the signed iPhone receiver build 4 over paired localNetwork and confirmed its version in Device Hub. The Mac build 9 passed isolated and live builds, code signing and doctor checks. The iOS Debug device build and unsigned Release build succeeded with warnings treated as errors. The installed Mac application was relaunched. The native multi-file picker added exactly four synthetic 1280 × 720 fixtures. One Send to iPhone click submitted a JPEG, a six-second H.264 MP4, a PNG and a six-second H.264 MOV in sequence.

The phone remained locked at every check during the batch. All four items returned distinct matching saved receipts with background=true. An independent read confirmed the receipts and no leftover staging files. The queue displayed four successful saves and zero pending. The test required no per-file action on iPhone. It covered a device with existing Photos permission after first unlock. Large locked transfers and expired signing profiles remain untested.

All 129 automated tests passed. Branch-aware coverage was 93% over seven Python modules and 100% for send_photos.py and coredevice_send.py. The independent Swift queue harness passed. Background launch failures, duplicate checks, receipt loss and permission rejection were simulated.

## Personal Team receiver renewal

An early renewal exercised the installed login job over paired Wi-Fi. The initial signing attempt timed out waiting for Keychain. After authorization, a separate run completed without interaction. Xcode issued a distinct seven-day profile with a later expiration. Strict signature verification passed. The installer acknowledged the expected receiver, a fresh inventory confirmed the updated installation and existing receipt names were unchanged. An immediate repeat skipped the build. No media transfer was needed.

A clean export passed all 144 automated tests, including 15 renewal cases. The Mac build, local signature verification, native send queue harness and unsigned iPhone build also passed without a device profile or signing configuration. The early trigger exercised the same worker used by the schedule. A full weekly cycle and recovery after an already expired installation remain untested.

## TakePort 1.6 and iPhone receiver 1.4 — January 2027

The isolated suite passed 161 tests. Branch-aware coverage was 84% across the seven earlier modules plus health and receiver renewal. The native queue harness passed selection order, pause boundaries, restored IDs, corrupt storage, a pre-publication interruption, a publication marker and rate calculations. The dashboard launch test covers starting outside the project folder. The Mac signature and both signed and unsigned iPhone builds passed.

A synthetic 12-second H.264 video was paused after the first 8 MiB reached the paired receiver. Diagnostics identified the partial. A fresh native queue process restored the job and resumed from the existing 8 MiB. The receiver returned one matching successful background receipt. A second read found no temporary pieces for that job. The resume test covered unlocked transfer and a subsequent read-only receipt check while locked. This test did not simulate an actual Wi-Fi outage on the phone. The isolated tests cover truncated segments, corruption, transport changes, rejection, cleanup and interruptions.

The installed Mac client preserved a pending test row across a full quit and relaunch without sending it. The row was then removed. Health reported the receiver capability and the confirmed Renew Now action completed an in-place update over Wi-Fi. A local AVPlayer run sampled 242 frames around a seek and reported zero stalls. Camera import, single-clip deletion and cleanup of abandoned uploads were regression-tested with isolated fixtures. No personal video was used for deletion. Sustained multi-gigabyte transfers in the background remain unverified.

## TakePort 1.7 · January 2027

- 168 automated tests passed with 84% combined statement and branch coverage across the nine Python modules listed in the [test guide](docs/TESTING.md). SwiftUI and physical devices are outside that metric.
- The Swift review harness passed all 1,024 ordered range pairs, 2,000 selection and refresh steps, 32 batch eligibility combinations, state recovery, key mapping and metadata checks. FFmpeg decoded a poster and ten distinct positions in a synthetic video. A same-size replacement invalidated cached results.
- The native batch harness and simulated Network scanner wrote identical synthetic content to both camera folders, recorded two distinct history IDs, cleared completed requests and created no duplicates on rescan.
- An isolated six-clip UI session verified grid and list controls, ratings, rejection, marker creation and seeking, shortcut handling during text entry, Shift selection and disabled multi-selection trash. Import Favorites produced two requests. Selecting all and using I added only two more. An offline relaunch retained marks, allowed local playback, followed the player selection and excluded hidden selections when filtering by markers.
- The AVPlayer synthetic seek benchmark displayed 242 frames with zero reported stalls during the measured interval. The native outgoing queue harness passed persistence, recovery, drag ordering and manual send checks. The signed Mac build and unsigned receiver build succeeded. The receiver source and transport protocols were unchanged. This validation did not send new media to Photos or delete phone recordings.

## TakePort 1.8 · January 2027

- 184 automated tests passed with 84% combined statement and branch coverage across the ten Python modules in the test guide. The native queue harness passed crash recovery, publication protection, drag ordering and manual delivery. The signed Mac build and unsigned iPhone receiver build succeeded.
- Property tests checked preload counts, size budgets and path components. Isolated tests verified least-recently-used eviction, protected clearing, pause, on-demand focus and corrupt prefix rejection. Import of a 256 KiB synthetic file with a 192 KiB preview read a 64 KiB overlap and the remaining 64 KiB before full verification.
- Tests exercised project and date folders, stable numbering, a renamed match and replacement by different bytes. A ready preview lost its duplicate badge when the Mac candidate changed. The simulated Photos pipeline suppressed a renamed copy and accepted an explicit Send Again.
- A separate app profile retained a 25 GB on-demand setting, project pattern and reuse preference across launches. The shared quick panel paused and resumed transfers, opened Settings and launched a native file chooser. Cancel left the synthetic queue empty. The cache confirmation defaulted to Cancel.
- Synthetic AVPlayer playback displayed 242 frames with zero reported stalls across the measured seek interval. New Photos writes and deletion tests used isolated fixtures. The existing iPhone receiver did not require a change.

## TakePort 2.0 · January 2027

All 196 automated tests passed, including generated binary transfers, the native publication harness, collision and recovery checks, the earlier camera, Photos, review, management and renewal suites. Branch-aware Python coverage was 84% over the modules in the verification guide, including 81% for shared_files.py. Both standalone Mac queue harnesses passed. The signed Mac build, unsigned iOS build and development-signed receiver with its extension passed build checks.

A 57-byte synthetic text file went to the iPhone Shared directory and back over paired Wi-Fi. All returned bytes matched. An additional download resumed from a verified 23-byte prefix. The first implementation encountered an unsupported AFC hard-link operation. The final implementation published the verified stage natively and returned a receipt. A local synthetic playback test displayed 242 frames across a seek with zero logged stalls. It measures playback after preparation.

The installed Mac client listed the test item and verified an existing identical download without making a duplicate. With the Mac app closed, the Finder context menu launched it and queued the selected file. The unsent test entry was removed and the pending count returned to zero. A local signing check against the pinned source passed. The scheduled worker reported Current on a manual launch. The Files harness exercises the Finder service callback with a private pasteboard. The iPhone extension's system picker and provider permissions require separate interactive checks. The new physical transfer covers Files. Previous Photos and camera device runs remain documented separately.

## TakePort 2.1 · January 2027

All 210 tests passed. Branch-aware Python coverage over the documented modules was 84%, including 90% for edit_export.py. The independent Files and Photos queue harnesses passed. The signed Mac build and unsigned receiver with Share extension built successfully. The synthetic AVPlayer exercise displayed 242 frames across a seek with no logged stalls.

In an isolated Mac window, a synthetic clip was stepped, marked, labeled and trimmed. The exported ProRes 422 master and half-size ProRes Proxy each had 106 frames and matching audio duration. The marker appeared in both the event and project. A vertical 4K fixture produced a 1080 × 1920 proxy. A separate 4K60 HEVC trim preserved the synthetic source, exported 45 frames in both versions, retained stereo sound and excluded a marker at Out. Its XML passed DTD validation. Generated cases included a single frame, fractional rates, interrupted output, name conflicts and a nonzero drop-frame source timecode.

The UI-generated document and four-clip mixed-rate projects with and without proxies passed validation against Apple's FCPXML 1.10 DTD. The timeline offsets and duration were also checked independently. The unavailable-editor fallback was exercised. Import inside Final Cut Pro and visual grading fidelity remain unverified. These tests used synthetic media. Earlier physical iPhone transfers are documented under their respective releases.

### TakePort 2.1 build 16 regression pass · January 2027

All 217 automated tests passed, including generated inputs and native integration. Branch-aware Python coverage over the documented modules was 85%. Both Swift queue harnesses passed. The Mac app passed strict signature verification. The unsigned receiver and Share extension built successfully. Synthetic AVPlayer playback displayed 242 frames across a seek with no reported stalls.

On a paired iPhone over Wi-Fi, a synthetic Shared file of 5 MiB plus 57 bytes paused at 2 MiB in both directions. Both transfers resumed at the recorded offset. The returned bytes and SHA-256 matched. The receiver reported saved for one PNG and one four-second H.264 video. Independent read-only checks returned saved for both. These transfers exercised the production workers before the Mac fixes. Fault injection for interrupted publication, incorrect receipts, queue scope changes and deletion used disposable fixtures.

The video regression reproduced a short variable-rate render and incorrect inclusion of markers at trim boundaries. Both passed after correction. Two five-source projects passed the Apple FCPXML 1.10 DTD, timeline and media URL checks, with and without proxies. Inputs included 4K HEVC, two audio tracks, variable timing, MXF and ProRes. A real worker termination during rendering preserved the source and left no partial export. Final Cut Pro import, visual grading and the iOS Share sheet were not exercised in this pass.

The installed Mac UI retained manual mode and the completed preview cache. When Finder discovery dropped out, Device Hub could still read both Photos receipts and independently verify the marked Shared folder, test receipt and file digest. This baseline preceded the Shared recovery change below. A short gap triggered read-only discovery retries. Wired and mixed connections were refused.

### Finder discovery and Shared recovery · January 2027

All 224 automated tests passed with 85% branch-aware coverage over the documented Python modules. Tests include rejection of mixed transports, directory and marker validation, conflicting staged data, source mutation, partial preservation, low space, pause and lost publication acknowledgement.

When the paired phone was absent from Finder discovery, the receiver remained reachable through Device Hub. A synthetic text upload completed with a native receipt and matching readback. An independent download of an earlier synthetic file matched both the second read and the existing Mac copy. After Finder returned, both camera document directories and Shared were repeatedly readable over Network AFC. Both test files matched the AFC hashes. A separate experimental heartbeat connection failed during diagnosis and is excluded from production. The recovery route is limited to Shared. Camera availability still depends on macOS Wi-Fi discovery.
