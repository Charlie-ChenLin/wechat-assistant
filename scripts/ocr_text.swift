import Foundation
import Vision

let args = CommandLine.arguments
if args.count < 2 {
    fputs("usage: ocr_text.swift <image-path>\n", stderr)
    exit(2)
}

let imageURL = URL(fileURLWithPath: args[1])
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.usesLanguageCorrection = true
request.recognitionLanguages = ["zh-Hans", "en-US"]

let handler = VNImageRequestHandler(url: imageURL)
do {
    try handler.perform([request])

    var unique: Set<String> = []
    var lines: [String] = []
    for observation in (request.results ?? []) {
        guard let text = observation.topCandidates(1).first?.string.trimmingCharacters(in: .whitespacesAndNewlines), !text.isEmpty else {
            continue
        }
        if unique.contains(text) {
            continue
        }
        unique.insert(text)
        lines.append(text)
    }

    let data = try JSONSerialization.data(withJSONObject: lines, options: [])
    FileHandle.standardOutput.write(data)
} catch {
    fputs("OCR failed: \(error)\n", stderr)
    exit(1)
}
