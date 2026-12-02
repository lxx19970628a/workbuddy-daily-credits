// Minimal macOS UI bridge for the daily-credits skill.
// Pure Accessibility (UIA): no screen capture, no OCR, no synthetic mouse.
// Uses only system frameworks (AppKit); no pip or brew deps.
// Build once:  swiftc -O macos_ui.swift -o macos_ui
//
// Commands:
//   macos_ui windows                  -> JSON array of WorkBuddy windows (screen points)
//   macos_ui key <esc|return|space>   -> synthetic key press
//   macos_ui activate                 -> bring WorkBuddy to front
//   macos_ui axtree                   -> JSON array of AX nodes (title/value/role/rect)
//   macos_ui axclickidx <index>       -> press AX node at traversal index

import AppKit
import CoreGraphics
import Foundation

func emitJSON(_ value: Any) {
    guard let data = try? JSONSerialization.data(withJSONObject: value, options: [.fragmentsAllowed]) else {
        print("[]")
        return
    }
    print(String(data: data, encoding: .utf8) ?? "[]")
}

func mainApp() -> NSRunningApplication? {
    NSWorkspace.shared.runningApplications.first { ($0.localizedName ?? "") == "WorkBuddy" }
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

/// Stable traversal order: application root first, then its windows.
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

func cmdAXTree() {
    let (nodes, depths) = collectAXNodes()
    var out: [[String: Any]] = []
    for (el, depth) in zip(nodes, depths) {
        let role = axString(el, kAXRoleAttribute as CFString)
        let title = axString(el, kAXTitleAttribute as CFString)
        let value = axString(el, kAXValueAttribute as CFString)
        let p = axPoint(el, kAXPositionAttribute as CFString)
        let s = axSize(el, kAXSizeAttribute as CFString)
        var item: [String: Any] = ["role": role, "title": title, "value": value, "depth": depth]
        if let p = p { item["x"] = p.x; item["y"] = p.y }
        if let s = s { item["w"] = s.width; item["h"] = s.height }
        out.append(item)
    }
    emitJSON(out)
}

/// Press the AX node at traversal index — the only click primitive on macOS.
/// Index comes from `axtree`, so selection logic is pure UIA.
func cmdAXClickIndex(_ s: String) {
    guard let idx = Int(s) else { print("AX_NOT_FOUND"); return }
    let (nodes, _) = collectAXNodes()
    guard idx >= 0, idx < nodes.count else { print("AX_NOT_FOUND"); return }
    AXUIElementPerformAction(nodes[idx], kAXPressAction as CFString)
    print("AX_CLICKED")
}

func cmdActivate() {
    if let app = mainApp() {
        app.activate(options: [.activateAllWindows])
        usleep(400_000)
    }
}

let args = Array(CommandLine.arguments.dropFirst())
guard let cmd = args.first else {
    print("usage: macos_ui <windows|key|activate|axtree|axclickidx>")
    exit(2)
}
switch cmd {
case "windows": cmdWindows()
case "key": if args.count > 1 { cmdKey(args[1]) }
case "axtree": cmdAXTree()
case "axclickidx": if args.count > 1 { cmdAXClickIndex(args[1]) }
case "activate": cmdActivate()
default: print("unknown command: \(cmd)"); exit(2)
}
