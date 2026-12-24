import Foundation
import Network

/// A small HTTP receiver on this iPhone's own loopback address. The Shortcut
/// posts what it reads here, so messages go from Shortcuts to this app and
/// never leave the phone. It answers on 127.0.0.1 only, and every request must
/// carry the token this app handed the Shortcut for the current export.
final class LocalReceiver: @unchecked Sendable {
    /// Messages. Notes listen on their own port (NotesEngine.port), so the two
    /// exports never share a token or a request.
    static let port: UInt16 = 47821

    let port: UInt16
    /// The largest request body that is not a file. A batch of 500 messages is well
    /// under 32 MB; forty long notes can be more, so Notes allow more.
    let maxBody: Int

    init(port: UInt16 = LocalReceiver.port, maxBody: Int = 32 << 20) {
        self.port = port
        self.maxBody = maxBody
    }

    struct Request: Sendable {
        let path: String
        let headers: [String: String]
        let body: Data
        /// Where the body went, for a request that carries a file, and whether all of it
        /// got there: a phone that runs out of storage can keep half a video.
        let file: URL?
        var isCut = false

        var token: String? { headers["x-unbubble-token"] }
    }

    typealias Handler = @Sendable (Request) async -> Data

    private let queue = DispatchQueue(label: "me.justlay.unbubble.receiver")
    private var listener: NWListener?
    private var handler: Handler?
    /// The current export's token. A file upload is refused before a byte of it
    /// is written unless it carries this token.
    private let tokenLock = NSLock()
    private var allowedToken = ""
    /// Bytes are arriving from the current export's Shortcut: a long video takes a while.
    /// Called at most once a second.
    var onActivity: (@Sendable () -> Void)?
    private var lastActivity = Date.distantPast

    func allow(token: String) {
        tokenLock.withLock { allowedToken = token }
    }

    func accepts(_ token: String?) -> Bool {
        tokenLock.withLock { !allowedToken.isEmpty && token == allowedToken }
    }

    func start(handler: @escaping Handler) {
        queue.async { [self] in
            self.handler = handler
            open()
        }
    }

    /// iOS can take a listener away while the app is suspended, and it may still call itself
    /// ready. Closing a good one refuses whatever the Shortcut sends in the next fifth of a
    /// second, which ends the run, so it is knocked on first and replaced only if nobody
    /// answers.
    func refresh() {
        queue.async { [self] in
            guard listener != nil else { return open() }
            let knock = NWConnection(host: "127.0.0.1", port: NWEndpoint.Port(rawValue: port)!, using: .tcp)
            var isSettled = false
            func settle(_ isOpen: Bool) {
                guard !isSettled else { return }
                isSettled = true
                knock.cancel()
                if !isOpen {
                    listener?.cancel()
                    listener = nil
                    open()
                }
            }
            knock.stateUpdateHandler = { state in
                switch state {
                case .ready: settle(true)
                case .failed, .waiting: settle(false)
                default: break
                }
            }
            knock.start(queue: queue)
            queue.asyncAfter(deadline: .now() + 1) { settle(false) }
        }
    }

    private func open() {
        guard listener == nil else { return }
        let parameters = NWParameters.tcp
        parameters.allowLocalEndpointReuse = true
        parameters.requiredLocalEndpoint = .hostPort(host: "127.0.0.1", port: NWEndpoint.Port(rawValue: port)!)
        guard let created = try? NWListener(using: parameters) else { return }
        created.newConnectionHandler = { [weak self] connection in self?.accept(connection) }
        created.stateUpdateHandler = { [weak self, weak created] state in
            guard let self, case .failed = state else { return }
            // The port can take a moment to come free.
            self.queue.asyncAfter(deadline: .now() + 0.2) {
                guard let created, self.listener === created else { return }
                created.cancel()
                self.listener = nil
                self.open()
            }
        }
        created.start(queue: queue)
        listener = created
    }

    private func accept(_ connection: NWConnection) {
        connection.start(queue: queue)
        read(connection, Incoming(receiver: self, maxBody: maxBody))
    }

    private func read(_ connection: NWConnection, _ incoming: Incoming) {
        connection.receive(minimumIncompleteLength: 1, maximumLength: 1 << 20) { [weak self] data, _, finished, error in
            guard let self else { return }
            if let data {
                incoming.add(data)
                if incoming.isOurs, -self.lastActivity.timeIntervalSinceNow > 1 {
                    self.lastActivity = Date()
                    self.onActivity?()
                }
            }
            if incoming.takeContinueRequest() {
                connection.send(content: Data("HTTP/1.1 100 Continue\r\n\r\n".utf8), completion: .idempotent)
            }
            if let request = incoming.request {
                self.respond(to: request, on: connection)
            } else if finished || error != nil || incoming.isBroken {
                incoming.discard()
                connection.cancel()
            } else {
                self.read(connection, incoming)
            }
        }
    }

    private func respond(to request: Request, on connection: NWConnection) {
        guard let handler else { connection.cancel(); return }
        Task {
            let body = await handler(request)
            var reply = Data("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: \(body.count)\r\nConnection: close\r\n\r\n".utf8)
            reply.append(body)
            connection.send(content: reply, completion: .contentProcessed { _ in connection.cancel() })
        }
    }

