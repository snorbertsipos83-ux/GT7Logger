import SwiftUI

@main
struct GT7LoggerApp: App {
    var body: some Scene {
        WindowGroup { ContentView() }
    }
}

struct ContentView: View {
    @StateObject private var log = Logger()
    @State private var note = ""

    private let heartbeats: [Character] = ["A", "B", "C", "~"]

    var body: some View {
        NavigationStack {
            Form {
                Section("Beállítás") {
                    HStack {
                        Text("PS5 IP-címe")
                        TextField("192.168.1.50", text: $log.ps5IP)
                            .keyboardType(.numbersAndPunctuation)
                            .autocorrectionDisabled()
                            .textInputAutocapitalization(.never)
                            .multilineTextAlignment(.trailing)
                    }
                    .disabled(log.isRecording)
                    Picker("Csomagtípus", selection: $log.heartbeat) {
                        ForEach(heartbeats, id: \.self) { Text(String($0)).tag($0) }
                    }
                    .pickerStyle(.segmented)
                }

                Section {
                    Button {
                        log.isRecording ? log.stop() : log.start()
                    } label: {
                        Text(log.isRecording ? "Felvétel leállítása" : "Felvétel indítása")
                            .font(.title3.bold())
                            .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(log.isRecording ? .red : .green)
                    .listRowInsets(EdgeInsets())

                    Text(log.status).font(.subheadline)
                }

                if log.isRecording {
                    experimentSection
                    markerSection
                    liveSection
                } else {
                    experimentListSection
                }

                Section("Felvételek") {
                    if log.sessions.isEmpty {
                        Text("Még nincs felvétel").foregroundStyle(.secondary)
                    }
                    ForEach(log.sessions, id: \.self) { url in
                        HStack {
                            VStack(alignment: .leading) {
                                Text(url.deletingPathExtension().lastPathComponent).font(.subheadline)
                                Text(sizeText(url)).font(.caption).foregroundStyle(.secondary)
                            }
                            Spacer()
                            ShareLink(item: url) { Image(systemName: "square.and.arrow.up") }
                        }
                        .swipeActions { Button("Törlés", role: .destructive) { log.delete(url) } }
                    }
                }
            }
            .navigationTitle("GT7 adatrögzítő")
        }
    }

    // MARK: - Részek

    @ViewBuilder private var experimentSection: some View {
        Section("Kísérlet") {
            if let e = log.experiment {
                Text(e.title).font(.headline)
                Text("\(log.stepIndex + 1). / \(e.steps.count) lépés").foregroundStyle(.secondary)
                Text(e.steps[log.stepIndex].text).font(.title3)
                if let r = log.stepRemaining {
                    Text("\(r) mp").font(.system(size: 48, weight: .bold, design: .rounded))
                        .frame(maxWidth: .infinity)
                }
                HStack {
                    Button("Következő") { log.nextStep() }.buttonStyle(.borderedProminent)
                    Spacer()
                    Button("Megszakítás", role: .destructive) { log.cancelExperiment() }
                }
            } else {
                ForEach(Experiments.all) { e in
                    Button { log.startExperiment(e) } label: {
                        VStack(alignment: .leading) {
                            Text(e.title)
                            Text(e.goal).font(.caption).foregroundStyle(.secondary)
                        }
                    }
                }
            }
        }
    }

    private var experimentListSection: some View {
        Section("Kísérletek (felvétel közben indíthatók)") {
            ForEach(Experiments.all) { e in
                VStack(alignment: .leading) {
                    Text(e.title)
                    Text(e.goal).font(.caption).foregroundStyle(.secondary)
                }
            }
        }
    }

    private var markerSection: some View {
        Section("Jelölés") {
            Button { log.mark() } label: {
                Text("JELÖLÉS (\(log.markerCount))")
                    .font(.title2.bold())
                    .frame(maxWidth: .infinity, minHeight: 70)
            }
            .buttonStyle(.bordered)
            .listRowInsets(EdgeInsets())
            HStack {
                TextField("Jegyzet (pl. hasmagasság −5 mm)", text: $note)
                Button("Mentés") {
                    guard !note.isEmpty else { return }
                    log.mark("JEGYZET | \(note)")
                    note = ""
                }
            }
        }
    }

    private var liveSection: some View {
        Section("Élő adatok (\(log.packetsPerSecond) csomag / mp)") {
            row("Sebesség", String(format: "%.0f km/h", log.stats.speedKmh))
            row("Fordulat", String(format: "%.0f", log.stats.rpm))
            row("Fokozat / Gáz / Fék", "\(log.stats.gear) / \(log.stats.throttle) / \(log.stats.brake)")
            row("Kör", "\(log.stats.lap)")
            ForEach(log.stats.sizes.keys.sorted(), id: \.self) { k in
                row("Csomag: \(k)", "\(log.stats.sizes[k] ?? 0) db")
            }
            ForEach(Array(log.stats.unknownD4.enumerated()), id: \.offset) { i, v in
                row(String(format: "? 0x%02X", 0xD4 + i * 4), String(format: "%.4f", v))
            }
            ForEach(log.stats.unknownTilde, id: \.self) { Text("? \($0)").font(.system(.body, design: .monospaced)) }
        }
    }

    private func row(_ name: String, _ value: String) -> some View {
        HStack {
            Text(name)
            Spacer()
            Text(value).font(.system(.body, design: .monospaced))
        }
    }

    private func sizeText(_ url: URL) -> String {
        let bytes = (try? url.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? 0
        return ByteCountFormatter.string(fromByteCount: Int64(bytes), countStyle: .file)
    }
}
