"""macOS path for WorkBuddy daily credits.

Pure Accessibility (UIA): every click targets an AX element found in the
macOS accessibility tree, addressed by its stable traversal index. There are
NO coordinate clicks, NO screenshots and NO OCR — all state judgment and
evidence come from AX node text (title/value) recorded in claim_run.log.

Artifact (fixed name, overwritten): claim_run.log.
"""
import json
import os
import re
import subprocess
import sys
import time

from claim_core import MAC_CLAIMS, MAC_DONES, match_state

BASE = os.path.dirname(os.path.abspath(__file__))
UI_SRC = os.path.join(BASE, "macos_ui.swift")
UI = os.path.join(BASE, "macos_ui")
LOG = os.path.join(BASE, "claim_run.log")
DONE_WORDS = MAC_DONES
CLAIM_WORDS = MAC_CLAIMS
BALANCE_RE = re.compile(r"(?:Credits\s*Balance|积分余额)\s*([\d,]+(?:\.\d+)?)", re.I)

# Do NOT open the log at import time: t2_check_macos imports this module and
# would otherwise truncate claim_run.log before the caller can read it.
_log_fh = None


def log(msg):
    line = str(msg)
    print(line, flush=True)
    if _log_fh is not None:
        _log_fh.write(line + "\n")
        _log_fh.flush()


def ensure_ui():
    """Compile the tiny Swift bridge on first use or after source changes."""
    needs_build = (not os.path.exists(UI) or
                   (os.path.exists(UI_SRC) and
                    os.path.getmtime(UI_SRC) > os.path.getmtime(UI)))
    if not needs_build:
        return True
    try:
        subprocess.run(["/usr/bin/swiftc", "-O", UI_SRC, "-o", UI],
                       check=True, capture_output=True)
        return True
    except Exception as exc:
        log(f"[build] Swift bridge failed: {exc}")
        return False


_UI_READY = False


def ui(*args):
    global _UI_READY
    if not _UI_READY:
        _UI_READY = ensure_ui()
    if not _UI_READY:
        return ""
    try:
        return subprocess.check_output([UI, *args], text=True, stderr=subprocess.STDOUT)
    except Exception as exc:
        log(f"[ui] {args} -> {exc}")
        return ""


def indexed_tree():
    """AX tree with each node tagged by traversal index (used for clicking)."""
    try:
        nodes = json.loads(ui("axtree"))
    except Exception:
        nodes = []
    for i, node in enumerate(nodes):
        node["_idx"] = i
    return nodes


def tree():
    return indexed_tree()


def press(idx):
    """Press an AX element by index — the only click primitive on macOS."""
    out = ui("axclickidx", str(idx)).strip()
    ok = "AX_CLICKED" in out
    if not ok:
        log(f"[press] idx={idx} -> {out!r}")
    return ok


def windows():
    raw = ui("windows")
    try:
        return json.loads(raw)
    except Exception:
        return []


def main_window():
    """Pick the CGWindow that matches the AXWindow holding the WorkBuddy UI."""
    cgwins = windows()
    axwins = [e for e in indexed_tree()
              if e.get("role") == "AXWindow" and e.get("w", 0) > 300]
    if axwins:
        ax = axwins[0]
        for w in cgwins:
            if (abs(w.get("x", 0) - ax.get("x", 0)) < 40 and
                    abs(w.get("y", 0) - ax.get("y", 0)) < 40 and
                    abs(w.get("w", 0) - ax.get("w", 0)) < 40):
                return w
    return max(cgwins, key=lambda w: w.get("w", 0) * w.get("h", 0)) if cgwins else None


def account_button(win=None):
    """Bottom-left account row: wide named AXPopUpButton in the left sidebar.

    x is measured relative to the window's own left edge so a secondary
    display (e.g. x=1841) works exactly like the primary one.
    """
    left = win.get("x", 0) if win else 0
    cands = [e for e in indexed_tree()
             if e.get("role") == "AXPopUpButton"
             and e.get("w", 0) > 120
             and left - 10 <= e.get("x", -9999) <= left + 300
             and (e.get("title") or "").strip()]
    if win:
        cands = [e for e in cands
                 if win["y"] - 10 <= e.get("y", 0) <= win["y"] + win["h"] + 10]
    return max(cands, key=lambda e: e.get("y", 0)) if cands else None


