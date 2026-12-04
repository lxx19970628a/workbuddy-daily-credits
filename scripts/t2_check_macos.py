"""T2 verification for macOS: account balance + station button state (UIA only)."""
import sys
import time

import claim_macos as m


def main():
    m.ui("activate")
    time.sleep(0.5)
    win = m.main_window()
    if not win:
        print("[T2] NO_WINDOW")
        return 1
    balance, station = m.menu_probe(win)
    if station is None or not m.press(station["_idx"]):
        print("[T2] NO_STATION")
        return 1
    time.sleep(0.8)
    state, btn, _nodes = m.judge(win)
    print("[balance]", balance)
    print("[panel]", state, btn.get("title") if btn else None)
    print("[T2]", (None, balance))
    m.ui("key", "esc")
    return 0 if balance is not None else 1


if __name__ == "__main__":
    sys.exit(main())
