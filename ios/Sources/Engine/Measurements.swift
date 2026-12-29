import Foundation

/// What takes long to work out about a chat and doesn't change with every choice: how tall
/// each message is on paper, and the SHA-256 of the spreadsheet. Kept while the export screen is
/// open, so that typing a case name redraws the pages in sight and measures nothing, and the
/// file that is made after that starts from here too. It belongs to one `ExportRecord`.
final class Measurements: @unchecked Sendable {
    private struct Key: Equatable {
        let options: ExportOptions
        let zone: String
    }
    private let lock = NSLock()
    private var rows: [(key: Key, value: TranscriptPDF.Measured)] = []
    private var sums: [(key: Key, value: String)] = []
    /// The way it is now and the ways it was a moment ago: a choice is often taken back.
    private static let kept = 3

    /// The options with everything put back that can't change how tall a message is. What is
    /// added to `ExportOptions` later counts until it is put in this list, so it can only cost time.
    private static func layout(_ document: ExportDocument) -> Key {
        var options = document.options
        let usual = ExportOptions()
        (options.format, options.ink, options.clock, options.header, options.footer) = (usual.format, usual.ink, usual.clock, usual.header, usual.footer)
        (options.numbering, options.people, options.moreColumns, options.links) = (usual.numbering, usual.people, usual.moreColumns, usual.links)
        (options.pagesPerVolume, options.closingPage, options.manifest) = (usual.pagesPerVolume, usual.closingPage, usual.manifest)
        return Key(options: matterless(options), zone: document.zone.identifier)
    }

    /// The same for the bytes of the spreadsheet.
    private static func spreadsheet(_ document: ExportDocument) -> Key {
        var options = ExportOptions()
        let own = document.options
        (options.timeZone, options.numbering, options.attachments, options.moreColumns) = (own.timeZone, own.numbering, own.attachments, own.moreColumns)
        (options.includesScheduled, options.days) = (own.includesScheduled, own.days)
        return Key(options: options, zone: document.zone.identifier)
    }

    private static func matterless(_ options: ExportOptions) -> ExportOptions {
        var options = options
        (options.exporter, options.caseName, options.caseNumber, options.exhibit, options.bates) = ("", "", "", "", nil)
        return options
    }

    func hasRows(for document: ExportDocument) -> Bool {
        let key = Self.layout(document)
        return lock.withLock { rows.contains { $0.key == key } }
    }

    func rows(for document: ExportDocument, _ measure: () throws -> TranscriptPDF.Measured) rethrows -> TranscriptPDF.Measured {
        let key = Self.layout(document)
        if let known = lock.withLock({ rows.first { $0.key == key }?.value }) { return known }
        let value = try measure()
        lock.withLock { rows = Array(([(key, value)] + rows.filter { $0.key != key }).prefix(Self.kept)) }
        return value
    }

    func sum(of document: ExportDocument, _ work: () throws -> String) rethrows -> String {
        let key = Self.spreadsheet(document)
        if let known = lock.withLock({ sums.first { $0.key == key }?.value }) { return known }
        let value = try work()
        lock.withLock { sums = Array(([(key, value)] + sums.filter { $0.key != key }).prefix(Self.kept)) }
        return value
    }
}