def menu_open(win=None):
    """Only the account popover; ignore macOS system menu-bar menus."""
    return any(e.get("role") == "AXMenu"
               and e.get("w", 0) > 200
               and e.get("h", 0) > 200
               and (win is None or abs(e.get("x", -99999) - win["x"]) < 120)
               for e in indexed_tree())


def open_account(win):
    if menu_open(win):
        return True
    acc = account_button(win)
    if not acc:
        log("[acc] NO_ACCOUNT")
        return False
    if not press(acc["_idx"]):
        return False
    time.sleep(1.2)
    return menu_open(win)


def close_menu():
    ui("key", "esc")
    time.sleep(0.4)


def read_balance(win):
    if not open_account(win):
        return None
    for e in indexed_tree():
        for field in ("title", "value"):
            m = BALANCE_RE.search(e.get(field) or "")
            if m:
                close_menu()
                return float(m.group(1).replace(",", ""))
    close_menu()
    return None


def select_claim_card(win):
    """Lock the first carousel dot via AX, never by screen coordinates."""
    acc = account_button(win)
    if not acc:
        return False
    ay = acc.get("y", 0)
    left = win.get("x", 0) if win else 0
    dots = [e for e in indexed_tree()
            if e.get("role") == "AXButton"
            and not (e.get("title") or "").strip()
            and 0 < e.get("w", 0) <= 16
            and 0 < e.get("h", 0) <= 8
            and left - 10 <= e.get("x", -9999) <= left + 200
            and ay - 80 <= e.get("y", 0) <= ay - 5]
    if not dots:
        log("[card] NO_DOTS")
        return False
    dot = min(dots, key=lambda e: e.get("x", 0))
    log(f"[card] dot idx={dot['_idx']} at ({dot.get('x')},{dot.get('y')})")
    return press(dot["_idx"])


def open_station(win):
    if not open_account(win):
        return False
    station = [e for e in indexed_tree()
               if e.get("role") == "AXButton"
               and any(k in (e.get("title") or "").lower()
                       for k in ("buddy station", "加油站"))]
    if not station:
        log("[station] NO_STATION")
        return False
    if not press(station[0]["_idx"]):
        return False
    time.sleep(1.4)
    select_claim_card(win)
    return True


def station_panel_nodes(nodes):
    """Limit judgment to the Buddy Station popup at the window's lower left.

    The chat transcript also contains words like "Claim" / "Claimed today"
    (e.g. earlier agent reports), so judging the whole AX tree can mask a
    live Claim button as ALREADY_DONE. The station popup sits within ~300pt
    of the window's left edge and ~200pt of its bottom edge.
    """
    win = main_window()
    if not win:
        return nodes
    left = win.get("x", 0)
    bottom = win.get("y", 0) + win.get("h", 0)
    return [e for e in nodes
            if left - 10 <= e.get("x", -9999) <= left + 320
            and bottom - 220 <= e.get("y", -9999) <= bottom + 10]


def claim_texts():
    """AX text inside the station panel matching the claim/done vocabulary."""
    hits = []
    for e in station_panel_nodes(indexed_tree()):
        for field in ("title", "value"):
            t = (e.get(field) or "").strip()
            if not t:
                continue
            for words, tag in ((MAC_CLAIMS, "claim"), (MAC_DONES, "done")):
                if any(w.lower() in t.lower() for w in words):
                    hits.append((tag, e.get("role"), t))
                    break
    return hits


def panel_state():
    """Reuse the Windows judge vocabulary via claim_core, on station-panel text."""
    nodes = station_panel_nodes(indexed_tree())
    texts, buttons = [], []
    for e in nodes:
        if e.get("role") == "AXButton":
            buttons.append(e)
        for field in ("title", "value"):
            t = e.get(field)
            if t:
                texts.append(t)
    state, kw = match_state(texts, MAC_CLAIMS, MAC_DONES, done_first=True)
    if not state:
        return "UNKNOWN", None
    hit = next((e for e in buttons
                if kw.lower() in ((e.get("title") or "") + (e.get("value") or "")).lower()),
               None)
    return ("ALREADY_DONE" if state == "done" else "READY"), hit


def log_panel_evidence():
    """Record every claim/done-related AX text — the log IS the evidence."""
    for tag, role, text in claim_texts():
        log(f"[evidence] {tag} role={role} text={text!r}")
    if not claim_texts():
        log("[evidence] NO_CLAIM_TEXT_ON_TREE")