    /// One request as it arrives. A file's body goes straight to disk, so a
    /// long video never sits in memory.
    private final class Incoming {
        private weak var receiver: LocalReceiver?
        private let maxBody: Int
        init(receiver: LocalReceiver, maxBody: Int) {
            self.receiver = receiver
            self.maxBody = maxBody
        }

        private var buffer = Data()
        private var path: String?
        private var headers: [String: String] = [:]
        private var body = Data()
        private var sink: FileHandle?
        private var file: URL?
        private var left = 0
        private var chunked = false
        private var chunkLeft = 0
        private var chunkEnding = false
        private var wantsContinue = false
        private var complete = false
        private(set) var isBroken = false
        /// From the current export's Shortcut. A file that isn't is read to its end and
        /// dropped: a refused connection would end that run with an error.
        private(set) var isOurs = false
        private var isDropped = false
        private var isCut = false

        /// Anything bigger than the receiver's `maxBody` isn't the Shortcut and is
        /// dropped before it can fill memory. Files go to disk.
        static let maxHead = 64 << 10
        static let maxFile = 4 << 30
        private var received = 0

        var request: Request? {
            guard complete, let path else { return nil }
            try? sink?.close()
            sink = nil
            return Request(path: path, headers: headers, body: body, file: file, isCut: isCut)
        }

        func takeContinueRequest() -> Bool {
            defer { wantsContinue = false }
            return wantsContinue
        }

        func add(_ data: Data) {
            received += data.count
            guard !isBroken else { return }
            if received > (sink == nil && !isDropped ? Self.maxHead + maxBody : Self.maxHead + Self.maxFile) {
                isBroken = true
                return
            }
            buffer.append(data)
            if path == nil { readHead() }
            guard path != nil, !complete else { return }
            if chunked { readChunks() } else { readBody() }
        }

        func discard() {
            try? sink?.close()
            sink = nil
            if let file { try? FileManager.default.removeItem(at: file) }
        }

        private func readHead() {
            guard let end = buffer.range(of: Data("\r\n\r\n".utf8)) else {
                if buffer.count > Self.maxHead { isBroken = true }
                return
            }
            guard let head = String(data: buffer[buffer.startIndex..<end.lowerBound], encoding: .utf8) else { isBroken = true; return }
            let lines = head.components(separatedBy: "\r\n")
            let parts = lines.first?.components(separatedBy: " ") ?? []
            guard parts.count >= 2 else { isBroken = true; return }
            for line in lines.dropFirst() {
                let pair = line.split(separator: ":", maxSplits: 1).map { $0.trimmingCharacters(in: .whitespaces) }
                if pair.count == 2 { headers[pair[0].lowercased()] = pair[1] }
            }
            left = max(0, Int(headers["content-length"] ?? "") ?? 0)
            if !parts[1].hasSuffix("/file"), left > maxBody { isBroken = true; return }
            chunked = headers["transfer-encoding"]?.lowercased().contains("chunked") == true
            wantsContinue = headers["expect"]?.lowercased().contains("100-continue") == true
            buffer = Data(buffer[end.upperBound...])
            isOurs = receiver?.accepts(headers["x-unbubble-token"]) == true
            if parts[1].hasSuffix("/file") {
                if isOurs {
                    let url = TemporaryFiles.incoming.appending(path: UUID().uuidString)
                    FileManager.default.createFile(atPath: url.path, contents: nil, attributes: [.protectionKey: FileProtectionType.completeUnlessOpen])
                    file = url
                    sink = try? FileHandle(forWritingTo: url)
                    isCut = sink == nil
                } else {
                    isDropped = true
                }
            }
            path = parts[1]
        }

        private func keep(_ data: Data) {
            if isDropped || isCut { return }
            guard let sink else { return body.append(data) }
            do { try sink.write(contentsOf: data) } catch { isCut = true }
        }

        private func readBody() {
            let take = min(left, buffer.count)
            keep(buffer.prefix(take))
            left -= take
            buffer = Data(buffer.dropFirst(take))
            complete = left == 0
        }

        private func readChunks() {
            let lineEnd = Data("\r\n".utf8)
            while !complete {
                if chunkLeft > 0 {
                    let take = min(chunkLeft, buffer.count)
                    guard take > 0 else { return }
                    keep(buffer.prefix(take))
                    chunkLeft -= take
                    buffer = Data(buffer.dropFirst(take))
                    chunkEnding = chunkLeft == 0
                } else if chunkEnding {
                    guard buffer.count >= 2 else { return }
                    buffer = Data(buffer.dropFirst(2))
                    chunkEnding = false
                } else {
                    guard let end = buffer.range(of: lineEnd) else { return }
                    let line = String(decoding: buffer[buffer.startIndex..<end.lowerBound], as: UTF8.self)
                    guard let size = Int(line.split(separator: ";").first?.trimmingCharacters(in: .whitespaces) ?? "", radix: 16) else {
                        isBroken = true
                        return
                    }
                    buffer = Data(buffer[end.upperBound...])
                    if size == 0 { complete = true } else { chunkLeft = size }
                }
            }
        }
    }
}
