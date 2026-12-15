// SPDX-License-Identifier: MIT
import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct Options: Decodable {
    let python: String
    let output: String
    let notes: String?
    let path: String
}
struct Event: Decodable {
    let index: Int
    let state: String
    let message: String
    var folder: String?
}
struct Job: Identifiable {
    let id = UUID()
    let name: String
    var event: Event
}

final class Lifecycle: NSObject, NSApplicationDelegate {
    static weak var current: Process?
    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        NSApp.activate(ignoringOtherApps: true)
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ notification: Notification) {
        if let p = Lifecycle.current, p.isRunning { p.terminate() }
    }
}

@MainActor final class Library: ObservableObject {
    @Published var links = ""
    @Published var asr = false
    @Published var running = false
    @Published var jobs = [Job]()
    @Published var status = ""
    let config: Options?
    @Published var notes = UserDefaults.standard.string(forKey:"notesFolder")
    func chooseNotes() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.prompt = "將研究卡寫到這裡"
        panel.message = "選擇 Obsidian 筆記資料夾。影片會保留在本機，已有的筆記會保留。"
        if let path = notes ?? config?.notes {
            panel.directoryURL = URL(fileURLWithPath:path, isDirectory:true)
        }
        if panel.runModal() == .OK, let path=panel.url?.path {
            notes=path
            UserDefaults.standard.set(path,forKey:"notesFolder")
            status="已連接，下次執行會寫入筆記。"
        }
    }
    func disconnect() {
        notes=nil
        UserDefaults.standard.removeObject(forKey:"notesFolder")
        status="只在本機影片資料夾保存研究卡。"
    }
    private var process: Process?
    init() {
        let url = Bundle.main.resourceURL!.appendingPathComponent("settings.json")
        config = try? JSONDecoder().decode(Options.self, from: Data(contentsOf: url))
        if config == nil { status = "找不到設定，請重新執行安裝程式。" }
    }
    var items: [String] {
        links.components(separatedBy:.newlines).map{$0.trimmingCharacters(in:.whitespaces)}.filter{!$0.isEmpty}
    }
    func append(_ text:String) {
        links = (items + [text]).joined(separator:"\n")
    }
    func choose() {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = true
        panel.canChooseDirectories = false
        panel.allowedContentTypes = ["mov","mp4","webm","mkv","m4v"].compactMap{UTType(filenameExtension:$0)}
        if panel.runModal() == .OK {
            for url in panel.urls { append(url.path) }
        }
    }
    func open(_ dir: String) {
        NSWorkspace.shared.open(URL(fileURLWithPath:dir))
    }
    func stop() {
        if let p=process, p.isRunning { status="正在停止…"; p.terminate() }
    }
    func start() {
        guard !running, let config, (1...10).contains(items.count) else {return}
        let sources=items
        guard FileManager.default.isExecutableFile(atPath:config.python) else {
            status="找不到本機執行環境，請重新安裝或接回磁碟。"; return
        }
        jobs=sources.enumerated().map{i,s in
            let label = s.hasPrefix("/") ? URL(fileURLWithPath:s).lastPathComponent : String(s.prefix(while:{$0 != "?" && $0 != "#"}))
            return Job(name:label,event:Event(index:i,state:"queued",message:"等待處理"))
        }
        let p = Process(), input = Pipe(), output = Pipe()
        p.executableURL = URL(fileURLWithPath:config.python)
        var args = ["-I", Bundle.main.resourceURL!.appendingPathComponent("scripts/research.py").path,
                    "--out",config.output,"--stdin"]
        if asr {args.append("--asr")}
        if let path=notes { args += ["--notes",path, "--existing-notes"] }
        p.arguments = args
        p.standardInput = input
        p.standardOutput = output
        p.standardError = FileHandle.nullDevice
        p.environment = ["PATH":config.path,"HOME":NSHomeDirectory(),"LANG":"en_US.UTF-8",
                         "TMPDIR":NSTemporaryDirectory(),"HF_HUB_OFFLINE":"1"]
        do {
            var payload = try JSONEncoder().encode(sources)
            payload.append(10)
            try p.run()
            process=p
            Lifecycle.current=p
            running=true
            status="正在處理 \(sources.count) 項"
            Task {
                do {
                    for try await line in output.fileHandleForReading.bytes.lines {
                        if let event = try? JSONDecoder().decode(Event.self,from:Data(line.utf8)),
                           jobs.indices.contains(event.index) {
                            jobs[event.index].event = event
                        }
                    }
                } catch { status="讀取進度失敗。" }
                p.waitUntilExit()
                running=false
                process=nil
                let completed = jobs.filter{$0.event.folder != nil}.count
                for j in jobs.indices where ["queued","busy"].contains(jobs[j].event.state) {
                    jobs[j].event=Event(index:j,state:"failed",message:"已停止或未完成，請核對本機工具和儲存位置。")
                }
                status="已保存或沿用 \(completed) 項　·　未完成 \(jobs.count-completed) 項"
            }
            let data = payload
            DispatchQueue.global().async {
                try? input.fileHandleForWriting.write(contentsOf:data)
                try? input.fileHandleForWriting.close()
            }
        } catch {
            if p.isRunning {p.terminate()}
            status="無法執行，請檢查本機安裝。"
        }
    }
}

