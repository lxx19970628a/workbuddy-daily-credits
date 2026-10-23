"""UIA 回退通道：输入注入不可用时，用无障碍树 Invoke 完成领取。

背景（2026-10-23 实测）：
- 自动化子进程跑在非交互桌面，SendInput 送不到任何应用（记事本实测差值 0）。
- 但 Chromium 的 UIA 无障碍树可用：账户行 / 「Buddy加油站」菜单项 / 卡内「立即领取」
  按钮都能 GetInvokePattern().Invoke() 触发，无需鼠标坐标。
- 面板是**轮播卡**（多张活动卡自动轮转），「立即领取」只在第 1 张「Buddy加油站」卡上。
  UIA 能拿到 4 个 7×7 的轮播点 ButtonControl（名字=Buddy加油站/活动通知/成长计划），
  Invoke 第 1 个即可锁定该卡再读状态。
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.abspath(__file__)))

import claim_gui_final as G
import uia_nav

CARD = (90, 770, 390, 920)          # 侧栏面板卡片区（实测锚点 y≈780~900）
WIN_W, WIN_H = 1701, 1000


def _log(s):
    G.log(s)


def card_ocr(hwnd):
    pil, rect = G.capture(hwnd)
    crop = pil.crop((int(CARD[0] - rect[0]), int(CARD[1] - rect[1]),
                     int(CARD[2] - rect[0]), int(CARD[3] - rect[1])))
    crop = crop.resize((crop.width * 2, crop.height * 2), 1)
    return " | ".join(h[3] for h in G.ocr_pil(crop, CARD[0], CARD[1]))


def switch_card1():
    """Invoke 轮播第 1 个点，锁定「Buddy加油站」卡。"""
    win = uia_nav.ensure_tree()
    cands = []
    for n, el, cx, cy in uia_nav.find(("Buddy加油站",), limit=20):
        try:
            r = el.BoundingRectangle
        except Exception:
            continue
        if el.ControlTypeName == "ButtonControl" and r.height() <= 20 and r.width() <= 30:
            cands.append((int(r.left), el))
    if not cands:
        return False
    cands.sort(key=lambda t: t[0])
    uia_nav.invoke(cands[0][1])
    time.sleep(1.6)
    return True


def read_card1(hwnd, tries=8):
    """切到卡 1 并读文案；读到领取态就返回。"""
    for _ in range(tries):
        switch_card1()
        t = card_ocr(hwnd)
        if any(k in t for k in ("立即领取", "今日已领取", "今日已领", "已领取")):
            return t
        time.sleep(0.8)
    return card_ocr(hwnd)


def read_balance():
    """账户菜单里的「积分余额 N」——T2 数值证据。"""
    acc = uia_nav.find_retry(("",), types=("MenuItemControl", "ButtonControl"),
                             priority="MenuItemControl",
                             x_max=60 + int(WIN_W * 0.26), y_min=1020 - 120,
                             max_w=340, limit=5)
    if not acc:
        return None
    uia_nav.invoke(acc[0][1])
    time.sleep(2.5)
    win = uia_nav.ensure_tree()
    val = None
    for n, el, cx, cy in uia_nav.find(("积分余额",), x_max=700, limit=10):
        if re.search(r"\d", n) and len(n) > 6:
            val = n
    uia_nav.invoke(acc[0][1])   # 收起菜单
    time.sleep(1.0)
    return val


def _open_panel_uia(hwnd, tries=12, gap=3.0):
    """UIA 打开面板。

    Chromium 的无障碍树是**懒构建**的：进程刚起时树里只有顶层节点，
    深层控件（账户行等）要等客户端探测后才出现。
    计划任务等冷启动场景实测首次即"未找到账户行元素"→ 必须轮询等待。
    """
    for i in range(tries):
        win = uia_nav.ensure_tree()
        if win is None:
            try:
                raw = uia_nav._window()
                _log(f"[路径U] 诊断：_window()={'None' if raw is None else f'{raw.Name!r}/{raw.ClassName}/hwnd={raw.NativeWindowHandle}'}")
                if raw is not None:
                    _log(f"[路径U] 诊断：deep={uia_nav._deep_count(raw)} 顶层={len(raw.GetChildren())}")
            except Exception as e:
                _log(f"[路径U] 诊断失败: {e}")
            _log(f"[路径U] 第 {i + 1} 轮：无障碍树未就绪")
            time.sleep(gap)
            continue
        acc = uia_nav.find_retry(
            ("",), types=("MenuItemControl", "ButtonControl"),
            priority="MenuItemControl",
            x_max=60 + int(WIN_W * 0.26), y_min=1020 - 120,
            max_w=340, limit=5, tries=2, gap=1.5)
        if not acc:
            try:
                _log(f"[路径U] 诊断：树深={uia_nav._deep_count(win)} "
                     f"顶层子节点={len(win.GetChildren())}")
                for c in win.GetChildren():
                    _log(f"        顶层: {c.Name!r} {c.ControlTypeName}")
            except Exception as e:
                _log(f"[路径U] 诊断失败: {e}")
            _log(f"[路径U] 第 {i + 1} 轮：未找到账户行元素")
            time.sleep(gap)
            continue
        an, acc_el, ax, ay = acc[0]
        how = uia_nav.invoke(acc_el)
        if not how:
            _log(f"[路径U] 第 {i + 1} 轮：账户行「{an}」所有 pattern 均不可用")
            time.sleep(gap)
            continue
        _log(f"[路径U] 账户行「{an}」({ax},{ay}) invoke={how}")
        time.sleep(2.5)
        gas = uia_nav.find_retry(("加油站",), x_max=60 + int(WIN_W * 0.26),
                                 y_max=ay - 10, max_w=340, limit=5)
        if not gas:
            _log(f"[路径U] 第 {i + 1} 轮：菜单中未找到「Buddy加油站」")
            time.sleep(gap)
            continue
        gn, gas_el, gx, gy = gas[0]
        how2 = uia_nav.invoke(gas_el)
        if not how2:
            _log(f"[路径U] 第 {i + 1} 轮：「{gn}」所有 pattern 均不可用")
            time.sleep(gap)
            continue
        _log(f"[路径U] 「{gn}」({gx},{gy}) invoke={how2}")
        time.sleep(4.0)
        return True
    return False


def claim_via_uia(hwnd):
    """返回 (ok: bool, status: str)。status ∈ SUCCESS / ALREADY_DONE / UNKNOWN。"""
    _log("[路径U] 进入 UIA 无障碍通道（不依赖键鼠注入）")
    G.activate(hwnd)
    time.sleep(1.0)

    if not _open_panel_uia(hwnd):
        _log("[路径U] 面板未能打开")
        return False, "UNKNOWN"
    time.sleep(2.0)

    before = read_card1(hwnd)
    _log(f"[路径U] 卡1(前) = {before}")
    bal_before = read_balance()
    _log(f"[路径U] 积分余额(前) = {bal_before}")

    if "立即领取" in before or "即领取" in before:
        win = uia_nav.ensure_tree()
        claim = uia_nav.find(("立即领取",), limit=5)
        if not claim:
            _log("[路径U] 未找到「立即领取」元素")
            return False, "UNKNOWN"
        cn, cel, cx, cy = claim[0]
        how = uia_nav.invoke(cel)
        _log(f"[路径U] Invoke「{cn}」({cx},{cy}) -> {how}")
        time.sleep(3.0)
        after = read_card1(hwnd)
        _log(f"[路径U] 卡1(后) = {after}")
        pil, rect = G.capture(hwnd)
        crop = pil.crop((int(CARD[0] - rect[0]), int(CARD[1] - rect[1]),
                         int(CARD[2] - rect[0]), int(CARD[3] - rect[1])))
        crop = crop.resize((crop.width * 2, crop.height * 2), 1)
        crop.save("claim_uia_after.png")
        if "今日已领" in after or "已领取" in after:
            bal_after = read_balance()
            _log(f"[路径U] 积分余额(后) = {bal_after}")
            return True, "SUCCESS"
        return False, "UNKNOWN"

    if "已领取" in before:
        _log("[路径U] 初始即 S2（今日已领取）")
        return True, "ALREADY_DONE"

    _log("[路径U] 卡片状态不明（S3）")
    return False, "UNKNOWN"


if __name__ == "__main__":
    wins = G.find_window()
    if not wins:
        print("NO_WINDOW")
        sys.exit(2)
    h = wins[0][0]
    ok, st = claim_via_uia(h)
    print("RESULT=" + st)
    sys.exit(0 if ok else 1)
