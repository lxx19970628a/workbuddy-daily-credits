// Minimal macOS UI bridge for the daily-credits skill.
// Uses only system frameworks (CoreGraphics / Vision / AppKit); no pip or brew deps.
// Build once:  swiftc -O macos_ui.swift -o macos_ui
//
// Commands:
//   macos_ui windows                  -> JSON array of WorkBuddy windows (screen points)
//   macos_ui ocr <png>                -> JSON array of OCR hits (image pixels, top-left origin)
//   macos_ui click <x> <y>            -> synthetic left click at screen point
//   macos_ui key <esc|return|space>   -> synthetic key press
//   macos_ui activate                 -> bring WorkBuddy to front
//   macos_ui frontmost                -> print frontmost app name

import AppKit
import CoreGraphics
import Foundation
import Vision

func emitJSON(_ value: Any) {
    guard let data = try? JSONSerialization.data(withJSONObject: value, options: [.fragmentsAllowed]) else {
        print("[]")
        return
    }
    print(String(data: data, encoding: .utf8) ?? "[]")
}

func workbuddyApps() -> [NSRunningApplication] {
    NSWorkspace.shared.runningApplications.filter {
        ($0.localizedName ?? "").localizedCaseInsensitiveContains("workbuddy")
    }
}

func mainApp() -> NSRunningApplication? {
    workbuddyApps().first { ($0.localizedName ?? "") == "WorkBuddy" }
}

func cmdWindows() {
    let list = (CGWindowListCopyWindowInfo([.optionOnScreenOnly], kCGNullWindowID) as? [[String: Any]]) ?? []
    var out: [[String: Any]] = []
    for w in list {
        let owner = (w[kCGWindowOwnerName as String] as? String) ?? ""
        guard owner.localizedCaseInsensitiveContains("workbuddy") else { continue }
        let layer = (w[kCGWindowLayer as String] as? Int) ?? 0
        guard layer == 0 else { continue }
        guard let b = w[kCGWindowBounds as String] as? [String: Any],
              let width = b["Width"] as? Double, width > 300 else { continue }
        let id = (w[kCGWindowNumber as String] as? Int) ?? 0
        out.append([
            "id": id,
            "owner": owner,
            "name": (w[kCGWindowName as String] as? String) ?? "",
            "x": b["X"] as? Double ?? 0,
            "y": b["Y"] as? Double ?? 0,
            "w": width,
            "h": b["Height"] as? Double ?? 0,
        ])
    }
    emitJSON(out)
}

func cmdOCR(_ path: String) {
    guard let img = CGImageSourceCreateWithURL(URL(fileURLWithPath: path) as CFURL, nil),
          let cg = CGImageSourceCreateImageAtIndex(img, 0, nil) else {
        emitJSON([])
        return
    }
    let w = cg.width, h = cg.height
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["zh-Hans", "en-US"]
    request.usesLanguageCorrection = false
    let handler = VNImageRequestHandler(cgImage: cg, options: [:])
    try? handler.perform([request])
    var out: [[String: Any]] = []
    for obs in request.results ?? [] {
        guard let cand = obs.topCandidates(1).first else { continue }
        let bb = obs.boundingBox
        let x = bb.minX * Double(w)
        let y = (1.0 - bb.maxY) * Double(h)
        let bw = bb.width * Double(w)
        let bh = bb.height * Double(h)
        out.append([
            "text": cand.string,
            "x": x, "y": y, "w": bw, "h": bh,
            "conf": Double(cand.confidence),
        ])
    }
    emitJSON(out)
}

func cmdClick(_ xs: String, _ ys: String) {
    guard let x = Double(xs), let y = Double(ys) else { return }
    let p = CGPoint(x: x, y: y)
    CGEvent(mouseEventSource: nil, mouseType: .mouseMoved, mouseCursorPosition: p, mouseButton: .left)?
        .post(tap: .cghidEventTap)
    usleep(80_000)
    CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown, mouseCursorPosition: p, mouseButton: .left)?
        .post(tap: .cghidEventTap)
    usleep(60_000)
    CGEvent(mouseEventSource: nil, mouseType: .leftMouseUp, mouseCursorPosition: p, mouseButton: .left)?
        .post(tap: .cghidEventTap)
}

