# Contributing to TakePort

**Forks, feature requests and pull requests are welcome.** TakePort aims to make file transfer between iPhone and Mac fast and easy over Wi-Fi. Current workflows cover two-way Shared file transfers, camera imports and sending media to iPhone Photos. We welcome contributions for other kinds of files, too.

[Suggest an app or file type](https://github.com/danialrp/TakePort/issues/new) · [Fork the repository](https://github.com/danialrp/TakePort/fork) · [Open a pull request](https://github.com/danialrp/TakePort/compare)

## Extend file transfer support

- **Another iPhone app** · Identify its bundle ID and confirm which files it exposes through shared Documents. Describe how to recognize complete files and what happens if the app is missing. Review the allowlist, example profile, UI filters and destination folders together.
- **Another file type** · Explain how to check completeness and content integrity. The current importer expects a video stream from ffprobe. A new format may need its own validator, a different preview or an import-only option. Keep the existing video checks intact.
- **Shared files** · Check the [Files contract](specs/CONTRACTS.md#shared-files-in-20). Exercise both directions with synthetic files and test the Finder and Share entry points separately.
- **Mac to Photos** · Keep the format lists in the Swift queue, Python sender and Swift receiver aligned. Test both delivery paths, missing permissions and uncertain receipts with the [isolated fixtures](docs/TESTING.md#end-to-end-simulation-on-mac).
- **Receiver renewal** · Run [the renewal tests](docs/TESTING.md#personal-team-renewal) with synthetic signing and device data. Keep real provisioning, installation and Keychain prompts out of automated checks.
- **Transfer performance** · Share reproducible measurements with the sample size, network conditions and elapsed time. Distinguish first download, resumed transfer and reuse of a cached file.

Use synthetic fixtures. Test interrupted transfers and existing filenames. Keep new sources read-only on the phone unless a destructive feature is separately designed and reviewed.

## Before submitting

Start with [the development guide](AGENTS.md) and [the product specification](specs/PRODUCT.md). Use a separate checkout for experiments. A live install executes the Python files in its checkout.

1. Describe the current behavior, the intended behavior and a minimal reproduction using synthetic media.
2. Keep each change focused. Preserve Wi-Fi-only access, explicit import selection, stable IDs and the single-file deletion safeguards.
3. Run the [test matrix](docs/TESTING.md) for the affected paths. Add a regression test. For interface changes check both appearances, keyboard navigation and disabled controls.
4. Update the README or specs when behavior changes. List the tests run and distinguish simulations from device checks. Describe compatibility using project requirements. Omit machine details, installed tool versions, account information and exact activity times.
5. Run `python3 tools/check_public.py` after staging. Inspect the staged diff and verify the author and committer use a public-safe email. Never include recordings, device identifiers, raw logs, local paths, pairing data or generated builds. Use synthetic names in screenshots.

Do not run a production deletion to demonstrate a change. Security reports belong in the [private reporting process](SECURITY.md).
