// Generates the app's design tokens from docs/design/tokens.json, the one source of the values:
//   App/Generated/Tokens.xcassets  a colour set per colour token (Any, Dark, Any + High Contrast, Dark + High
//                                  Contrast) plus AccentColor = `accent`
//   App/Generated/TokenValues.swift `Tokens` colours, radii and spacing for views (no hex in views)
// XcodeGen runs it before generating the project (project.yml, preGenCommand); both outputs are gitignored.
// Usage: swift scripts/generate-tokens.swift <tokens.json> <output directory>
import Foundation

struct TokenError: Error, CustomStringConvertible {
    let description: String
}

struct Appearance {
    let key: String
    let traits: [[String: String]]
}

let appearances = [
    Appearance(key: "light", traits: []),
    Appearance(key: "dark", traits: [["appearance": "luminosity", "value": "dark"]]),
    Appearance(key: "lightHC", traits: [["appearance": "contrast", "value": "high"]]),
    Appearance(
        key: "darkHC",
        traits: [["appearance": "luminosity", "value": "dark"], ["appearance": "contrast", "value": "high"]]),
]

/// `bg.canvas` → `bgCanvas`.
func swiftName(_ token: String) -> String {
    let parts = token.split(separator: ".")
    return parts.enumerated().map { $0 == 0 ? String($1) : $1.prefix(1).uppercased() + $1.dropFirst() }.joined()
}

/// `#RRGGBB` or `#RRGGBBAA` → asset-catalogue sRGB components.
func components(_ hex: String, token: String) throws -> [String: String] {
    let digits = Array(hex.dropFirst())
    guard hex.first == "#", digits.count == 6 || digits.count == 8 else {
        throw TokenError(description: "colour \(token) is \(hex), not #RRGGBB or #RRGGBBAA")
    }
    func byte(_ at: Int) throws -> Int {
        guard let value = Int(String(digits[at..<at + 2]), radix: 16) else {
            throw TokenError(description: "colour \(token) has a bad hex byte in \(hex)")
        }
        return value
    }
    let alpha = digits.count == 8 ? Double(try byte(6)) / 255 : 1
    return [
        "red": String(format: "0x%02X", try byte(0)), "green": String(format: "0x%02X", try byte(2)),
        "blue": String(format: "0x%02X", try byte(4)), "alpha": String(format: "%.3f", alpha),
    ]
}

func colorSet(_ values: [String: String], token: String) throws -> [String: Any] {
    let colors: [[String: Any]] = try appearances.map { appearance in
        guard let hex = values[appearance.key] else {
            throw TokenError(description: "colour \(token) has no \(appearance.key) value")
        }
        var entry: [String: Any] = [
            "idiom": "universal",
            "color": ["color-space": "srgb", "components": try components(hex, token: token)],
        ]
        if !appearance.traits.isEmpty { entry["appearances"] = appearance.traits }
        return entry
    }
    return ["colors": colors, "info": ["author": "xcode", "version": 1]]
}

func write(_ json: [String: Any], to url: URL) throws {
    try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
    let data = try JSONSerialization.data(withJSONObject: json, options: [.prettyPrinted, .sortedKeys])
    try data.write(to: url)
}

/// `Radius` and `Spacing` for one platform (`iphone` or `mac`); a spacing token without platforms is shared.
func platformEnums(_ tokens: [String: Any], platform: String) throws -> String {
    guard let radius = tokens["radius"] as? [String: [String: Any]], let spacing = tokens["spacing"] as? [String: Any]
    else { throw TokenError(description: "tokens.json has no radius or spacing") }
    func line(_ name: String, _ value: Any?) throws -> String {
        guard let number = value as? NSNumber else { throw TokenError(description: "\(name) is not a number") }
        return "        static let \(name): CGFloat = \(number.stringValue)"
    }
    let radii = try radius.keys.sorted().map { try line($0, radius[$0]?[platform]) }
    let spaces = try spacing.keys.sorted().filter { !(spacing[$0] is [Any]) }.map { name in
        try line(name, (spacing[name] as? [String: Any])?[platform] ?? spacing[name])
    }
    return "    enum Radius {\n\(radii.joined(separator: "\n"))\n    }\n\n    enum Spacing {\n"
        + "\(spaces.joined(separator: "\n"))\n    }"
}

func generate(source: URL, output: URL) throws {
    guard let tokens = try JSONSerialization.jsonObject(with: Data(contentsOf: source)) as? [String: Any],
        let colors = tokens["color"] as? [String: [String: String]]
    else { throw TokenError(description: "\(source.path) has no colour table") }
    let catalogue = output.appending(path: "Tokens.xcassets")
    try? FileManager.default.removeItem(at: catalogue)
    try write(["info": ["author": "xcode", "version": 1]], to: catalogue.appending(path: "Contents.json"))
    for token in colors.keys.sorted() {
        let set = try colorSet(colors[token] ?? [:], token: token)
        try write(set, to: catalogue.appending(path: "\(swiftName(token)).colorset/Contents.json"))
        if token == "accent" { try write(set, to: catalogue.appending(path: "AccentColor.colorset/Contents.json")) }
    }
    let colorLines = colors.keys.sorted().map { "    static let \(swiftName($0)) = Color(\"\(swiftName($0))\")" }
    let swift = """
        // Generated by apple/scripts/generate-tokens.swift from docs/design/tokens.json. Do not edit.
        import SwiftUI

        extension Tokens {
        \(colorLines.joined(separator: "\n"))

        #if os(iOS)
        \(try platformEnums(tokens, platform: "iphone"))
        #else
        \(try platformEnums(tokens, platform: "mac"))
        #endif
        }

        """
    try swift.write(to: output.appending(path: "TokenValues.swift"), atomically: true, encoding: .utf8)
}

let arguments = CommandLine.arguments
guard arguments.count == 3 else {
    FileHandle.standardError.write(Data("usage: swift generate-tokens.swift <tokens.json> <output directory>\n".utf8))
    exit(2)
}
do {
    try generate(source: URL(filePath: arguments[1]), output: URL(filePath: arguments[2]))
} catch {
    FileHandle.standardError.write(Data("generate-tokens: \(error)\n".utf8))
    exit(1)
}