func cmdClickSeq(_ coords: [String]) {
    var i = 0
    while i + 1 < coords.count {
        guard let x = Double(coords[i]), let y = Double(coords[i + 1]) else { return }
        let p = CGPoint(x: x, y: y)
        CGEvent(mouseEventSource: nil, mouseType: .mouseMoved, mouseCursorPosition: p, mouseButton: .left)?
            .post(tap: .cghidEventTap)
        usleep(100_000)
        CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown, mouseCursorPosition: p, mouseButton: .left)?
            .post(tap: .cghidEventTap)
        usleep(60_000)
        CGEvent(mouseEventSource: nil, mouseType: .leftMouseUp, mouseCursorPosition: p, mouseButton: .left)?
            .post(tap: .cghidEventTap)
        i += 2
        if i + 1 < coords.count { usleep(1_600_000) }
    }
}

func cmdKey(_ name: String) {
    let key: CGKeyCode
    switch name.lowercased() {
    case "esc", "escape": key = 53
    case "return", "enter": key = 36
    case "space": key = 49
    default: return
    }
    CGEvent(keyboardEventSource: nil, virtualKey: key, keyDown: true)?.post(tap: .cghidEventTap)
    usleep(40_000)
    CGEvent(keyboardEventSource: nil, virtualKey: key, keyDown: false)?.post(tap: .cghidEventTap)
}

func axString(_ el: AXUIElement, _ attr: CFString) -> String {
    var v: AnyObject?
    guard AXUIElementCopyAttributeValue(el, attr, &v) == .success else { return "" }
    if let s = v as? String { return s }
    return ""
}

func axPoint(_ el: AXUIElement, _ attr: CFString) -> CGPoint? {
    var v: AnyObject?
    guard AXUIElementCopyAttributeValue(el, attr, &v) == .success, let val = v else { return nil }
    var p = CGPoint.zero
    guard AXValueGetType(val as! AXValue) == .cgPoint, AXValueGetValue(val as! AXValue, .cgPoint, &p) else { return nil }
    return p
}

func axSize(_ el: AXUIElement, _ attr: CFString) -> CGSize? {
    var v: AnyObject?
    guard AXUIElementCopyAttributeValue(el, attr, &v) == .success, let val = v else { return nil }
    var s = CGSize.zero
    guard AXValueGetType(val as! AXValue) == .cgSize, AXValueGetValue(val as! AXValue, .cgSize, &s) else { return nil }
    return s
}

func cmdAXDump(_ maxDepth: Int = 14, _ maxNodes: Int = 500) {
    guard let app = mainApp() else { return }
    let root = AXUIElementCreateApplication(app.processIdentifier)
    var windows: AnyObject?
    var roots: [AXUIElement] = [root]
    if AXUIElementCopyAttributeValue(root, kAXWindowsAttribute as CFString, &windows) == .success,
       let wins = windows as? [AXUIElement] { roots.append(contentsOf: wins) }
    var count = 0
    func walk(_ el: AXUIElement, _ depth: Int) {
        guard count < maxNodes, depth <= maxDepth else { return }
        count += 1
        let role = axString(el, kAXRoleAttribute as CFString)
        let title = axString(el, kAXTitleAttribute as CFString)
        let value = axString(el, kAXValueAttribute as CFString)
        let ident = axString(el, kAXIdentifierAttribute as CFString)
        let p = axPoint(el, kAXPositionAttribute as CFString)
        let s = axSize(el, kAXSizeAttribute as CFString)
        let pos = p.map { String(format: "(%.0f,%.0f)", $0.x, $0.y) } ?? "-"
        let size = s.map { String(format: "%.0fx%.0f", $0.width, $0.height) } ?? "-"
        let pad = String(repeating: "  ", count: depth)
        if !title.isEmpty || !value.isEmpty || role.contains("Button") || role.contains("Menu") {
            print("\(pad)\(role) | t=\(title) | v=\(value) | id=\(ident) | \(pos) \(size)")
        }
        var children: AnyObject?
        if AXUIElementCopyAttributeValue(el, kAXChildrenAttribute as CFString, &children) == .success,
           let kids = children as? [AXUIElement] {
            for kid in kids { walk(kid, depth + 1) }
        }
    }
    for r in roots { walk(r, 0) }
}

/// Same traversal order as the historical cmdAXTree, but returns the elements
/// themselves so a caller can press one by its stable index.
func collectAXNodes(_ maxDepth: Int = 30, _ maxNodes: Int = 3000) -> ([AXUIElement], [Int]) {
    guard let app = mainApp() else { return ([], []) }
    let root = AXUIElementCreateApplication(app.processIdentifier)
    var windows: AnyObject?
    var roots: [AXUIElement] = [root]
    if AXUIElementCopyAttributeValue(root, kAXWindowsAttribute as CFString, &windows) == .success,
       let wins = windows as? [AXUIElement] { roots.append(contentsOf: wins) }
    var out: [AXUIElement] = []
    var depths: [Int] = []
    func walk(_ el: AXUIElement, _ depth: Int) {
        guard out.count < maxNodes, depth <= maxDepth else { return }
        out.append(el)
        depths.append(depth)
        var children: AnyObject?
        if AXUIElementCopyAttributeValue(el, kAXChildrenAttribute as CFString, &children) == .success,
           let kids = children as? [AXUIElement] {
            for kid in kids { walk(kid, depth + 1) }
        }
    }
    for r in roots { walk(r, 0) }
    return (out, depths)
}

