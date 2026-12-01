"""T2 verification for macOS: account balance + station button state."""
import os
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
    balance = m.read_balance(win)
    m.capture(win, os.path.join(m.BASE, "evidence_t2_panel.png"))
    if not m.open_station(win):
        print("[T2] NO_STATION")
        return 1
    state, btn = m.panel_state()
    m.capture(win, os.path.join(m.BASE, "evidence_t2_panel.png"))
    print("[balance]", balance)
    print("[panel]", state, btn.get("title") if btn else None)
    print("[T2]", (None, balance))
    m.ui("key", "esc")
    return 0 if balance is not None else 1


if __name__ == "__main__":
    sys.exit(main())
