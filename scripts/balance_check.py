"""余额探针：打开账户菜单读「积分余额」，作为 v8.1 新 UI 的 T2 替代证据。"""
import re
import sys
import time

import claim_gui_final as g


def _norm_num(s):
    return (s or "").replace("，", ",").replace("．", ".").replace(" ", "")


def read_balance(hwnd):
    """Esc 复位 → 点账户行 → OCR 菜单 → 解析「积分余额」。返回 float 或 None。"""
    g.press_esc()
    time.sleep(1.0)
    hits, pil, rect, _ = g.read_sidebar(hwnd)
    acc = g.find_account_hit(hits, rect)
    if not acc:
        print("[probe] 未找到账户行")
        return None
    g.click(acc[0], acc[1], "probe-account")
    time.sleep(2.6)
    p2, r2 = g.capture(hwnd)
    hits2 = g.ocr_pil(p2, r2[0], r2[1])
    pil2 = p2
    pil2.save(g.os.path.join(g.BASE, "balance_menu.png"))
    rows = {}
    for cx, cy, sc, txt in hits2:
        rows.setdefault(round(cy / 20.0), []).append((cx, txt or ""))
    bal = None
    label_rows = [k for k, items in rows.items()
                  if any("积分余额" in (t or "").replace(" ", "") for _x, t in items)]
    for k in label_rows:
        cands = []
        for kk in (k, k + 1, k + 2):
            for _x, t in rows.get(kk, []):
                s = _norm_num(t)
                if re.fullmatch(r"[\d,]+(\.\d+)?", s):
                    cands.append(s)
        if cands:
            bal = float(cands[0].replace(",", ""))
            break
    g.press_esc()
    return bal


def main():
    wins = g.find_window()
    if not wins:
        print("BALANCE=None")
        return 1
    hwnd, _title = wins[0]
    g.activate(hwnd)
    time.sleep(0.6)
    bal = None
    for _attempt in range(3):
        bal = read_balance(hwnd)
        if bal is not None:
            break
        time.sleep(1.0)
    print(f"BALANCE={bal}")
    return 0 if bal is not None else 1


if __name__ == "__main__":
    sys.exit(main())
