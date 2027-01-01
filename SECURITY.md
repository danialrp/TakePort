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