struct Workbench: View {
    @StateObject private var lib = Library()
    let accent = Color(red:0.04,green:0.49,blue:0.46)
    var body: some View {
        VStack(alignment:.leading,spacing:15) {
            HStack(spacing:14) {
                Image(systemName:"play.rectangle.on.rectangle.fill").font(.system(size:34)).foregroundStyle(accent)
                VStack(alignment:.leading,spacing:3){
                    Text("影片研究").font(.system(size:25,weight:.bold))
                    Text("FRAMEPOCKET    /    LOCAL RESEARCH").font(.system(size:10,weight:.semibold)).tracking(1.3).foregroundStyle(.secondary)
                }
                Spacer()
                if let dir=lib.notes {
                    Menu("Obsidian 已連接") {
                        Button("打開筆記資料夾"){lib.open(dir)}
                        Button("更改資料夾"){lib.chooseNotes()}
                        Button("中斷連接"){lib.disconnect()}
                    }.fixedSize().disabled(lib.running).help(dir)
                } else {
                    Button("連接 Obsidian",systemImage:"note.text.badge.plus"){lib.chooseNotes()}
                        .disabled(lib.running)
                }
                Button("影片資料夾",systemImage:"folder"){if let c=lib.config{lib.open(c.output)}}
            }
            Divider()
            HStack {
                Text("公開影片連結").font(.headline)
                Text("每行一項").foregroundStyle(.secondary)
                Spacer()
                Button("貼上連結",systemImage:"doc.on.clipboard"){
                    if let s=NSPasteboard.general.string(forType:.string) {lib.append(s)}
                }.disabled(lib.running)
                Button("加入本機影片",systemImage:"plus"){lib.choose()}.disabled(lib.running)
                Button("清空"){lib.links=""}.disabled(lib.running || lib.links.isEmpty)
            }
            ZStack(alignment:.topLeading) {
                TextEditor(text:$lib.links).font(.system(size:14)).scrollContentBackground(.hidden)
                    .disabled(lib.running).padding(9)
                if lib.links.isEmpty {
                    Text("貼上單支影片、Reel、Shorts 或貼文的網址\n也可以加入已獲授權的 MP4、MOV、WebM、M4V 或 MKV。")
                        .font(.system(size:14)).foregroundStyle(.secondary).lineSpacing(5)
                        .padding(.leading,14).padding(.top,10).allowsHitTesting(false)
                }
            }.frame(minHeight:92,maxHeight:126).background(Color(nsColor:.textBackgroundColor))
                .clipShape(RoundedRectangle(cornerRadius:10)).overlay(RoundedRectangle(cornerRadius:10).stroke(.quaternary))
            HStack {
                Text("YouTube · Instagram · Threads · Facebook · TikTok · X · Vimeo · Reddit · Bluesky · Bilibili")
                    .font(.caption).foregroundStyle(.secondary)
                Spacer()
                Text("\(lib.items.count) / 10").monospacedDigit().foregroundStyle(lib.items.count>10 ? Color.red : Color.secondary)
            }
            HStack {
                Toggle("本機轉錄",isOn:$lib.asr).toggleStyle(.switch).disabled(lib.running).tint(accent)
                Text("TXT · SRT · VTT").font(.caption).foregroundStyle(.secondary)
                Spacer()
                if lib.running {
                    ProgressView().controlSize(.small)
                    Button("停止",role:.destructive){lib.stop()}.controlSize(.large)
                } else {
                    Button("下載並建立研究卡",systemImage:"arrow.down.circle.fill"){lib.start()}
                        .controlSize(.large).buttonStyle(.borderedProminent).tint(accent)
                        .disabled(!(1...10).contains(lib.items.count) || lib.config==nil)
                        .keyboardShortcut(.return,modifiers:.command)
                }
            }
            Text("僅處理你有權使用的單支影片。每支最多 500 MiB、60 分鐘。受登入或平台限制時會停止該項。")
                .font(.caption).foregroundStyle(.secondary)
            Divider()
            HStack {
                Text("本次研究").font(.headline)
                Spacer()
                Text(lib.status).foregroundStyle(.secondary).font(.callout)
            }
            if lib.jobs.isEmpty {
                VStack(spacing:8){
                    Image(systemName:"rectangle.stack").font(.title2).foregroundStyle(accent)
                    Text("影片、時間碼截圖和研究筆記會一起保存").foregroundStyle(.secondary)
                    Text(lib.config?.output ?? "").font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
                }.frame(maxWidth:.infinity,maxHeight:.infinity).background(accent.opacity(0.055)).cornerRadius(12)
            } else {
                ScrollView {
                    VStack(spacing:10){
                        ForEach(lib.jobs){job in
                            HStack(spacing:10){
                                Image(systemName:job.event.folder != nil ? "checkmark.circle.fill" : job.event.state=="failed" ? "exclamationmark.circle" : "circle.dotted")
                                    .foregroundStyle(job.event.state=="failed" ? Color.orange : accent)
                                VStack(alignment:.leading,spacing:3){
                                    Text(job.name).lineLimit(1).truncationMode(.middle).textSelection(.enabled)
                                    Text(job.event.message).font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
                                }
                                Spacer()
                                if let dir=job.event.folder {
                                    Button("研究卡"){lib.open(dir+"/research.md")}
                                    Button("播放"){lib.open(dir+"/video.mp4")}
                                    Button("顯示"){lib.open(dir)}
                                }
                            }.padding(10).background(Color.secondary.opacity(0.065)).cornerRadius(9)
                        }
                    }
                }
            }
        }.padding(24).frame(minWidth:725,idealWidth:790,minHeight:560,idealHeight:635)
    }
}

@main
struct ResearchApp: App {
    @NSApplicationDelegateAdaptor(Lifecycle.self) var lifecycle
    var body: some Scene {
        Window("DL Anything You Want", id:"research"){Workbench()}
            .windowResizability(.contentMinSize)
    }
}
