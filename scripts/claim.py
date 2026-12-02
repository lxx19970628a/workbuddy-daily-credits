"""Cross-platform entrypoint for the daily-credits skill.

Usage: python claim.py
Windows -> claim_gui_final.py (pywin32 + UIA + Windows OCR)
macOS   -> claim_macos.py (pure Accessibility UIA, no screenshots/OCR)
"""
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)


def main():
    if sys.platform == "win32":
        import claim_gui_final
        return claim_gui_final.main()
    if sys.platform == "darwin":
        import claim_macos
        return claim_macos.main()
    print(f"RESULT=FAILED reason=UNSUPPORTED_PLATFORM:{sys.platform}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
