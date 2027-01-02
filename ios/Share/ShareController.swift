import UIKit
import UniformTypeIdentifiers

final class ShareController: UIViewController, UIDocumentPickerDelegate {
    private let status = UILabel()
    private let action = UIButton(type:.system)
    private let cancel = UIButton(type:.system)
    private var sources:[NSItemProvider] = []
    private var saved = 0
    private let bookmark = "takeport.shared.folder"
    private var done = false

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .systemBackground
        let title = UILabel()
        title.text = "TakePort"
        title.font = .preferredFont(forTextStyle:.largeTitle)
        status.numberOfLines = 0
        status.textColor = .secondaryLabel
        let items = extensionContext?.inputItems as? [NSExtensionItem] ?? []
        sources = items.flatMap { $0.attachments ?? [] }
        status.text = "\(sources.count) selected. Save to On My iPhone → TakePort → Shared, then open Files in TakePort on your Mac."
        action.configuration = .filled()
        action.setTitle("Save to Shared",for:.normal)
        action.isEnabled = !sources.isEmpty
        action.addTarget(self,action:#selector(save),for:.touchUpInside)
        cancel.setTitle("Cancel",for:.normal)
        cancel.addTarget(self,action:#selector(close),for:.touchUpInside)
        let stack = UIStackView(arrangedSubviews:[title,status,action,cancel])
        stack.axis = .vertical
        stack.spacing = 18
        stack.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.leadingAnchor.constraint(equalTo:view.safeAreaLayoutGuide.leadingAnchor,constant:24),
            stack.trailingAnchor.constraint(equalTo:view.safeAreaLayoutGuide.trailingAnchor,constant:-24),
            stack.centerYAnchor.constraint(equalTo:view.safeAreaLayoutGuide.centerYAnchor)
        ])
    }

    @objc private func close() {
        extensionContext?.completeRequest(returningItems:nil)
    }
    @objc private func save() {
        if done {close();return}
        var stale=false
        if let data=UserDefaults.standard.data(forKey:bookmark),
           let url=try? URL(resolvingBookmarkData:data,options:[],relativeTo:nil,bookmarkDataIsStale:&stale),
           !stale, begin(url) {return}
        let picker=UIDocumentPickerViewController(forOpeningContentTypes:[.folder],asCopy:false)
        picker.delegate=self
        status.text="Choose On My iPhone → TakePort → Shared. Open TakePort once if you don't see it."
        present(picker,animated:true)
    }
    func documentPicker(_ controller:UIDocumentPickerViewController,didPickDocumentsAt urls:[URL]) {
        guard let url=urls.first,begin(url) else {
            status.text="Choose the Shared folder inside TakePort. Open TakePort once to create it."
            return
        }
    }

    private func begin(_ folder:URL) -> Bool {
        guard folder.startAccessingSecurityScopedResource() else { return false }
        guard SharedFiles.linked(folder) else { folder.stopAccessingSecurityScopedResource(); return false }
        if let data=try? folder.bookmarkData(options:.minimalBookmark,includingResourceValuesForKeys:nil,relativeTo:nil) {
            UserDefaults.standard.set(data,forKey:bookmark)
        }
        action.isEnabled=false
        cancel.isEnabled=false
        Task {
            defer { folder.stopAccessingSecurityScopedResource() }
            for (index,provider) in sources.enumerated() {
                status.text="Saving \(index+1) of \(sources.count)…"
                if await Self.receive(provider,folder:folder) {saved += 1}
            }
            status.text="Saved \(saved) of \(sources.count) to Shared. Refresh Files on your Mac." +
                (saved < sources.count ? " Some items were unavailable. Try sharing them from Files." : "")
            done=true
            action.setTitle("Done",for:.normal)
            action.isEnabled=true
            cancel.isHidden=true
        }
        return true
    }

    nonisolated static func receive(_ provider:NSItemProvider,folder:URL) async -> Bool {
        if provider.hasItemConformingToTypeIdentifier(UTType.fileURL.identifier) {
            let success:Bool = await withCheckedContinuation { result in
                provider.loadItem(forTypeIdentifier:UTType.fileURL.identifier,options:nil) { item,_ in
                    let url=(item as? URL) ?? (item as? Data).flatMap { URL(dataRepresentation:$0,relativeTo:nil) }
                    guard let url,url.isFileURL else { result.resume(returning:false); return }
                    let scoped=url.startAccessingSecurityScopedResource()
                    defer {if scoped {url.stopAccessingSecurityScopedResource()}}
                    result.resume(returning:(try? SharedFiles.copy(url,name:url.lastPathComponent,to:folder)) != nil)
                }
            }
            if success {return true}
        }
        guard let id=provider.registeredTypeIdentifiers.first(where:{
            $0 != UTType.fileURL.identifier && UTType($0)?.conforms(to:.data) == true
        }) else {return false}
        let suggested = provider.suggestedName
        return await withCheckedContinuation { result in
            provider.loadFileRepresentation(forTypeIdentifier:id) { temporary,_ in
                guard let file=temporary else {result.resume(returning:false);return}
                var name=suggested ?? file.lastPathComponent
                if (name as NSString).pathExtension.isEmpty,let ext=UTType(id)?.preferredFilenameExtension { name += "."+ext }
                result.resume(returning:(try? SharedFiles.copy(file,name:name,to:folder)) != nil)
            }
        }
    }
}