def judge(win):
    """Lock the first carousel card, then read panel state.

    The station popup auto-rotates its cards; the Claim / Claimed-today
    elements only exist on card 1, so EVERY judgment must re-lock it first —
    the carousel may have rotated away since the last look.
    """
    if select_claim_card(win):
        time.sleep(0.8)
    return panel_state()


def claim_once(win, before=None):
    """Press Claim, then judge by panel text; fall back to balance delta (T2).

    Returns (result, balance_after_or_None).
    """
    state, btn = judge(win)
    log(f"[panel] state={state} btn={btn.get('title') if btn else None}")
    if state == "ALREADY_DONE":
        return "ALREADY_DONE", None
    if state != "READY":
        log_panel_evidence()
        return "UNKNOWN", None
    if not press(btn["_idx"]):
        return "UNKNOWN", None
    time.sleep(2.5)
    state2, btn2 = judge(win)
    log(f"[panel] after state={state2} btn={btn2.get('title') if btn2 else None}")
    log_panel_evidence()
    if state2 == "ALREADY_DONE":
        return "SUCCESS", None
    # The done text may not surface as an AX button title; the balance delta
    # is the authoritative T2 evidence that the click actually claimed.
    if before is not None:
        ui("key", "esc")  # close the panel before opening the account menu
        time.sleep(0.6)
        after = None
        for _ in range(2):
            after = read_balance(win)
            if after is not None:
                break
            time.sleep(0.6)
        if after is not None:
            delta = round(after - before, 2)
            log(f"[T2] delta={delta}")
            if delta >= 90:
                return "SUCCESS", after
        return "UNKNOWN", after
    return "UNKNOWN", None


def main():
    global _log_fh
    _log_fh = open(LOG, "w", encoding="utf-8")
    ui("activate")
    time.sleep(0.6)
    win = main_window()
    if not win:
        log("RESULT=FAILED reason=NO_WINDOW")
        return 1
    log(f"[win] id={win['id']} rect=({win['x']},{win['y']},{win['w']},{win['h']})")

    path_used = "UIA"
    before = None
    for _ in range(2):
        before = read_balance(win)
        if before is not None:
            break
        time.sleep(0.6)
    log(f"[T2] before_balance={before}")

    opened = False
    for attempt in range(3):
        if open_station(win):
            opened = True
            break
        log(f"[station] retry {attempt + 1}")
        ui("key", "esc")
        time.sleep(0.8)
    if not opened:
        log_panel_evidence()
        log("RESULT=FAILED reason=NO_STATION path=UIA")
        return 1

    state, btn = judge(win)
    log(f"[panel] state={state} btn={btn.get('title') if btn else None}")
    if state == "ALREADY_DONE":
        log(f"[T2] after_balance={before}")
        log(f"RESULT=ALREADY_DONE path={path_used} before={before} after={before}")
        return 0

    result = "FAILED"
    after = None
    for attempt in range(3):
        # The balance-delta fallback closes the panel, so re-open it each try.
        if attempt > 0 and not open_station(win):
            log(f"[station] reopen retry {attempt + 1}")
            ui("key", "esc")
            time.sleep(0.8)
            continue
        result, bal = claim_once(win, before)
        if bal is not None:
            after = bal
        if result in ("SUCCESS", "ALREADY_DONE"):
            break
        log(f"[retry] attempt={attempt + 1} path={path_used}")
        ui("key", "esc")
        time.sleep(0.8)

    if result in ("SUCCESS", "ALREADY_DONE") and after is None:
        ui("key", "esc")  # close the panel before reading the account menu
        time.sleep(0.6)
        for _ in range(2):
            after = read_balance(win)
            if after is not None:
                break
            time.sleep(0.6)
    log(f"[T2] after_balance={after}")
    if result == "SUCCESS" and before is not None and after is not None:
        delta = round(after - before, 2)
        log(f"[T2] delta={delta}")
        if delta <= 0:
            log("[T2] 余额未增加，需复核页面证据")
    log(f"RESULT={result} path={path_used} before={before} after={after}")
    return 0 if result in ("SUCCESS", "ALREADY_DONE") else 1


if __name__ == "__main__":
    try:
        code = main()
    finally:
        if _log_fh is not None:
            _log_fh.close()
    sys.exit(code)
