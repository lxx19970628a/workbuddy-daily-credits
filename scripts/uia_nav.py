"""UIA 定位器：读 WorkBuddy 无障碍树拿真实文本+精确矩形，OCR 形近字问题由此绕开。"""
import ctypes
import time

import uiautomation as uia

_win = None
_activated = False

# Chromium 只有在收到 UIA/MSAA 客户端探测后才构建完整 AX 树；
# 否则窗口只暴露浅层节点（实测：计划任务冷启动时 named 节点仅 3 个，
# 交互式会话中可达 300+）。显式发 WM_GETOBJECT(OBJID_CLIENT) 主动触发。
_user32 = ctypes.windll.user32
_WM_GETOBJECT = 0x003D
_OBJID_CLIENT = 0xFFFFFFFC


def _poke_ax(hwnd):
    """向 Chromium 窗口发 WM_GETOBJECT，促其开启无障碍树。"""
    for lparam in (_OBJID_CLIENT, -1, 0xFFFFFFFF):
        try:
            _user32.SendMessageW(int(hwnd), _WM_GETOBJECT, 0, int(lparam))
        except Exception:
            pass
    time.sleep(1.0)


def _window():
    """按 hwnd 精确绑定 WorkBuddy 客户端窗口。

    ⚠️ 不要再用「根节点子窗口中名字含 WorkBuddy」来定位 ——
    Edge 打开的 WorkBuddy 网页标题是「WorkBuddy - 个人中心 - Microsoft Edge」，
    在计划任务环境下它恰好排在前面，会把整个 UIA 树指到浏览器上（实测树深 78、
    账户行完全找不到）。必须用 hwnd 或 ClassName=Chrome_WidgetWin_1 精确锁定。
    """
    global _win
    if _win is not None:
        return _win
    # 1) 首选：G.find_window 拿 hwnd（G 已按 exe 路径排除浏览器）→ ControlFromHandle
    try:
        import claim_gui_final as G
        wins = G.find_window()
        if wins:
            h = int(wins[0][0])
            try:
                c = uia.ControlFromHandle(h)
            except Exception:
                c = None
            if c is not None:
                _win = c
                return _win
            # 2) 兜底：遍历根子节点，按 hwnd 精确匹配
            #    （计划任务环境下客户端在 UIA 根里是**无名** PaneControl，
            #     只按 Name 过滤会漏掉它）
            for c in uia.GetRootControl().GetChildren():
                try:
                    if int(c.NativeWindowHandle) == h:
                        _win = c
                        return _win
                except Exception:
                    continue
    except Exception:
        pass
    # 3) 最后兜底：按 Name 恰为 WorkBuddy 且进程名为 WorkBuddy.exe
    try:
        for c in uia.GetRootControl().GetChildren():
            if (c.Name or "").strip() != "WorkBuddy":
                continue
            if not _is_workbud_app(c):
                continue
            _win = c
            return _win
    except Exception:
        pass
    return _win


def _is_workbud_app(ctrl):
    """严格校验：该 UIA 控件确实是 WorkBuddy **客户端**（不是 Edge 里的 WorkBuddy 网页）。

    Edge 打开的 WorkBuddy 网页：ClassName 同为 Chrome_WidgetWin_1、Name 含 "WorkBuddy"、
    标题为「WorkBuddy - 个人中心 - Microsoft Edge」→ 只看名字会误判。
    必须核对所属进程的可执行文件名 == WorkBuddy.exe。
    """
    try:
        h = int(ctrl.NativeWindowHandle)
    except Exception:
        return False
    if not h:
        return False
    try:
        import win32api
        import win32con
        import win32process
        _, pid = win32process.GetWindowThreadProcessId(h)
        hp = win32api.OpenProcess(win32con.PROCESS_QUERY_INFORMATION, False, pid)
        exe = win32process.GetModuleFileNameEx(hp, 0)
        win32api.CloseHandle(hp)
        return exe.lower().endswith("workbuddy.exe")
    except Exception:
        return False


def _has_named(win):
    try:
        return any((c.Name or "").strip() for c in win.GetChildren())
    except Exception:
        return False


def _deep_count(win, limit=60):
    """统计深层命名节点数 —— AX 树是否真正构建的判据。"""
    n = 0

    def walk(c, d=0):
        nonlocal n
        if d > 12 or n >= limit:
            return
        try:
            children = c.GetChildren()
        except Exception:
            return
        for ch in children:
            try:
                if (ch.Name or "").strip():
                    n += 1
            except Exception:
                pass
            walk(ch, d + 1)

    walk(win)
    return n


def ensure_tree(wait=6.0):
    """Chromium 收到 UIA 客户端探测后才开无障碍树：先戳一下，等激活再重读。

    ⚠️ 判据不能用「顶层子节点是否有名字」—— 计划任务环境下客户端在 UIA 根里是
    **无名** PaneControl，顶层检查会永远判为未就绪。改用深层命名节点数（≥25 为已就绪）。
    """
    global _activated
    w = _window()
    if w is None:
        return None
    if _activated:
        return w
    # 未激活：主动 poke + 轮询等待深层构建
    try:
        _poke_ax(w.NativeWindowHandle)
    except Exception:
        pass
    for _ in range(max(2, int(wait / 1.5))):
        if _deep_count(w) >= 25:
            _activated = True
            return w
        time.sleep(1.5)
    # 兜底：至少顶层可读就继续（可能树较浅但够用）
    if _has_named(w):
        _activated = True
        return w
    return None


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
