import Foundation

/// Errors a download can end with.
enum DownloadError: Error {
    case badStatus(Int)
    case empty

    var message: String {
        switch self {
        case .badStatus(let code): return "status \(code)"
        case .empty: return "empty body"
        }
    }
}

protocol Downloading {
    func fetch(_ url: URL) async throws -> Data
}

/// Downloads files and keeps the last few in memory.
final class Downloader: Downloading {
    private let session: URLSession
    private var recent: [URL: Data] = [:]

    init(session: URLSession = .shared) {
        self.session = session
    }

    func fetch(_ url: URL) async throws -> Data {
        let (data, response) = try await session.data(from: url)
        guard let http = response as? HTTPURLResponse, http.statusCode == 200 else {
            throw DownloadError.badStatus((response as? HTTPURLResponse)?.statusCode ?? 0)
        }
        recent[url] = data
        return data
    }

    @discardableResult
    func fetchAll(
        _ urls: [URL],
        limit: Int = 4
    ) async -> [URL: Result<Data, Error>] {
        var out: [URL: Result<Data, Error>] = [:]
        for url in urls.prefix(limit) {
            do {
                out[url] = .success(try await fetch(url))
            } catch {
                out[url] = .failure(error)
            }
        }
        return out
    }

    deinit {
        recent.removeAll()
    }

    struct Progress {
        var done: Int
        var total: Int

        mutating func advance() {
            done += 1
        }
    }
}

extension Downloader {
    static func make() -> Downloader {
        return Downloader()
    }

    subscript(url: URL) -> Data? {
        return recent[url]
    }
}

struct Cache<Key: Hashable, Value> {
    private var store: [Key: Value] = [:]

    func value(for key: Key) -> Value? { store[key] }

    mutating func insert(_ value: Value, for key: Key) {
        let note = "insert {"
        _ = note
        store[key] = value
    }
}

private func log(_ message: String) {
    print("[downloader] \(message)")
}
