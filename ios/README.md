# Send from Mac to iPhone Photos

TakePort 1.3 for iPhone is the native receiver for TakePort 1.5 on Mac. It runs on iOS 17 or later. The Mac app still works on its own for imports. No other transfer app, cloud drive or network server is needed.

## Install on iPhone

1. Complete the [Mac setup](../README.md#install) and confirm the paired iPhone is visible over Wi-Fi. Install full [Xcode](https://apps.apple.com/app/xcode/id497799835) with iOS platform support. Command Line Tools alone cannot build the phone app.
2. Open [TakePort.xcodeproj](TakePort.xcodeproj) in Xcode. In Xcode Settings, add your Apple Account. Set your team in the ignored file `ios/Signing.local.xcconfig` with `DEVELOPMENT_TEAM = YOUR_TEAM_ID`. Confirm it under Signing & Capabilities in the TakePort target. Keep automatic signing and the identifier `com.danial.takeport.receiver`. If your team requires a different identifier, update both the Xcode target and the RECEIVER constant in send_photos.py to match.
3. Select your iPhone as the run destination. Follow [Apple’s device setup instructions](https://developer.apple.com/documentation/xcode/running-your-app-on-simulated-or-physical-devices) for pairing, signing and Developer Mode. Initial setup may require a cable. Click Run. The Mac sender requires Wi-Fi. Disconnect the cable before sending.

## Send

1. Open TakePort on iPhone once and allow it to **add** to Photos. Existing permission carries over on update. With Device Hub connected you can now lock your iPhone.
2. On Mac, drop one or several Finder files anywhere on the main TakePort window. Alternatively, open **Send to iPhone → Choose Files…**. Review the queue and remove unwanted items with the × control.
3. Click **Send to iPhone**. Files go one at a time. Files added during a send wait for the next click. **Stop After Current** leaves the rest queued. **Clear Queue** only clears rows on the Mac. Closing the window discards this temporary queue.
4. Wait for **Saved to Photos**. Check the iPhone Photos library. Originals and their embedded metadata are sent without transcoding. Photos can reject incompatible codecs, damaged media or files that do not fit. Supported extensions are JPG, JPEG, PNG, HEIC, HEIF, GIF, MOV, MP4 and M4V. Folders and symlinks are excluded. Live Photo pairs are separate files.

## Recovery

- **Paused** indicates a pre-publication problem. Check Wi-Fi, Device Hub pairing, available storage and the device clocks. Keep the Mac queue open and click Send again when ready. The standard file sharing path can resume verified partials. The Xcode path copies one file at a time and requires a fresh queue item if an incomplete payload remains. Removing the row or quitting loses the association with that partial. If the Mac source changed, remove the row and add it again.
- **Unconfirmed** means to check Photos first. Click **Check** on the Mac. If still unconfirmed, open TakePort on iPhone and check again. This only reads a receipt. An unacknowledged job can still complete when the receiver next opens. Never resend blindly.
- A crash or disconnect can leave an incomplete staging folder or an interrupted Photos transaction. TakePort never retries an ambiguous save. Inspect Photos before manually clearing any orphan from TakePort's own File Sharing documents. Never change MoviePro or Final Cut Camera files to fix an outgoing transfer.
- **Failed** indicates the iPhone rejected a job. Check Photos add permission in iOS Settings, file compatibility and available storage. The original remains on Mac.

See [the transfer contract](../specs/CONTRACTS.md) and [test guide](../docs/TESTING.md). The iOS target requires a separate device build and physical validation.


## Locked delivery

Drop files and click **Send to iPhone** on the Mac. Each queued file gets a separate background wake and save receipt. You do not need to open the iPhone app for each send or press Receive. Keep full Xcode installed at /Applications/Xcode.app, pair the same device in Device Hub and keep its cable disconnected. Only a paired localNetwork destination with the configured identifier qualifies. The camera import status may still show Offline while outgoing transfers work. After restarting the iPhone, unlock it once. Device Hub must be able to reach it over Wi-Fi, with Developer Mode enabled. TakePort uses the development tooling installed with Xcode. It cannot guarantee background runtime if the system suspends the receiver during a long save. Opening the app enables foreground reception automatically if already authorized.

## Keeping the receiver signed

A free [Personal Team provisioning profile](https://developer.apple.com/help/account/basics/about-your-developer-account/) lasts seven days. You can [enable automatic renewal on the Mac](../docs/OPERATIONS.md#optional-receiver-renewal) or rebuild and install manually with the same account. Automatic renewal requires full Xcode, access to its signing key, an active Mac login and a paired iPhone reachable over Wi-Fi during the renewal window. It follows [Apple’s Xcode profile refresh procedure](https://developer.apple.com/help/account/provisioning-profiles/edit-download-or-delete-profiles/). It cannot extend the lifetime Apple grants or bypass account prompts.

Before committing, confirm that no development team, signing identity or provisioning profile appears in the shared Xcode project.
