"""macOS path for WorkBuddy daily credits.

Uses macOS Accessibility (AX) as the primary UIA channel, with screenshot + Vision
OCR only as evidence/fallback. No pip dependencies: the tiny Swift bridge
`macos_ui` calls system frameworks directly.

Artifacts (fixed names, overwritten): claim_pre.png, claim_result.png,
claim_diag.png, claim_run.log.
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
BALANCE_RE = re.compile(r"Credits\s*Balance\s*([\d,]+(?:\.\d+)?)", re.I)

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


def tree():
    raw = ui("axtree")
    try:
        return json.loads(raw)
    except Exception:
        return []


def windows():
    raw = ui("windows")
    try:
        return json.loads(raw)
    except Exception:
        return []


def main_window():
    wins = [w for w in windows() if w.get("w", 0) > 300]
    return max(wins, key=lambda w: w.get("w", 0) * w.get("h", 0)) if wins else None


def capture(win, path):
    if not win:
        return False
    try:
        subprocess.run(["screencapture", "-x", "-o", "-l", str(win["id"]), path],
                       check=True, capture_output=True)
        return True
    except Exception as exc:
        log(f"[shot] {exc}")
        return False


def hits(el, words, roles=("AXButton",)):
    return [e for e in tree()
            if (not roles or e.get("role") in roles)
            and any(w.lower() in (e.get("title") or "").lower() or
                    w.lower() in (e.get("value") or "").lower() for w in words)]


def account_button(win):
    if not win:
        return None
    cands = [e for e in tree()
             if e.get("role") == "AXPopUpButton"
             and e.get("w", 0) > 100
             and e.get("y", 0) > win["y"] + win["h"] - 80]
    return max(cands, key=lambda e: e.get("y", 0)) if cands else None


def menu_open(win=None):
    # Only the account popover; ignore macOS system menu-bar menus.
    # The popover is a large AXMenu anchored at the app window's left edge.
    # Never hardcode x < 300: the WorkBuddy window may sit on a secondary display
    # (e.g. x=1841), which made every menu_open() check fail and caused false NO_STATION.
    return any(e.get("role") == "AXMenu" and e.get("w", 0) > 200
               and e.get("h", 0) > 200
               and (win is None or abs(e.get("x", -99999) - win["x"]) < 120)
               for e in tree())


def open_account(win):
    if menu_open(win):
        return True
    acc = account_button(win)
    if not acc:
        log("[acc] NO_ACCOUNT")
        return False
    ui("axclick", "AXPopUpButton", (acc.get("title") or "").split()[0])
    time.sleep(1.2)
    return menu_open(win)


def close_menu():
    ui("key", "esc")
    time.sleep(0.4)


def read_balance(win):
    if not open_account(win):
        return None
    for e in tree():
        title = e.get("title") or ""
        m = BALANCE_RE.search(title)
        if m and e.get("role") == "AXButton":
            close_menu()
            return float(m.group(1).replace(",", ""))
    close_menu()
    return None


def open_station(win):
    if not open_account(win):
        return False
    station = [e for e in tree()
               if e.get("role") == "AXButton"
               and "buddy station" in (e.get("title") or "").lower()]
    if not station:
        log("[station] NO_STATION")
        return False
    ui("axclick", "AXButton", "Buddy Station")
    time.sleep(1.4)
    # The panel is a carousel; first dot selects the Claim card.
    ui("click", str(win["x"] + 33), str(win["y"] + 761))
    time.sleep(0.8)
    return True


def panel_state():
    """Reuse the Windows judge vocabulary via claim_core, on AX button titles."""
    t = tree()
    buttons = [e for e in t if e.get("role") == "AXButton"]
    state, kw = match_state([e.get("title") or "" for e in buttons],
                            MAC_CLAIMS, MAC_DONES, done_first=True)
    if not state:
        return "UNKNOWN", None
    hit = next(e for e in buttons if kw.lower() in (e.get("title") or "").lower())
    return ("ALREADY_DONE" if state == "done" else "READY"), hit


def claim_once(win):
    state, btn = panel_state()
    log(f"[panel] state={state} btn={btn.get('title') if btn else None}")
    if state == "ALREADY_DONE":
        return "ALREADY_DONE"
    if state != "READY":
        return "UNKNOWN"
    ui("axclick", "AXButton", btn["title"])
    time.sleep(2.2)
    state2, btn2 = panel_state()
    log(f"[panel] after state={state2} btn={btn2.get('title') if btn2 else None}")
    if state2 == "ALREADY_DONE":
        return "SUCCESS"
    return "UNKNOWN"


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
    capture(win, os.path.join(BASE, "claim_pre.png"))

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
        capture(win, os.path.join(BASE, "claim_diag.png"))
        log("RESULT=FAILED reason=NO_STATION path=UIA")
        return 1

    state, btn = panel_state()
    log(f"[panel] state={state} btn={btn.get('title') if btn else None}")
    if state == "ALREADY_DONE":
        capture(win, os.path.join(BASE, "claim_result.png"))
        log(f"[T2] after_balance={before}")
        log(f"RESULT=ALREADY_DONE path={path_used} before={before} after={before}")
        return 0

    result = "FAILED"
    for attempt in range(3):
        result = claim_once(win)
        capture(win, os.path.join(BASE, "claim_result.png"))
        if result in ("SUCCESS", "ALREADY_DONE"):
            break
        log(f"[retry] attempt={attempt + 1} path={path_used}")
        ui("key", "esc")
        time.sleep(0.8)

    after = read_balance(win) if result in ("SUCCESS", "ALREADY_DONE") else None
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
