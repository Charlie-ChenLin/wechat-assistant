import Foundation
import CoreGraphics

let options: CGWindowListOption = [.optionAll]
guard let infoList = CGWindowListCopyWindowInfo(options, kCGNullWindowID) as? [[String: Any]] else {
    exit(1)
}

let owners: Set<String> = ["WeChat", "微信"]
var bestWindowID: UInt32?
var bestArea: Double = 0

for info in infoList {
    guard let owner = info[kCGWindowOwnerName as String] as? String, owners.contains(owner) else {
        continue
    }
    guard let windowID = info[kCGWindowNumber as String] as? UInt32 else {
        continue
    }
    guard let boundsDict = info[kCGWindowBounds as String] as? [String: Any] else {
        continue
    }

    let bounds = CGRect(dictionaryRepresentation: boundsDict as CFDictionary) ?? .zero
    let area = Double(bounds.width * bounds.height)
    if area > bestArea {
        bestArea = area
        bestWindowID = windowID
    }
}

if let windowID = bestWindowID {
    print(windowID)
}
