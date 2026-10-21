"""UIA 定位器：读 WorkBuddy 无障碍树拿真实文本+精确矩形，OCR 形近字问题由此绕开。"""
import time

import uiautomation as uia

_win = None
_activated = False


def _window():
    global _win
    if _win is None:
        for c in uia.GetRootControl().GetChildren():
            if "WorkBuddy" in (c.Name or ""):
                _win = c
                break
    return _win


def _has_named(win):
    try:
        return any((c.Name or "").strip() for c in win.GetChildren())
    except Exception:
        return False


def ensure_tree(wait=6.0):
    """Chromium 收到 UIA 客户端探测后才开无障碍树：先戳一下，等激活再重读。"""
    global _activated
    w = _window()
    if w is None:
        return None
    if _activated or _has_named(w):
        _activated = True
        return w
    try:
        _ = [c.Name for c in w.GetChildren()]
    except Exception:
        pass
    time.sleep(wait)
    _activated = _has_named(w)
    return w if _activated else None


def find(keywords, x_max=None, y_min=None, y_max=None, max_w=None,
         min_w=20, types=None, priority=None, limit=10, timeout=18):
    """按子串找元素，返回 [(name, el, cx, cy)]。

    排序：priority 类型优先（如账户行只认 MenuItemControl），其余按面积小者先（叶子）。
    x_max/y_min/y_max/max_w/min_w 用于排除主对话区文本（宽且靠右）与图标碎片；
    cx/cy 仅供日志/缓存，操作一律走 invoke()。
    """
    w = ensure_tree()
    if w is None:
        return []
    out = []

    def walk(c, d=0):
        if d > timeout or len(out) >= limit:
            return
        try:
            children = c.GetChildren()
        except Exception:
            return
        for ch in children:
            if len(out) >= limit:
                return
            try:
                n = (ch.Name or "").strip()
                r = ch.BoundingRectangle
                tn = ch.ControlTypeName
            except Exception:
                n, r, tn = "", None, ""
            if n and r and r.width() > 0 and any(k in n for k in keywords):
                if not (x_max is not None and r.left > x_max) \
                   and not (y_min is not None and r.top < y_min) \
                   and not (y_max is not None and r.top > y_max) \
                   and not (max_w is not None and r.width() > max_w) \
                   and not (min_w is not None and r.width() < min_w) \
                   and not (types and tn not in types):
                    out.append((0 if tn == priority else 1, r.width() * r.height(),
                                n, ch, int(r.left + r.width() / 2), int(r.top + r.height() / 2)))
            walk(ch, d + 1)

    walk(w)
    out.sort(key=lambda t: (t[0], t[1]))
    return [(n, el, cx, cy) for _p, _a, n, el, cx, cy in out]


def invoke(el):
    """直接驱动元素：按可用 pattern 逐级降级，不经过鼠标坐标。返回所用通道名或 None。"""
    for name, fn in (
        ("Invoke", lambda: el.GetInvokePattern().Invoke()),
        ("LegacyIAccessible", lambda: el.GetLegacyIAccessiblePattern().DoDefaultAction()),
        ("ExpandCollapse", lambda: el.GetExpandCollapsePattern().Expand()),
    ):
        try:
            fn()
            return name
        except Exception:
            continue
    try:
        el.Click(simulateMove=False)
        return "Click"
    except Exception:
        return None


def find_retry(keywords, tries=3, gap=3.0, **kw):
    """无障碍树激活/构建有竞态（顶层有名字≠深层已就绪），空结果时等一会重扫。"""
    for i in range(tries):
        r = find(keywords, **kw)
        if r:
            return r
        if i < tries - 1:
            time.sleep(gap)
    return []
