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
