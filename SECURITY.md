# Security and privacy

TakePort can read shared recordings on a paired iPhone. Confirmed deletion can permanently remove an original. The login agent executes code in the local checkout, so keep that directory private and review updates before running them.

## Report a problem privately

Use [GitHub private vulnerability reporting](https://github.com/danialrp/TakePort/security/advisories/new) for security issues. Include the version, affected component, impact and a minimal reproduction with synthetic data. Do not post a vulnerability in a public issue. Never attach a real device profile, device identifier, pairing record, local URL, database, log or recording.

## Local data

- The private device identifier is in device.json. The operating system manages pairing.
- state/ contains filenames, history, status and local paths. The preview cache contains full-size video data in the current user's temporary directory.
- Permanent imports and resumable partials live under the selected destination. They survive application updates.
- The application and its rendered service configuration embed local paths. Do not distribute dist/ or a locally built application as a portable installer.
- Git ignore rules protect against accidental staging. Always inspect the actual staged content before pushing.

If a deletion result is uncertain, refresh the list and inspect the original device before acting. TakePort does not provide an undo operation.

## Outgoing media

Sending shares the selected files and embedded metadata with the paired iPhone. TakePort uses its own File Sharing folder and requests add-only access to Photos. Pair only trusted development Macs. A paired Mac with Device Hub access can submit files while the phone is locked after initial Photos authorization. Revoke TakePort’s add permission in iOS Settings to stop Photos saves. Photos may sync imported assets according to the user's existing iCloud settings. Keep receipts and staging data private. Never point the sender at a camera app container or modify the Photos database.

## Shared files

The Files queue contains source paths, file metadata and a device fingerprint. Keep it private along with hidden partials, publication requests and receipts. A receipt can contain a filename and a content hash. Removing a queue entry leaves transferred and partially transferred files in place.

The iPhone Share extension remembers access to the selected Shared folder in a local bookmark. Only select the folder inside TakePort. Any files placed there can be read by the paired Mac. Photos permission controls gallery saves independently. The Finder service queues your selection and waits for an explicit start.

## Optional receiver renewal

The renewal agent runs reviewed code from your checkout at login and on a timer. Keep the checkout private and inspect changes to the Python entry points and their imports. Setup pins a separate copy of the reviewed iOS sources. The snapshot includes the private team setting. The signed build, cached profiles, installation fingerprints, timestamps and Xcode output under `state/renewal/` are private. Even a hashed device or installation identifier should stay local.

Xcode manages account access and Keychain holds the signing key. A persistent codesign grant applies to other uses of that key. Enter credentials only in trusted macOS or Apple dialogs. [Disabling the renewal job](docs/OPERATIONS.md#optional-receiver-renewal) stops future checks and leaves Keychain permissions unchanged.

## Before publishing

Document the minimum supported operating systems and required dependencies. Omit the actual machine model, OS build, host name, private paths, device identifiers, local signing settings and exact device activity timestamps. Use synthetic data for screenshots and review both visible content and metadata.

Run `python3 tools/check_public.py` from the repository root after staging changes. It reads the Git index, checks common private file names and text patterns, and compares tracked content with local device and signing identifiers when available. Findings report categories without printing matched values. Also review the staged diff, images, commit author email and release notes. The scanner cannot recognize every private detail.

## Persistent transfers

The outgoing queue and journal contain local source paths, job identities and device-related fingerprints. Exclude the entire state directory from publications and support attachments. Health diagnostics run locally. A cleanup command is scoped to one unpublished receiver job. Never remove original media or clear working claims to troubleshoot a transfer.

## Editing exports

Review labels, trim ranges, automatic job state and exported projects are private. FCPXML can contain absolute file URLs, filenames, ratings and marker text. An exported folder may include original media and metadata. Keep it outside the checkout. Never attach personal XML, proxies or edits to a public report. The index check also flags FCPXML files, FCPXML bundles and camera video formats even if added by force.
