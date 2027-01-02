import SwiftUI
import Photos
#if os(iOS)
import UIKit
#endif

@main
struct TakePortReceiver: App {
    @Environment(\.scenePhase) private var phase
    #if os(iOS)
    @UIApplicationDelegateAdaptor(TransferDelegate.self) var delegate
    #endif
    var body: some Scene {
        WindowGroup {
            #if os(iOS)
            TabView {
                ReceiveView().tabItem {Label("Photos",systemImage:"photo")}
                FilesView().tabItem {Label("Files",systemImage:"folder")}
            }.preferredColorScheme(.dark)
            .task(id:phase) {
                while phase == .active && !Task.isCancelled {
                    _ = await Task.detached { SharedFiles.publishPending() }.value
                    try? await Task.sleep(for:.seconds(2))
                }
            }
            #else
            ReceiveView()
            #endif
        }
    }
}

struct ReceiveView: View {
    @Environment(\.scenePhase) private var phase
    @State private var enabled = true
    @State private var running = false
    @State private var message = ""
    @State private var denied = false
    private let inbox = Inbox(root: URL.documentsDirectory.appendingPathComponent("TakePortInbox", isDirectory: true))

    var body: some View {
        VStack(spacing: 20) {
            Spacer()
            Image("Mark").resizable().scaledToFit().frame(width: 86, height: 86)
            VStack(spacing: 4) {
                Text("TakePort").font(.system(size: 36, weight: .bold, design: .rounded))
                    .foregroundStyle(Color(red: 1, green: 0.77, blue: 0.12))
                Text("by Danial Panah").foregroundStyle(.secondary)
            }
            Spacer()
            Label(running ? "Ready to receive" : "Mac to Photos",
                  systemImage: running ? "wifi" : "photo.on.rectangle.angled").font(.title2.bold())
            Text("On your paired Mac, add photos and videos and click Send to iPhone. With Device Hub connected, you can lock this iPhone.")
                .foregroundStyle(.secondary)
            Text(message).font(.callout).lineLimit(4).frame(minHeight: 60)
            Spacer()
            #if os(iOS)
            if denied {
                Button("Open Settings") { UIApplication.shared.open(URL(string: UIApplication.openSettingsURLString)!) }
            }
            #endif
            if !enabled && !denied {
                Button("Retry connection") { enabled = true }
                    .buttonStyle(.borderedProminent).tint(.blue)
            }
            Text("Add-only access · Wi-Fi only").font(.footnote).foregroundStyle(.secondary)
        }
        .multilineTextAlignment(.center).padding(28).preferredColorScheme(.dark)
        .onChange(of: phase) { _, next in
            if next == .active { enabled = true }
        }
        .task(id: enabled && phase == .active) {
            guard enabled, phase == .active else { return }
            await listen()
        }
    }

    @MainActor private func listen() async {
        // A foreground transition can race a previous PhotoKit completion.
        // Let the older task close its heartbeat before starting this session.
        while running {
            do { try await Task.sleep(for: .milliseconds(100)) }
            catch { return }
        }
        guard !Task.isCancelled else { return }
        let permission = await PHPhotoLibrary.requestAuthorization(for: .addOnly)
        if Task.isCancelled { return }
        denied = permission != .authorized && permission != .limited
        guard !denied else {
            message = "Allow TakePort to add photos and videos in Settings."
            enabled = false
            return
        }
        running = true
        defer {
            inbox.close()
            running = false
        }
        do {
            try inbox.open()
            message = "Waiting for files…"
            while !Task.isCancelled {
                try inbox.heartbeat()
                if let result = try await inbox.consume(save: Self.addToPhotos) { message = result }
                try await Task.sleep(for: .seconds(1))
            }
        } catch is CancellationError {
            message = ""
        } catch {
            message = "Inbox unavailable. Check free space and try again."
            enabled = false
        }
    }

    nonisolated static func addToPhotos(_ media: Inbox.Manifest, _ file: URL) async throws {
        let permission = PHPhotoLibrary.authorizationStatus(for: .addOnly)
        guard permission == .authorized || permission == .limited else { throw Inbox.Problem.invalid }
        try await PHPhotoLibrary.shared().performChanges {
            let asset = PHAssetCreationRequest.forAsset()
            let options = PHAssetResourceCreationOptions()
            options.originalFilename = media.name
            asset.addResource(with: media.video ? .video : .photo, fileURL: file, options: options)
        }
    }
}

#if os(iOS)
// Device Hub can cold-launch the receiver or deliver a fetch to a running app.
// Never prompt for access in the background or touch foreground-only jobs.
@MainActor final class TransferDelegate: NSObject, UIApplicationDelegate {
    private let inbox = Inbox(root: URL.documentsDirectory.appendingPathComponent("TakePortInbox", isDirectory: true))
    private var processing = false
    private var requested = false
    private var callbacks: [(UIBackgroundFetchResult) -> Void] = []

    func application(_ app: UIApplication, didFinishLaunchingWithOptions options: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        try? SharedFiles.prepare()

        start()
        return true
    }

    func application(_ app: UIApplication, performFetchWithCompletionHandler callback: @escaping (UIBackgroundFetchResult) -> Void) {
        callbacks.append(callback)
        start()
    }

    private func start() {
        requested = true
        guard !processing else { return }
        processing = true
        Task {
            var result = UIBackgroundFetchResult.noData
            do {
                try inbox.open()
                repeat {
                    requested = false
                    if await Task.detached(operation:{SharedFiles.publishPending()}).value {result = .newData}
                    if let message = try await inbox.consume(backgroundOnly: true, save: ReceiveView.addToPhotos) {
                        result = message.hasPrefix("Saved to Photos") ? .newData : .failed
                    }
                } while requested
            } catch { result = .failed }
            let finished = callbacks
            callbacks.removeAll()
            processing = false
            for callback in finished { callback(result) }
        }
    }
}
#endif
