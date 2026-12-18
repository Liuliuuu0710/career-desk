import Foundation
import Vision
import PDFKit

func recognize(_ image: CGImage) throws {
    let request = VNRecognizeTextRequest()
    request.recognitionLanguages = ["zh-Hans", "en-US"]
    try VNImageRequestHandler(cgImage: image).perform([request])
    for row in request.results ?? [] {
        if let text = row.topCandidates(1).first { print(text.string) }
    }
}
let url = URL(fileURLWithPath: CommandLine.arguments[1])
if url.pathExtension.lowercased() == "pdf" {
    guard let pdf = PDFDocument(url: url), !pdf.isLocked else { exit(1) }
    for i in 0..<min(pdf.pageCount, 20) {
        guard let page = pdf.page(at: i) else { continue }
        if let text = page.string, text.count > 40 { print(text) }
        else if let image = page.thumbnail(of: NSSize(width: 1800,height: 2400), for:.mediaBox).cgImage(forProposedRect:nil,context:nil,hints:nil) { try recognize(image) }
    }
} else {
    guard let image = NSImage(contentsOf:url)?.cgImage(forProposedRect:nil,context:nil,hints:nil) else { exit(1) }
    try recognize(image)
}
