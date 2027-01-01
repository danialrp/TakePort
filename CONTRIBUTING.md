# Contributing to TakePort

Start with [the development guide](AGENTS.md) and [the product specification](specs/PRODUCT.md). Use a separate checkout for experiments. A live install executes the Python files in its checkout.

1. Describe the current behavior, the intended behavior and a minimal reproduction using synthetic media.
2. Keep each change focused. Preserve Wi-Fi-only access, explicit import selection, stable IDs and the single-file deletion safeguards.
3. Run the [test matrix](docs/TESTING.md) for the affected paths. Add a regression test. For interface changes check both appearances, keyboard navigation and disabled controls.
4. Update the README or specs when behavior changes. In your pull request, identify the macOS and Python versions, tests run and any checks that used real hardware.
5. Inspect the staged diff. Never include recordings, device identifiers, raw logs, local paths, pairing data or generated builds. Use synthetic names in screenshots.

Do not run a production deletion to demonstrate a change. Security reports belong in the [private reporting process](SECURITY.md).
