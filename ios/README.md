# TakePort for iPhone

TakePort 2.0 for iPhone supports Shared files with Mac 2.0 and 2.1 and the Photos protocol used by Mac 1.6 through 2.1. The Mac 2.1 editing tools require no receiver upgrade. It runs on iOS 17 or later. The Mac app still works on its own for imports. No other transfer app, cloud drive or network server is needed.

## Install on iPhone

1. Complete the [Mac setup](../README.md#install) and confirm the paired iPhone is visible over Wi-Fi. Install full [Xcode](https://apps.apple.com/app/xcode/id497799835) with iOS platform support. Command Line Tools alone cannot build the phone app.
2. Open [TakePort.xcodeproj](TakePort.xcodeproj) in Xcode. In Xcode Settings, add your Apple Account. Set your team in the ignored file `ios/Signing.local.xcconfig` with `DEVELOPMENT_TEAM = YOUR_TEAM_ID`. Confirm it under Signing & Capabilities in the TakePort and TakePortShare targets. The extension adds a second development provisioning profile with the host identifier followed by .share. Keep automatic signing and the identifier `com.danial.takeport.receiver`. If your team requires a different identifier, update both the Xcode target and the RECEIVER constant in send_photos.py to match.
3. Select your iPhone as the run destination. Follow [Apple’s device setup instructions](https://developer.apple.com/documentation/xcode/running-your-app-on-simulated-or-physical-devices) for pairing, signing and Developer Mode. Initial setup may require a cable. Click Run. The Mac sender requires Wi-Fi. Disconnect the cable before sending.

## Shared files

Open TakePort once. In the **Files** tab tap **Add Files…** to copy documents from a provider. You can also use the system share sheet. Choose **More → TakePort** if the extension is hidden, then **Save to Shared**. On the first save select the **Shared** directory inside **On My iPhone → TakePort**. A local bookmark allows reuse until access expires. The extension copies each available attachment and reports how many succeeded. Providers that only offer text or links may require exporting a document first.

Use **Refresh** in the Mac Files tab to select and queue downloads. In the opposite direction the Mac requests a background launch for final verification. If the Mac is waiting for confirmation, open TakePort on iPhone and choose **Resume** on Mac. Refresh the Files tab on iPhone to see new items. Files stay local until you explicitly transfer them. Moving or removing a file on one side leaves the other copy alone. Leave the separate TakePortInbox folder alone during Photos transfers.

If using automatic renewal, repeat [setup](../docs/OPERATIONS.md#optional-receiver-renewal) with the signed 2.0 app after upgrading.

## Send

1. Open TakePort on iPhone once and allow it to **add** to Photos. Existing permission carries over on update. With Device Hub connected you can now lock your iPhone.
2. On Mac, drop one or several supported media files on the Send to iPhone tab. Alternatively, open **Send to iPhone → Choose Files…**. Review the queue and remove unwanted items with the × control.
3. Click **Send to iPhone**. Files go one at a time. Files added during a send wait for the next click. **Stop After Current** leaves the rest queued. **Pause** stops at a safe checkpoint before publication. **Clear Queue** clears queued, saved and failed rows on the Mac. Paused and unconfirmed rows survive. The queue is stored privately across launches.
4. Wait for **Saved to Photos**. Check the iPhone Photos library. Originals and their embedded metadata are sent without transcoding. Photos can reject incompatible codecs, damaged media or files that do not fit. Supported extensions are JPG, JPEG, PNG, HEIC, HEIF, GIF, MOV, MP4 and M4V. Folders and symlinks are excluded. Live Photo pairs are separate files.

## Recovery

- **Paused** means publication has not been confirmed or attempted. Use **Resume** for that row after checking Wi-Fi, permissions, storage and the original. Device Hub with receiver 1.4 uploads segments and reuses complete matching ones. Foreground AFC verifies its existing prefix. Earlier Device Hub receivers can require a new upload.
- **Health → Transfer recovery** lists inbox staging by transfer. Only a matching local job can resume. For abandoned uploads choose **Discard** and confirm. This removes the incomplete staging copy, never the Mac original, camera recordings or a saved Photos asset. A pending save or working claim requires a receipt check. A changed source requires a new queue row.
- **Unconfirmed** stops sending. Use **Check** to read the receipt, including after reopening TakePort. A missing acknowledgement can mean the photo was already saved. Check Photos before using **Review** to dismiss a still-unconfirmed row. Dismissing never cancels an in-flight save.
- Assembly needs temporary space on the iPhone for both segments and the assembled file before Photos imports it. Long background jobs can be interrupted by iOS. Leave enough space and inspect unconfirmed jobs before retrying.
- **Failed** indicates the iPhone rejected a job. Check Photos add permission in iOS Settings, file compatibility and available storage. The original remains on Mac.

See [the transfer contract](../specs/CONTRACTS.md) and [test guide](../docs/TESTING.md). The iOS target requires a separate device build and physical validation.


## Locked delivery

Drop files and click **Send to iPhone** on the Mac. Each queued file gets a separate background wake and save receipt. You do not need to open the iPhone app for each send or press Receive. Keep full Xcode installed at /Applications/Xcode.app, pair the same device in Device Hub and keep its cable disconnected. Only a paired localNetwork destination with the configured identifier qualifies. The camera import status may still show Offline while outgoing transfers work. After restarting the iPhone, unlock it once. Device Hub must be able to reach it over Wi-Fi, with Developer Mode enabled. TakePort uses the development tooling installed with Xcode. It cannot guarantee background runtime if the system suspends the receiver during a long save. Opening the app enables foreground reception automatically if already authorized.

## Keeping the receiver signed

A free [Personal Team provisioning profile](https://developer.apple.com/help/account/basics/about-your-developer-account/) lasts seven days. You can [enable automatic renewal on the Mac](../docs/OPERATIONS.md#optional-receiver-renewal) or rebuild and install manually with the same account. Automatic renewal requires full Xcode, access to its signing key, an active Mac login and a paired iPhone reachable over Wi-Fi during the renewal window. It follows [Apple’s Xcode profile refresh procedure](https://developer.apple.com/help/account/provisioning-profiles/edit-download-or-delete-profiles/). It cannot extend the lifetime Apple grants or bypass account prompts.

Before committing, confirm that no development team, signing identity or provisioning profile appears in the shared Xcode project.