func cmdAXTree(_ maxDepth: Int = 30, _ maxNodes: Int = 3000) {
    let (nodes, depths) = collectAXNodes(maxDepth, maxNodes)
    var out: [[String: Any]] = []
    for (el, depth) in zip(nodes, depths) {
        let role = axString(el, kAXRoleAttribute as CFString)
        let title = axString(el, kAXTitleAttribute as CFString)
        let value = axString(el, kAXValueAttribute as CFString)
        let ident = axString(el, kAXIdentifierAttribute as CFString)
        let p = axPoint(el, kAXPositionAttribute as CFString)
        let s = axSize(el, kAXSizeAttribute as CFString)
        var item: [String: Any] = ["role": role, "title": title, "value": value, "id": ident, "depth": depth]
        if let p = p { item["x"] = p.x; item["y"] = p.y }
        if let s = s { item["w"] = s.width; item["h"] = s.height }
        out.append(item)
    }
    emitJSON(out)
}

/// Press the AX node at traversal index — the only click primitive used by the
/// macOS claim path. Index comes from `axtree`, so selection logic is pure UIA.
func cmdAXClickIndex(_ s: String) {
    guard let idx = Int(s) else { print("AX_NOT_FOUND"); return }
    let (nodes, _) = collectAXNodes()
    guard idx >= 0, idx < nodes.count else { print("AX_NOT_FOUND"); return }
    AXUIElementPerformAction(nodes[idx], kAXPressAction as CFString)
    print("AX_CLICKED")
}

func cmdAXClick(_ roleText: String, _ label: String) {
    guard let app = mainApp() else { return }
    let root = AXUIElementCreateApplication(app.processIdentifier)
    var windows: AnyObject?
    guard AXUIElementCopyAttributeValue(root, kAXWindowsAttribute as CFString, &windows) == .success,
          let wins = windows as? [AXUIElement] else { return }
    func find(_ el: AXUIElement, _ depth: Int) -> AXUIElement? {
        guard depth <= 30 else { return nil }
        let role = axString(el, kAXRoleAttribute as CFString)
        let title = axString(el, kAXTitleAttribute as CFString)
        let value = axString(el, kAXValueAttribute as CFString)
        if (roleText.isEmpty || role.contains(roleText)) && (title.contains(label) || value.contains(label)) { return el }
        var children: AnyObject?
        if AXUIElementCopyAttributeValue(el, kAXChildrenAttribute as CFString, &children) == .success,
           let kids = children as? [AXUIElement] {
            for kid in kids { if let hit = find(kid, depth + 1) { return hit } }
        }
        return nil
    }
    var nodes = wins
    nodes.append(root)
    for node in nodes {
        if let target = find(node, 0) {
            AXUIElementPerformAction(target, kAXPressAction as CFString)
            print("AX_CLICKED")
            return
        }
    }
    print("AX_NOT_FOUND")
}

func cmdActivate() {
    if let app = mainApp() {
        app.activate(options: [.activateAllWindows])
        usleep(400_000)
    }
}

let args = Array(CommandLine.arguments.dropFirst())
guard let cmd = args.first else {
    print("usage: macos_ui <windows|ocr|click|key|activate|frontmost|axtree|axclickidx>")
    exit(2)
}
switch cmd {
case "windows": cmdWindows()
case "ocr": if args.count > 1 { cmdOCR(args[1]) } else { emitJSON([]) }
case "click": if args.count > 2 { cmdClick(args[1], args[2]) }
case "clickseq": if args.count > 2 { cmdClickSeq(Array(args.dropFirst())) }
case "key": if args.count > 1 { cmdKey(args[1]) }
case "axdump": cmdAXDump(args.count > 1 ? Int(args[1]) ?? 14 : 14)
case "axtree": cmdAXTree()
case "axclick": if args.count > 2 { cmdAXClick(args[1], args[2]) }
case "axclickidx": if args.count > 1 { cmdAXClickIndex(args[1]) }
case "activate": cmdActivate()
case "frontmost": print(NSWorkspace.shared.frontmostApplication?.localizedName ?? "")
default: print("unknown command: \(cmd)"); exit(2)
}
