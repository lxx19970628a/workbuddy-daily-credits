"""WorkBuddy 每日积分自动领取（Windows，UI 结构与 OCR 对策见 SKILL.md）。"""
import ctypes

def _set_dpi_aware():
    """必须在调用任何 GDI 坐标相关 API 之前执行（窗口截图 / 点击 / OCR 全依赖）。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)   # per-monitor v2
        return "per-monitor-v2"
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        return "system"
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
        return "legacy"
    except Exception:
        return "none"


DPI_MODE = _set_dpi_aware()

import json
import os
import re
import sys
import time

try:
    from PIL import Image, ImageChops
    import win32gui
    import win32con
    import win32api
    import win32process
except ImportError as e:
    print(f"[FATAL] 缺少核心依赖: {e}")
    print("        请执行： python -m pip install pywin32 Pillow")
    sys.exit(2)


def _mouse_event_input(flags, dx=0, dy=0, data=0):
    """鼠标事件（SendInput）。"""

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long),
                    ("mouseData", ctypes.c_ulong), ("dwFlags", ctypes.c_ulong),
                    ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]

    class _INPUTunion(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", ctypes.c_ulong), ("union", _INPUTunion)]

    inp = INPUT()
    inp.type = 0  # INPUT_MOUSE
    inp.union.mi = MOUSEINPUT(dx, dy, data, flags, 0, None)
    ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def _key_event_input(vk, up=False):
    """按键事件（SendInput）。"""

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort),
                    ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                    ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]

    class _INPUTunion(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", ctypes.c_ulong), ("union", _INPUTunion)]

    inp = INPUT()
    inp.type = 1  # INPUT_KEYBOARD
    inp.union.ki = KEYBDINPUT(vk, 0, 0x0002 if up else 0, 0, None)
    ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_WHEEL = 0x0800
VK_ESCAPE = 0x1B


def move_to(x, y, duration=None):
    """移动鼠标到绝对坐标。"""
    ctypes.windll.user32.SetCursorPos(int(x), int(y))


def click_at(x, y):
    """在绝对坐标点击一次（SendInput）。"""
    ctypes.windll.user32.SetCursorPos(int(x), int(y))
    time.sleep(0.05)
    _mouse_event_input(MOUSEEVENTF_LEFTDOWN)
    time.sleep(0.03)
    _mouse_event_input(MOUSEEVENTF_LEFTUP)


def press_esc():
    """按一次 Esc。"""
    _key_event_input(VK_ESCAPE)
    time.sleep(0.02)
    _key_event_input(VK_ESCAPE, up=True)


def scroll(direction):
    """滚轮滚动。direction > 0 向上，< 0 向下。"""
    _mouse_event_input(MOUSEEVENTF_WHEEL, data=(120 if direction > 0 else -120))

BASE = os.path.dirname(os.path.abspath(__file__))
OUTPUT_RESULT = os.path.join(BASE, "claim_result.png")   # 点击后 / 终态（覆盖）
PRE_RESULT = os.path.join(BASE, "claim_pre.png")         # 点击前 S1（覆盖）
GROWTH_SHOT = os.path.join(BASE, "claim_diag.png")       # 路径 3 整屏诊断图（覆盖）
RUN_LOG = os.path.join(BASE, "claim_run.log")            # 运行日志（覆盖，非追加）

FASTPATH_FILE = os.path.join(BASE, "claim_fastpath.json")
FASTPATH_SCHEMA = 1

_LAST_NAV = {}

_PS5_EXE = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                        r"System32\WindowsPowerShell\v1.0\powershell.exe")
_PS1_OCR = os.path.join(BASE, "ocr_winrt.ps1")
_CREATE_NO_WINDOW = 0x08000000
_OCR_READY = False


def _norm_ocr_text(s):
    """去掉系统 OCR 在 CJK/数字字符间插入的空格（「立 即 领 取」→「立即领取」）。"""
    return re.sub(r"(?<=[\u4e00-\u9fff0-9A-Za-z])\s+(?=[\u4e00-\u9fff0-9A-Za-z])", "", s or "").strip()


def _ocr_check_env():
    """启动时一次性校验 OCR 运行环境（PowerShell 5.1 + ocr_winrt.ps1 + 中文引擎）。"""
    global _OCR_READY
    if not os.path.isfile(_PS5_EXE):
        print(f"[FATAL] 找不到 Windows PowerShell 5.1：{_PS5_EXE}")
        print("        本脚本依赖系统自带 OCR，必须是 Win10/11 默认环境。")
        sys.exit(2)
    if not os.path.isfile(_PS1_OCR):
        print(f"[FATAL] 缺少 OCR 调用器：{_PS1_OCR}")
        print("        请确认 skill 完整安装（scripts/ocr_winrt.ps1 必须存在）。")
        sys.exit(2)
    data = _ocr_winrt_raw(Image.new("RGB", (8, 8), "white"))
    if str(data.get("lang", "")).startswith("zh"):
        _OCR_READY = True
        log(f"[ocr] Windows 系统 OCR 就绪（{data['lang']}）")
        return
    print("[FATAL] Windows 系统 OCR 不可用（未识别到中文引擎）。")
    print(f"        错误：{data.get('err') or '未知'}")
    print("        请到「设置 → 时间和语言 → 语言」添加「中文(简体)」语言包（含 OCR 功能）。")
    print("        Win10/11 中文系统默认自带，通常无需操作。")
    sys.exit(2)


def _ocr_winrt_raw(pil):
    """调 ocr_winrt.ps1 识别一张 PIL 图，返回 {'lang':str,'lines':[...]}。"""
    import subprocess
    import tempfile
    tmpdir = tempfile.gettempdir()
    img_path = os.path.join(tmpdir, "wb_ocr_in.png")
    out_path = os.path.join(tmpdir, "wb_ocr_out.json")
    pil.save(img_path, "PNG")
    subprocess.run(
        [_PS5_EXE, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", _PS1_OCR,
         "-ImgPath", img_path, "-OutPath", out_path],
        timeout=120, creationflags=_CREATE_NO_WINDOW,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(out_path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def _ocr_hits(data, ox=0, oy=0):
    """把 OCR JSON 转成 [(cx,cy,score,text)]。按相邻词间距合并词组："""
    hits = []
    for line in data.get("lines", []):
        words = line.get("words") or []
        if not words:
            t = _norm_ocr_text(line.get("text", ""))
            if t:
                hits.append((int(line["x"] + line["w"] / 2) + ox,
                             int(line["y"] + line["h"] / 2) + oy, 0.90, t))
            continue
        group, gx0, gy0, gx1, gy1 = [], None, None, None, None
        for w in words:
            wx0, wy0 = w["x"], w["y"]
            wx1, wy1 = wx0 + w["w"], wy0 + w["h"]
            if group and gx1 is not None:
                gap = wx0 - gx1
                if gap > max(24.0, 1.5 * (gy1 - gy0)):   # 大间隙 → 断组
                    t = _norm_ocr_text("".join(group))
                    if t:
                        hits.append((int((gx0 + gx1) / 2) + ox, int((gy0 + gy1) / 2) + oy, 0.90, t))
                    group, gx0, gy0, gx1, gy1 = [], None, None, None, None
            group.append(w.get("text", ""))
            gx0 = wx0 if gx0 is None else min(gx0, wx0)
            gy0 = wy0 if gy0 is None else min(gy0, wy0)
            gx1 = wx1 if gx1 is None else max(gx1, wx1)
            gy1 = wy1 if gy1 is None else max(gy1, wy1)
        if group and gx0 is not None:
            t = _norm_ocr_text("".join(group))
            if t:
                hits.append((int((gx0 + gx1) / 2) + ox, int((gy0 + gy1) / 2) + oy, 0.90, t))
    return hits

from claim_core import KEY_CLAIM, KEY_CLAIMS, KEY_DONES
KEY_STREAKS = ("连续登录", "已连登")

KEY_LIST_CLAIM = ("领取积分",)
KEY_LIST_DONES = KEY_DONES + ("领取成功", "领取完成", "已领取奖励")
LIST_DONE_MARKERS = ("领取成功", "领取完成")

KEY_UPDATE_BAR = ("新版本就绪", "重启升级", "更新日志")
KEY_CARD_ANCHOR = ("Buddy加油站", "今日可领100积分", "Buddy应用")


def sanitize_hits(hits):
    """剔除更新提示条带造成的假阳性命中（见 KEY_UPDATE_BAR 注释）。"""
    bars = [h for h in hits if any(k in norm_txt(h[3]) for k in KEY_UPDATE_BAR)]
    if not bars:
        return hits
    bands = [(h[1] - 28, h[1] + 28) for h in bars]
    kept = [h for h in hits if not any(a <= h[1] <= b for a, b in bands)]
    return kept


def card_band(hits):
    """以卡片锚点（Buddy加油站 / 今日可领100积分 / Buddy应用）求卡片纵带 (y0, y1)；"""
    anchors = [h for h in hits if is_card_hit(h)]
    if not anchors:
        return None
    ys = [h[1] for h in anchors]
    span = max(ys) - min(ys)
    pad = max(90, min(int(span * 0.75) + 80, 200))   # 自适应余量
    return (min(ys) - pad, max(ys) + pad)


_CONFUSABLE = {"额": "领", "莓": "每"}


def norm_txt(s):
    s = (s or "").replace(" ", "")
    return "".join(_CONFUSABLE.get(c, c) for c in s)

SIDEBAR_W = 380          # 侧栏宽度的**保守上限**（比例估算失败时的兜底）
CARD_H = 340             # 侧栏底部区域的**保守上限**（同上）
SIDEBAR_RATIO = 0.16     # 侧栏宽 ≈ 窗口宽 × 0.16（实测 380/2582≈0.147，取 0.16 留余量）
SIDEBAR_MAX = 520        # 侧栏宽度上限（防宽屏下比例估算过大）
CARD_RATIO = 0.26        # 卡片区高 ≈ 窗口高 × 0.26（实测 340/1402≈0.243）


def sidebar_w(rect):
    """自适应侧栏宽度：按窗口宽度比例估算，clamp 到 [260, SIDEBAR_MAX]。"""
    return max(260, min(int((rect[2] - rect[0]) * SIDEBAR_RATIO), SIDEBAR_MAX))


def card_h(rect):
    """自适应卡片区高度：按窗口高度比例估算，clamp 到 [240, 460]。"""
    return max(240, min(int((rect[3] - rect[1]) * CARD_RATIO), 460))


def log(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        with open(RUN_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def find_window():
    """查找 WorkBuddy 桌面客户端主窗口（严格排除浏览器）。"""
    vis, hid = [], []
    stats = {"min": 0}

    def cb(hwnd, _):
        title = win32gui.GetWindowText(hwnd)
        if "WorkBuddy" not in title:
            return
        if any(b in title for b in ("Microsoft Edge", "Google Chrome", "Mozilla Firefox")):
            return
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            h = win32api.OpenProcess(win32con.PROCESS_QUERY_INFORMATION, False, pid)
            exe = win32process.GetModuleFileNameEx(h, 0)
            win32api.CloseHandle(h)
            if any(b in exe.lower() for b in ("msedge.exe", "chrome.exe", "firefox.exe")):
                return
        except Exception:
            pass
        try:
            if win32gui.GetClassName(hwnd) != "Chrome_WidgetWin_1":
                return
        except Exception:
            return
        if win32gui.IsIconic(hwnd):
            stats["min"] += 1
        (vis if win32gui.IsWindowVisible(hwnd) else hid).append((hwnd, title))

    win32gui.EnumWindows(cb, None)
    if stats["min"]:
        log(f"[find_window] 注意：{stats['min']} 个候选窗口处于最小化（rect 为 -32000 哨兵）")
    vis.sort(key=lambda w: win32gui.IsIconic(w[0]))
    return vis + hid


def session_locked():
    """会话是否锁屏。锁屏时 SendInput 的点击进不了应用（落在锁屏窗口上），
    而 PrintWindow 走窗口消息仍然正常 —— 于是表现为「OCR 读得到、点不动」，
    探针像素差恒为 0。这是夜间定时任务的典型死锁，必须在动手前就识别出来。"""
    u = ctypes.windll.user32
    fg = u.GetForegroundWindow()
    if not fg:
        return False
    buf = ctypes.create_unicode_buffer(256)
    u.GetWindowTextW(fg, buf, 256)
    return "Lock Screen" in (buf.value or "") or "锁屏" in (buf.value or "")


def _desktop_name(h):
    """取桌面/窗口站的名字。UOI_NAME = 2。"""
    u = ctypes.windll.user32
    buf = ctypes.create_unicode_buffer(256)
    need = ctypes.c_ulong()
    if not h:
        return None
    if u.GetUserObjectInformationW(h, 2, buf, 512, ctypes.byref(need)):
        return buf.value
    return None


def _probe_input_injection():
    """功能法实测：本进程能否把键盘输入真正投递到一个真实应用。

    做法：开一个记事本 →聚焦 → 用 SendInput 敲2 个字符 →
    **用 PrintWindow 抓它自己**（不受遮挡影响，这点至关重要）→ 比对像素差。

    ⚠️ 绝不能用「屏幕区域截图」来判断（2026-10-23 实踩）：
    自动化子进程自己所在的 cmd 控制台窗口常常正好盖在目标区域上，
    控制台内容变化（命令回显/滚动）会产生几千点的像素差，
    让人误判为「输入成功」。实测就因此得到过 INPUT WORKS 的假阳性，
    而同一时刻 PrintWindow 证据显示记事本光标仍停在第1 行第1 列。

    返回 (ok: bool, detail: str)
    """
    import subprocess

    try:
        subprocess.Popen(["notepad.exe"])
    except Exception as e:
        return True, f"无法启动记事本做实测({e})，跳过检测"   # 检测不了就别拦

    time.sleep(3.0)
    u = ctypes.windll.user32
    fg = u.GetForegroundWindow()
    if not fg:
        return False, "记事本启动后没有前台窗口"

    try:
        got = print_window(fg)
        if not got:
            return True, "PrintWindow 抓不到记事本，跳过检测"
        before = got[0] if isinstance(got, tuple) else got
        for ch in "ZQ":
            _key_event_input(ord(ch))
            time.sleep(0.15)
        time.sleep(2.0)
        got2 = print_window(fg)
        if not got2:
            return True, "PrintWindow 抓不到记事本，跳过检测"
        after = got2[0] if isinstance(got2, tuple) else got2
        if before.size != after.size:
            return True, "两次抓图尺寸不同，跳过检测"
        ba = before.convert("L")
        aa = after.convert("L")
        diff = int(sum(abs(p - q) for p, q in zip(ba.getdata(), aa.getdata())))
    except Exception as e:
        return True, f"实测过程异常({e})，跳过检测"
    finally:
        try:
            subprocess.run(["taskkill", "/IM", "notepad.exe", "/F"],
                           capture_output=True, timeout=10)
        except Exception:
            pass

    if diff <= 3000:
        return False, f"记事本实测无响应（PrintWindow 像素差={diff}，阈值 3000）"
    return True, f"记事本实测有响应（像素差={diff}）"


def input_injectable():
    """本进程能否注入键鼠输入（功能法实测）。

    自动化子进程跑在**非交互桌面**上时，SendInput 会「返回 1 但事件被丢弃」——
    SendInput / SetCursorPos / SetForegroundWindow 全部正常返回，
    可任何应用（连记事本）都收不到输入。这与锁屏是两回事：
    锁屏时 fg 是 Lock Screen，这里 fg 是真实应用。

    ⚠️ 判据演进史（都是实测踩出来的，别退回旧写法）：
    1. 最早比桌面**句柄** `inp != cur` —— **恒为假阳性**。
       `OpenInputDesktop()` 每次调用都新建句柄，即使指向同一个桌面，
       句柄值也必然不同（实测 Default 桌面：412 vs 492，名字都是 `Default`）。
       结果脚本在注入完全正常时也会秒退报 NO_INPUT_DESKTOP。
    2. 改比桌面**名字** —— 修掉了上面的假阳性，但仍只是**必要条件**，
       名字一致不代表输入真的投递得进去。
    3. 现在改为**功能法实测**（见 _probe_input_injection）：开记事本、真敲键盘、
       用 PrintWindow 抓它自己看像素差。这是唯一可信的判据。
       名字比对只作为快速前置，失败才落到功能实测。
    """
    u = ctypes.windll.user32
    k = ctypes.windll.kernel32
    try:
        cur = _desktop_name(u.GetThreadDesktop(k.GetCurrentThreadId()))
        inp = _desktop_name(u.OpenInputDesktop(0, False, 0x0001))
        if inp and cur and inp != cur:
            log(f"[guard] 桌面名不一致 thread={cur!r} input={inp!r} → 非交互桌面")
            return False
        log(f"[guard] 桌面名一致 ({cur!r}) → 进一步做输入功能实测")
    except Exception as e:
        log(f"[guard] 桌面比对异常({e}) → 直接做功能实测")

    ok, detail = _probe_input_injection()
    log(f"[guard] 输入功能实测：{detail}")
    if not ok:
        log("[guard] 实测确认输入无法送达任何应用 → 判定非交互桌面")
    return ok


def activate(hwnd):
    """恢复+置前。置前失败也返回当前是否前台（PrintWindow 不依赖前台）。"""
    u = ctypes.windll.user32
    if win32gui.IsIconic(hwnd):
        for cmd in (win32con.SW_SHOWNORMAL, win32con.SW_RESTORE):
            u.ShowWindowAsync(hwnd, cmd)
            time.sleep(1.2)
            if not win32gui.IsIconic(hwnd):
                break
        if win32gui.IsIconic(hwnd):
            win32gui.SetWindowPos(hwnd, 0, 200, 100, 1400, 900,
                                 0x0040 | 0x0001 | 0x0002 | 0x0020)
            time.sleep(1.0)
    if not win32gui.IsWindowVisible(hwnd):
        try:
            win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        except Exception:
            pass
        time.sleep(0.6)
    _l, _t, _r, _b = win32gui.GetWindowRect(hwnd)
    if _l <= -32000 or _t <= -32000:
        log(f"[activate] 警告：还原后矩形仍为哨兵 {(_l,_t,_r,_b)}（窗口仍最小化/不可用）")
    # v8.2:不再强制 SW_MAXIMIZE。在高DPI 多屏环境下，最大化会让Electron 渲染表面
    # 与窗口矩形失同步，PrintWindow 会返回脏帧（内容只占左上角），导致探针像素差恒为 0
    # 并把所有 OCR 坐标算错。这里统一恢复成固定尺寸的非最大化窗口，几何才可靠。
    if win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE) & win32con.WS_MAXIMIZE:
        try:
            u.ShowWindowAsync(hwnd, win32con.SW_SHOWNORMAL)
            time.sleep(1.0)
            u.SetWindowPos(hwnd, 0, 60, 40, 1700, 1000, 0x0004)  # SWP_NOZORDER
            time.sleep(1.5)
        except Exception:
            pass
    u.AllowSetForegroundWindow(-1)
    win32api.keybd_event(0, 0, 0, 0)
    for _ in range(8):
        try:
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            pass
        if win32gui.GetForegroundWindow() == hwnd:
            return True
        time.sleep(0.3)
    return win32gui.GetForegroundWindow() == hwnd


_UI_LIVE_DIFF_MIN = 3000      # 探针点击后判定「UI 活着」的最小像素变化量
_RENDERER_WAIT = 30           # 等待新 renderer + 新窗口出现的秒数


def _img_diff(a, b):
    """两图「有变化的像素数」。纯 Pillow 实现，不依赖 numpy。"""
    try:
        if a is None or b is None:
            return 0
        if a.size != b.size:
            return 10 ** 9
        diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
        r, g, bl = diff.split()
        dr, dg, db = r.tobytes(), g.tobytes(), bl.tobytes()
        return sum(1 for i in range(len(dr))
                   if dr[i] + dg[i] + db[i] > 30)
    except Exception:
        return 0


def _ancestor_pids():
    """自身进程的祖先链（含自身），用于避免误杀承载本会话的进程。"""
    TH32CS_SNAPPROCESS = 2

    class _PE(ctypes.Structure):
        _fields_ = [("dwSize", ctypes.c_uint32), ("cntUsage", ctypes.c_uint32),
                    ("th32ProcessID", ctypes.c_uint32), ("th32DefaultHeapID", ctypes.c_void_p),
                    ("th32ModuleID", ctypes.c_uint32), ("cntThreads", ctypes.c_uint32),
                    ("th32ParentProcessID", ctypes.c_uint32), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", ctypes.c_uint32), ("szExeFile", ctypes.c_char * 260)]
    k = ctypes.windll.kernel32
    snap = k.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    e = _PE()
    e.dwSize = ctypes.sizeof(_PE)
    parent = {}
    ok = k.Process32First(snap, ctypes.byref(e))
    while ok:
        parent[e.th32ProcessID] = e.th32ParentProcessID
        ok = k.Process32Next(snap, ctypes.byref(e))
    chain, pid = set(), win32api.GetCurrentProcessId()
    for _ in range(12):
        if not pid or pid in chain:
            break
        chain.add(pid)
        pid = parent.get(pid, 0)
    return chain


def _wb_procs():
    """{pid: (ppid, cmdline)}；用 WMI（win32com），失败返回 {}。"""
    out = {}
    try:
        import win32com.client
        wmi = win32com.client.GetObject("winmgmts:")
        rows = wmi.ExecQuery(
            "SELECT ProcessId,ParentProcessId,CommandLine FROM Win32_Process "
            "WHERE Name='WorkBuddy.exe'")
        for r in rows:
            out[int(r.ProcessId)] = (int(r.ParentProcessId or 0), r.CommandLine or "")
    except Exception as exc:
        log(f"[revive] WMI 枚举失败: {exc}")
    return out


def _restart_renderer(main_hwnd):
    """杀掉挂死的 renderer，等待 Electron 拉起新 renderer 并重载页面。"""
    import subprocess
    chain = _ancestor_pids()
    procs = _wb_procs()
    if not procs:
        log("[revive] 无法枚举进程，放弃自愈")
        return None
    try:
        _, main_pid = win32process.GetWindowThreadProcessId(main_hwnd)
    except Exception:
        main_pid = None
    victims = []
    for pid, (ppid, cmd) in procs.items():
        if "--type=renderer" not in cmd:
            continue
        if pid in chain:                       # 绝不误杀自身宿主
            continue
        if main_pid and ppid != main_pid:      # 只认主进程的直接子 renderer
            continue
        victims.append(pid)
    if not victims:
        log("[revive] 未找到可重启的 renderer（命令行为空的旧版 Electron 会走此分支）")
        return None
    log(f"[revive] 重启 renderer: {victims}（主进程 {main_pid}）")
    for pid in victims:
        try:
            r = subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                               capture_output=True, text=True, timeout=20)
            log(f"[revive]   taskkill {pid} → {(r.stdout or r.stderr or '').strip()}")
        except Exception as exc:
            log(f"[revive]   taskkill {pid} 异常: {exc}")
    log("[revive] 等待新窗口/页面重载 …")
    old = main_hwnd
    for _ in range(_RENDERER_WAIT):
        time.sleep(1.0)
        wins = find_window()
        if wins and wins[0][0] != old:
            log(f"[revive] 新窗口出现 hwnd={wins[0][0]}")
            time.sleep(2.5)                    # 等页面首屏渲染
            return wins[0][0]
    log("[revive] 未监测到新窗口（原窗口可能已就地重载）")
    wins = find_window()
    return wins[0][0] if wins else None


def ensure_live_ui(hwnd):
    """v7.3：检测渲染层是否 wedged（点击无重绘 = 陈旧帧），是则重启 renderer。"""
    snap = print_window(hwnd)
    if snap is None:
        return hwnd, False
    pil0, rect0 = snap
    hits = ocr_pil(pil0, rect0[0], rect0[1])
    probe = None
    for kw in ("更多", "资料库", "定时任务", "助理", "项目"):
        for h in hits:
            if norm_txt(h[3]).strip() == kw:
                probe = h
                break
        if probe:
            break
    if not probe:
        log("[live] 未找到探针项，跳过 wedged 检测")
        return hwnd, False
    log(f"[live] 探针：点击侧栏「{probe[3]}」({probe[0]},{probe[1]})")
    click(probe[0], probe[1], "probe")
    time.sleep(2.4)
    snap2 = print_window(hwnd)
    if snap2 is None:
        return hwnd, False
    d = _img_diff(pil0, snap2[0])
    log(f"[live] 探针重绘像素差 = {d}（阈值 {_UI_LIVE_DIFF_MIN}）")
    if d >= _UI_LIVE_DIFF_MIN:
        click(probe[0], probe[1], "probe-back")     # 尽量还原原状态
        time.sleep(1.6)
        log("[live] 渲染层存活，继续正常流程")
        return hwnd, False
    log("[live] ⚠ 渲染层 wedged（点击无任何重绘）→ 重启 renderer 自愈")
    new = _restart_renderer(hwnd)
    if not new:
        log("[live] 自愈失败，将在陈旧帧上继续（预计判 UNKNOWN）")
        return hwnd, False
    return new, True


class _BMIH(ctypes.Structure):
    _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32),
                ("biHeight", ctypes.c_int32), ("biPlanes", ctypes.c_uint16),
                ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
                ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32),
                ("biYPelsPerMeter", ctypes.c_int32), ("biClrUsed", ctypes.c_uint32),
                ("biClrImportant", ctypes.c_uint32)]


def print_window(hwnd):
    """PrintWindow(PW_RENDERFULLCONTENT=2) 抓窗口自身内容。"""
    try:
        l, t, r, b = win32gui.GetWindowRect(hwnd)
    except Exception:
        return None
    w, h = r - l, b - t
    if w <= 0 or h <= 0:
        return None
    hdc = _u.GetWindowDC(hwnd)
    mdc = _g.CreateCompatibleDC(hdc)
    bmp = _g.CreateCompatibleBitmap(hdc, w, h)
    _g.SelectObject(mdc, bmp)
    ok = _u.PrintWindow(hwnd, mdc, 2)
    bi = _BMIH()
    bi.biSize = ctypes.sizeof(_BMIH)
    bi.biWidth, bi.biHeight = w, -h
    bi.biPlanes, bi.biBitCount, bi.biCompression = 1, 32, 0
    buf = ctypes.create_string_buffer(w * h * 4)
    _g.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    _g.DeleteObject(bmp)
    _g.DeleteDC(mdc)
    _u.ReleaseDC(hwnd, hdc)
    if not ok:
        return None
    return Image.frombytes("RGBA", (w, h), buf).convert("RGB"), (l, t, r, b)


def virtual_screen():
    return (win32api.GetSystemMetrics(76), win32api.GetSystemMetrics(77),
            win32api.GetSystemMetrics(76) + win32api.GetSystemMetrics(78),
            win32api.GetSystemMetrics(77) + win32api.GetSystemMetrics(79))


# GDI/User 句柄是无符号 32 位：不声明 argtypes/restype 时按 c_int 转，
# 句柄高位为 1 会 OverflowError（2026-10-21 实撞）→ 一次性声明为 c_void_p。
_g, _u = ctypes.windll.gdi32, ctypes.windll.user32
_g.CreateCompatibleDC.restype = ctypes.c_void_p
_g.CreateCompatibleDC.argtypes = (ctypes.c_void_p,)
_g.CreateCompatibleBitmap.restype = ctypes.c_void_p
_g.CreateCompatibleBitmap.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_int)
_g.SelectObject.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
_g.BitBlt.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                      ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_uint)
_g.GetDIBits.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_int,
                         ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint)
_g.DeleteObject.argtypes = (ctypes.c_void_p,)
_g.DeleteDC.argtypes = (ctypes.c_void_p,)
_u.GetWindowDC.restype = ctypes.c_void_p
_u.GetDC.restype = ctypes.c_void_p
_u.PrintWindow.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint)
_u.ReleaseDC.argtypes = (ctypes.c_void_p, ctypes.c_void_p)


def _grab_screen_gdi(l, t, r, b):
    """屏幕区域抓取（GDI BitBlt，纯 ctypes）。PrintWindow 失效时使用。"""
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    w, h = int(r - l), int(b - t)

    hdc_screen = user32.GetDC(0)
    hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
    hbmp = gdi32.CreateCompatibleBitmap(hdc_screen, w, h)
    gdi32.SelectObject(hdc_mem, hbmp)
    gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_screen, int(l), int(t), 0x00CC0020)

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32),
                    ("biHeight", ctypes.c_int32), ("biPlanes", ctypes.c_uint16),
                    ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
                    ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32),
                    ("biYPelsPerMeter", ctypes.c_int32), ("biClrUsed", ctypes.c_uint32),
                    ("biClrImportant", ctypes.c_uint32)]

    bmi = BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.biWidth = w
    bmi.biHeight = -h          # 负值 = 自上而下，省一次翻转
    bmi.biPlanes = 1
    bmi.biBitCount = 32
    bmi.biCompression = 0      # BI_RGB
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bmi), 0)

    gdi32.DeleteObject(hbmp)
    gdi32.DeleteDC(hdc_mem)
    user32.ReleaseDC(0, hdc_screen)

    return Image.frombytes("RGBA", (w, h), buf.raw).convert("RGB"), (int(l), int(t), int(r), int(b))


def grab_screen_fallback(hwnd):
    """PrintWindow 失败时的抓屏方案（GDI BitBlt 抓窗口所在屏幕区域）。"""
    l, t, r, b = win32gui.GetWindowRect(hwnd)
    try:
        mi = win32api.GetMonitorInfo(
            win32api.MonitorFromWindow(hwnd, win32con.MONITOR_DEFAULTTONEAREST))
        wa = mi["Work"]
        l, t = max(l, wa[0]), max(t, wa[1])
        r, b = min(r, wa[2]), min(b, wa[3])
    except Exception:
        pass
    vx0, vy0, vx1, vy1 = virtual_screen()
    l, t = max(l, vx0), max(t, vy0)
    r, b = min(r, vx1), min(b, vy1)
    if r <= l or b <= t:
        l, t, r, b = win32gui.GetWindowRect(hwnd)
    return _grab_screen_gdi(l, t, r, b)


def capture(hwnd):
    """返回 (PIL_Image, (l,t,r,b))，优先 PrintWindow。"""
    res = print_window(hwnd)
    if res:
        pil, rect = res
        return pil, rect
    return grab_screen_fallback(hwnd)


def ocr_pil(pil, ox=0, oy=0, min_score=0.0):
    """OCR 一张图，返回 [(cx, cy, score, text)]（绝对坐标 = 内部坐标 + 偏移）。"""
    out = _ocr_hits(_ocr_winrt_raw(pil), ox, oy)
    return [h for h in out if h[2] >= min_score]


def in_box(hit, box):
    """绝对坐标矩形包含判定（v7：修正了 v6 的相对/绝对混用 bug）。"""
    x0, y0, x1, y1 = box
    return x0 <= hit[0] <= x1 and y0 <= hit[1] <= y1


def card_box(rect):
    """侧栏**底部区域**的绝对坐标矩形（自适应窗口尺寸）。"""
    l, t, r, b = rect
    return (l, max(t, b - card_h(rect)), min(l + sidebar_w(rect), r), b)


def is_card_hit(hit):
    """卡片锚点特征判定：用于从「未知窗口」中反推卡片区实际位置。"""
    t = norm_txt(hit[3])
    return any(k in t for k in KEY_CARD_ANCHOR)


def measure_card_band(hwnd):
    """实测卡片纵带：找卡片锚点后取其 y 邻域。"""
    pil, rect = capture(hwnd)
    if pil is None:
        return None
    hits = ocr_pil(pil, rect[0], rect[1])
    anchors = [h for h in hits if is_card_hit(h)]
    if not anchors:
        return None
    ys = [h[1] for h in anchors]
    return (min(ys) - 120, max(ys) + 90)


def read_card(hwnd, rect=None):
    """读卡片区，返回 (hits_in_card, card_box, full_pil, full_rect)。"""
    pil, rect = capture(hwnd)
    box = card_box(rect)
    x0, y0, x1, y1 = box
    crop = pil.crop((x0 - rect[0], y0 - rect[1], x1 - rect[0], y1 - rect[1]))
    hits = ocr_pil(crop, x0, y0)
    cw, ch = crop.size
    if cw > 40 and ch > 40:
        sx, sy = int(cw * 0.4), int(ch * 0.55)
        strip = crop.crop((sx, sy, cw, ch))
        strip = strip.resize((strip.size[0] * 3, strip.size[1] * 3), Image.LANCZOS)
        hits += ocr_pil(strip, x0 + sx, y0 + sy)
    return hits, box, pil, rect


def judge(hits, tag=""):
    """卡片区三态判定 → ('claim', hit) / ('done', kw) / (None, None)。"""
    hits = sanitize_hits(hits)
    band = card_band(hits)
    if band:
        inb = [h for h in hits if band[0] <= h[1] <= band[1]]
        if len(inb) != len(hits):
            log(f"{tag}[fix] 卡片纵带 {band} 之外的 {len(hits) - len(inb)} 条命中已忽略")
        hits = inb
    claim = best_hit(hits, KEY_CLAIMS, 0.5)
    if claim:
        log(f"{tag}S1 可领取：OCR 命中「{KEY_CLAIM}」({claim[0]},{claim[1]}) s={claim[2]:.2f}")
        return "claim", claim
    done_hit, done_kw = best_hit_any(hits, KEY_DONES, 0.5)
    if done_hit:
        log(f"{tag}S2 已领取：OCR 命中「{done_kw}」({done_hit[0]},{done_hit[1]}) s={done_hit[2]:.2f}")
        return "done", done_kw
    return None, None


def best_hit(hits, keywords, min_score=0.6):
    best = None
    for h in hits:
        t = norm_txt(h[3])
        if any(k in t for k in keywords) and h[2] >= min_score:
            if best is None or h[2] > best[2]:
                best = h
    return best


def best_hit_any(hits, keywords, min_score=0.6):
    for kw in keywords:
        r = best_hit(hits, (kw,), min_score)
        if r:
            return r, kw
    return None, None


def parse_t2(hits, region=None):
    """T2 数值证据：解析「已领 N 天 / 累计领取 N 分」。返回 (days, points)。"""
    if region is not None:
        hits = [h for h in hits if in_box(h, region)]
    rows = {}
    for cx, cy, sc, txt in hits:
        rows.setdefault(round(cy / 20.0), []).append((cx, txt or ""))
    days = pts = None
    for _k, items in rows.items():
        line = "".join(t for _x, t in sorted(items, key=lambda z: z[0])).replace(" ", "")
        m = re.search(r"已领\s*(\d+)\s*天", line)
        if m:
            days = int(m.group(1))
        m = re.search(r"累计领取\s*(\d+)", line)
        if m:
            pts = int(m.group(1))
    return days, pts


def dump(hits, label):
    if not hits:
        log(f"{label} 卡片区无 OCR 命中")
        return
    txt = " | ".join(f"{h[3]}@{h[0]},{h[1]}" for h in hits)
    log(f"{label} 卡片区 OCR: {txt}")


def click(x, y, label=""):
    click_at(int(x), int(y))
    log(f"点击 ({int(x)}, {int(y)}) [{label}]")


def _find_green_bar(pil, rect):
    """在**侧栏底部**找出更新条的绿色实心胶囊，返回其 bbox（绝对坐标）。"""
    l, t, r, b = rect
    x0 = l
    x1 = min(r, l + int((r - l) * 0.30))
    y0 = max(t, b - int((b - t) * 0.14))
    y1 = b
    crop = pil.crop((x0 - l, y0 - t, x1 - l, y1 - t)).convert("RGB")
    w, h = crop.size
    px = crop.load()

    def is_green(pr, pg, pb):
        return pg > 120 and pg - pr > 40 and pg - pb > 40

    row_info = {}  # y -> (min_x, max_x, count)
    for y in range(h):
        xmin, xmax, cnt = w, -1, 0
        for x in range(w):
            if is_green(*px[x, y]):
                cnt += 1
                if x < xmin:
                    xmin = x
                if x > xmax:
                    xmax = x
        if cnt >= 10:  # 至少 10 个绿像素才算"此行有绿"
            row_info[y] = (xmin, xmax, cnt)

    if len(row_info) < 3:
        return None

    sorted_ys = sorted(row_info.keys())
    best_run = []
    cur_run = [sorted_ys[0]]
    for i in range(1, len(sorted_ys)):
        if sorted_ys[i] == sorted_ys[i - 1] + 1:
            cur_run.append(sorted_ys[i])
        else:
            if len(cur_run) > len(best_run):
                best_run = cur_run
            cur_run = [sorted_ys[i]]
    if len(cur_run) > len(best_run):
        best_run = cur_run

    if len(best_run) < 3:   # 至少 3 行连续才算胶囊条
        return None

    gx0 = min(row_info[y][0] for y in best_run) + x0
    gx1 = max(row_info[y][1] for y in best_run) + x0
    gy0 = best_run[0] + y0
    gy1 = best_run[-1] + y0

    if (gx1 - gx0) < 150:
        return None
    return (gx0, gy0, gx1, gy1)


def dismiss_update_bar(hwnd):
    """关闭侧栏底部「新版本就绪 / 更新日志 / 重启升级」更新提示条。"""
    pil, rect = capture(hwnd)
    bar = _find_green_bar(pil, rect)
    if not bar:
        log("[关闭更新条] 侧栏底部未发现绿色更新条")
        return False
    gx0, gy0, gx1, gy1 = bar
    log(f"[关闭更新条] 绿条 bbox=({gx0},{gy0},{gx1},{gy1})")

    tx, ty = gx1 + 42, gy0 - 16
    l, t = rect[0], rect[1]
    ix, iy = tx - l, ty - t
    sample = None
    if 0 <= ix < pil.width and 0 <= iy < pil.height:
        sample = pil.convert("RGB").getpixel((ix, iy))
    if sample is not None:
        r, g, b = sample
        if max(r, g, b) < 200:
            log(f"[关闭更新条] 预测点 ({tx},{ty}) 采样到暗色 {sample}，"
                f"疑似布局漂移 → 不点击，交由用户手动关闭")
            return False
    log(f"[关闭更新条] ✕ 几何定位 → 点 ({tx},{ty})  [采样={sample}]")

    click(tx, ty, "close-update-bar")
    time.sleep(0.6)

    pil2, _ = capture(hwnd)
    gone = _find_green_bar(pil2, rect) is None
    log(f"[关闭更新条] 复核：绿条{'已消失 ✓' if gone else '仍在 ✗'}")
    return True


def find_account_hit(hits, rect):
    """定位侧栏底部「账户行」（用户条目，点它弹出账户菜单）。"""
    l, t, r, b = rect
    x_max = l + sidebar_w(rect)
    H = b - t
    y_min = b - H * 0.09

    anchors = [h for h in hits if is_card_hit(h)]
    card_bottom = max((h[1] for h in anchors), default=None)

    NOISE = ("已使用", "升级", "Buddy应用", "每日可领", "累计领取", "已领",
             "今日已领", "立即领取", "结束", "加油站", "体验Buddy应用", "积分",
             "新版本就绪", "新版本", "重启升级", "更新日志", "就绪", "版本就绪")
    cands = []
    for h in hits:
        if not (l <= h[0] <= x_max and h[1] >= y_min):
            continue
        raw = (h[3] or "").strip()
        if len(raw) < 2:
            continue
        if any(k in raw for k in NOISE):
            continue
        if re.fullmatch(r"[\d\-/:.\s]+", raw) or "\\" in raw or "/" in raw:
            continue
        if card_bottom is not None and h[1] <= card_bottom:
            continue
        cands.append(h)
    if not cands:
        return None
    return max(cands, key=lambda h: h[1])


def _read_all(hwnd):
    """整窗 OCR，返回 (hits, pil, rect)。"""
    pil, rect = capture(hwnd)
    return ocr_pil(pil, rect[0], rect[1]), pil, rect


def sidebar_region(rect):
    """侧栏「功能区」的绝对矩形 —— 账户行/菜单/积分面板都落在这里。"""
    l, t, r, b = rect
    W, H = r - l, b - t
    return (l, t + int(H * 0.30), min(r, l + int(W * 0.42)), b)


def read_sidebar(hwnd):
    """只 OCR 侧栏区域，返回 (hits, pil, rect, region)。比整窗快 3.4x。"""
    pil, rect = capture(hwnd)
    reg = sidebar_region(rect)
    x0, y0, x1, y1 = reg
    crop = pil.crop((x0 - rect[0], y0 - rect[1], x1 - rect[0], y1 - rect[1]))
    return ocr_pil(crop, x0, y0), pil, rect, reg


def read_narrow(hwnd, bottom_y, up, wfrac=0.20):
    """只 OCR「左起 wfrac 宽 × 从 bottom_y 往上 up 像素」的**窄条**。"""
    pil, rect = capture(hwnd)
    l, t, r, b = rect
    x0, x1 = l, min(r, l + int((r - l) * wfrac))
    y0, y1 = max(t, bottom_y - up), min(b, bottom_y + 20)
    crop = pil.crop((x0 - l, y0 - t, x1 - l, y1 - t))
    return ocr_pil(crop, x0, y0), pil, rect


def load_fastpath():
    """读取本机成功坐标缓存。不存在/损坏/schema 不符/**非本机** → None（静默降级）。"""
    try:
        if not os.path.exists(FASTPATH_FILE):
            return None
        with open(FASTPATH_FILE, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict) or d.get("schema") != FASTPATH_SCHEMA:
            log("[fast] 缓存 schema 不符 → 忽略（将在成功后重建）")
            return None
        for k in ("acc", "gas"):
            if not isinstance(d.get(k), dict):
                return None
        m, cur = d.get("machine"), _machine_id()
        if m and cur and m != cur:
            log(f"[fast] 缓存属于其他机器/账户（{m} ≠ {cur}）→ 忽略，按首跑处理")
            return None
        return d
    except Exception as e:
        log(f"[fast] 缓存读取失败（忽略，不影响正常流程）: {e}")
        return None


def _machine_id():
    """本机标识：Windows 账户名 + 计算机名。只用于判断"缓存是不是我这台机器生成的"。"""
    try:
        user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
        comp = os.environ.get("COMPUTERNAME") or ""
        return f"{user}@{comp}" if (user or comp) else ""
    except Exception:
        return ""


def save_fastpath(rect, acc, gas):
    """固化本机实测的成功坐标（相对量，免疫窗口移动/副屏切换）。"""
    l, t, r, b = rect
    prev = load_fastpath() or {}
    d = {
        "schema": FASTPATH_SCHEMA,
        "machine": _machine_id(),          # 机器指纹：防止缓存跨机误用
        "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "win_w": r - l,
        "win_h": b - t,
        "acc": {"dx": int(acc[0] - l), "dy_from_bottom": int(b - acc[1])},
        "gas": {"dx": int(gas[0] - acc[0]), "dy": int(gas[1] - acc[1])},
        "streak": int(prev.get("streak", 0)) + 1,   # 连续成功固化次数
    }
    try:
        with open(FASTPATH_FILE, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        log(f"[fast] 已固化本机成功坐标：账户行=距左{d['acc']['dx']}px/距底{d['acc']['dy_from_bottom']}px，"
            f"加油站=相对位移({d['gas']['dx']},{d['gas']['dy']})，连续成功 {d['streak']} 次")
    except Exception as e:
        log(f"[fast] 缓存写入失败（忽略）: {e}")


def drop_fastpath(reason=""):
    """标记快路径失效。**连续 2 次**失败才真正删除缓存 ——"""
    d = load_fastpath()
    if not d:
        return
    d["fail_streak"] = int(d.get("fail_streak", 0)) + 1
    log(f"[fast] 失效标记：{reason}（fail_streak={d['fail_streak']}）")
    try:
        if d["fail_streak"] >= 2:
            os.remove(FASTPATH_FILE)
            log("[fast] 连续失败 ≥2 → 删除缓存；下次走完整流程，成功后自动重新固化")
            return
        with open(FASTPATH_FILE, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def panel_region(hits, rect):
    """从当前帧反推**积分面板**的实际区域 (x0,y0,x1,y1)，或 None。"""
    l, tp, r, b = rect
    W = r - l
    left_cap = l + min(sidebar_w(rect) + 250, int(W * 0.30))
    anchors = []
    for h in hits:
        if h[0] > left_cap:
            continue
        t = norm_txt(h[3] or "")
        if ("Buddy加油站" in t and ("期" in t or "结束" in t)) \
           or "每日可领" in t or "累计领取" in t:
            anchors.append(h)
    if not anchors:
        return None
    ys = [a[1] for a in anchors]
    y0, y1 = min(ys) - 170, max(ys) + 130     # 上方含「Buddy应用/100」，下方含按钮行
    return (l, max(tp, y0), min(left_cap, r), min(b, y1))


def panel_state(hwnd, preloaded=None):
    """读当前画面，判断 Buddy加油站**面板**状态。"""
    if preloaded is None:
        hits, pil, rect, _ = read_sidebar(hwnd)
    else:
        hits, pil, rect = preloaded
    reg = panel_region(hits, rect)
    if reg is None:
        log("[panel] 未找到面板锚点（Buddy加油站·N期 / 每日可领通用积分 / 累计领取）")
        return None, None
    inside = [h for h in hits if in_box(h, reg)]
    log(f"[panel] 面板区域 {reg}，区域内命中 {len(inside)} 条")
    hit = best_hit(inside, KEY_CLAIMS, 0.5)
    if hit:
        return "claim", hit
    hit, kw = best_hit_any(inside, KEY_DONES, 0.5)
    if hit:
        return "done", hit
    return None, None


def _uia_open_gas(hwnd):
    """UIA 主定位：账户行 → Buddy加油站（真实文本+精确矩形，免疫 OCR 形近字）。

    成功填 _LAST_NAV 并返回 True；UIA 不可用/链路失败返回 False（调用方落回 OCR 逻辑）。
    """
    try:
        import uia_nav
    except ImportError:
        log("[uia] uiautomation 未安装 → 走 OCR")
        return False
    win = uia_nav.ensure_tree()
    if win is None:
        log("[uia] 无障碍树不可用 → 走 OCR")
        return False
    pil, rect = capture(hwnd)
    l, t, r, b = rect
    W, H = r - l, b - t
    x_cap = l + int(W * 0.26)
    press_esc()
    time.sleep(1.0)
    acc = uia_nav.find_retry(("",), types=("MenuItemControl", "ButtonControl"),
                             priority="MenuItemControl",
                             x_max=x_cap, y_min=b - int(H * 0.12), max_w=340, limit=5)
    if not acc:
        log("[uia] 未找到账户行元素")
        return False
    an, acc_el, ax, ay = acc[0]
    how = uia_nav.invoke(acc_el)
    if how is None:
        log("[uia] 账户行所有 pattern 均不可用")
        return False
    log(f"[uia] 账户行「{an}」invoke={how}")
    time.sleep(2.5)
    gas = uia_nav.find_retry(("加油站",), x_max=x_cap, y_max=ay - 10, max_w=340, limit=5)
    if not gas:
        log("[uia] 菜单中未找到「Buddy加油站」元素")
        return False
    gn, gas_el, gx, gy = gas[0]
    how2 = uia_nav.invoke(gas_el)
    if how2 is None:
        log("[uia] 加油站所有 pattern 均不可用")
        return False
    log(f"[uia] 「{gn}」invoke={how2}")
    time.sleep(4.0)
    _LAST_NAV["acc"] = (ax, ay)
    _LAST_NAV["gas"] = (gx, gy)
    return True


def open_gas_panel(hwnd):
    """经「账户行 → 账户菜单 → Buddy加油站」打开积分面板/活动列表。"""
    MENU_ONLY = ("积分余额", "购买积分", "去邀约", "成长计划", "记忆与进化", "退出登录")

    if _uia_open_gas(hwnd):
        hits2, pil2, rect2, _ = read_sidebar(hwnd)
        return hits2, pil2, rect2

    hits, pil, rect, _ = read_sidebar(hwnd)
    menu_open = bool(best_hit(hits, MENU_ONLY, 0.5))

    acc = None
    if not menu_open:
        press_esc()
        time.sleep(1.0)
        hits, pil, rect, _ = read_sidebar(hwnd)
        acc = find_account_hit(hits, rect)
        if not acc:
            log("[menu] 未识别到侧栏底部账户行 → 放弃菜单路径")
            return None
        log(f"[menu] 点击账户行 ({acc[0]},{acc[1]}) 「{acc[3]}」")
        # v8.2:账户行靠近窗口底边，OCR 给的 y 常落在行底/边界上导致点空。
        # 先点上移 8px 的位置，并在菜单未弹出时换一次落点重试。
        for attempt, dy in enumerate((-8, -20)):
            if attempt:
                press_esc()
                time.sleep(0.8)
            click(acc[0], acc[1] + dy, f"account#{attempt + 1}")
            time.sleep(2.6)
            hits, pil, rect, _ = read_sidebar(hwnd)
            if best_hit(hits, MENU_ONLY, 0.5):
                acc = (acc[0], acc[1] + dy)
                break
        else:
            log("[menu] 点击后仍未出现账户菜单（两次落点均未命中账户行）")
            return None
    else:
        log("[menu] 账户菜单已是展开态，直接使用")
        acc = find_account_hit(hits, rect)

    cands = [h for h in hits if ("Buddy加油站" in norm_txt(h[3] or ""))
             or ("加油站" in norm_txt(h[3] or ""))]
    cands = [h for h in cands if "期" not in (h[3] or "") and "结束" not in (h[3] or "")]
    if not cands:
        log("[menu] 账户菜单中未找到「Buddy加油站」入口")
        return None
    gas = min(cands, key=lambda h: h[1])
    log(f"[menu] 点击「Buddy加油站」({gas[0]},{gas[1]})")
    click(gas[0], gas[1], "gas-entry")
    time.sleep(4.0)

    if acc is not None:
        _LAST_NAV["acc"] = (acc[0], acc[1])
        _LAST_NAV["gas"] = (gas[0], gas[1])

    hits2, pil2, rect2, _ = read_sidebar(hwnd)
    return hits2, pil2, rect2


def read_for_list(hwnd):
    """列表弹窗 OCR：**只读侧栏区域**。"""
    hits, pil, rect, _ = read_sidebar(hwnd)
    return hits, pil, rect


def enter_claim_panel(hwnd, opened, max_list_scrolls=5):
    """opened = open_gas_panel 的返回值（已点完「Buddy加油站」）。"""
    hits, pil, rect = opened

    if panel_region(hits, rect) is not None:
        log("[list] 直接处在积分面板（无列表层）→ 跳过列表导航")
        return opened

    l, t, r, b = rect
    move_to(l + int(sidebar_w(rect) * 0.5), t + int((b - t) * 0.5), duration=0.1)

    def find_in_list():
        h, p, rc = read_for_list(hwnd)
        btn = best_hit(h, KEY_CLAIMS, 0.5)
        if btn:
            return "claim_btn", btn, h, p, rc
        done_hit, _kw = best_hit_any(h, KEY_LIST_DONES, 0.5)
        if done_hit:
            return "done", done_hit, h, p, rc
        entry = best_hit(h, KEY_LIST_CLAIM, 0.5)
        if entry:
            return "claim", entry, h, p, rc
        return None, None, h, p, rc

    for attempt in range(1, max_list_scrolls + 2):
        state, hit, h, p, rc = find_in_list()
        if state == "claim_btn":
            log(f"[list] 领取按钮已在视口「{hit[3]}」({hit[0]},{hit[1]}) → 交给面板判定")
            return h, p, rc
        if state == "claim":
            log(f"[list] 命中「领取积分」({hit[0]},{hit[1]}) s={hit[2]:.2f} → 点击进入面板")
            click(hit[0], hit[1], "enter-claim")
            time.sleep(3.5)
            h2, p2, rc2, _ = read_sidebar(hwnd)
            if panel_region(h2, rc2) is not None:
                log("[list] 面板已打开 → 进入领取判定")
                return h2, p2, rc2
            time.sleep(2.0)
            h3, p3, rc3, _ = read_sidebar(hwnd)
            if panel_region(h3, rc3) is not None:
                return h3, p3, rc3
            done_hit, _kw = best_hit_any(h3, LIST_DONE_MARKERS + KEY_DONES, 0.5)
            if done_hit:
                log(f"[list] 点击「领取积分」后侧栏命中「{_kw}」→ 视为已领取")
                return "ALREADY_DONE"
            log("[list] 点击「领取积分」后面板未出现，继续在列表内查找/滚动")
        elif state == "done":
            log("[list] 列表内已是「今日已领/已领取」状态 → 今日已领")
            return "ALREADY_DONE"
        log(f"[list] 第 {attempt} 次在列表视图未定位到领取项，向下滚动")
        scroll(-1)
        time.sleep(1.3)

    log("[list] 多次滚动仍未在列表内找到「领取积分」→ 列表导航失败")
    return None


def close_gas_panel(hwnd):
    """Esc 收起积分面板，恢复主界面（幂等，供失败重试前复位用）。"""
    try:
        press_esc()
        time.sleep(0.8)
    except Exception:
        pass


def lock_card1():
    """UIA Invoke 第 1 个轮播点，锁定「Buddy加油站」卡（面板是自动轮播的活动卡弹窗）。

    「立即领取/今日已领」只存在于第 1 张卡；打开面板到判定之间、以及每次点击后，
    轮播都可能已转走 —— 不锁卡就把「已转走」误读成 UNKNOWN/S3（2026-12-02 实测）。
    原理同 uia_claim_path.switch_card1；UIA 不可用时返回 False，调用方按原逻辑继续。
    """
    try:
        import uia_nav
    except ImportError:
        return False
    try:
        win = uia_nav.ensure_tree()
    except Exception:
        return False
    if win is None:
        return False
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
    how = uia_nav.invoke(cands[0][1])
    log(f"[lock] 轮播点 invoke={how} → 已锁回第 1 张卡")
    time.sleep(1.4)
    return how is not None


def claim_on_panel(hwnd, opened, max_clicks=2):
    """假定积分面板**已打开**（opened = (hits, pil, rect)）→ 判 S1/S2 → 点「立即领取」→ 强校验。"""
    # 面板自动轮播：打开→判定之间可能已转走，先锁回第 1 张卡再取最新画面
    lock_card1()
    fresh = read_sidebar(hwnd)
    if fresh and fresh[0]:
        hits, pil, rect = fresh[0], fresh[1], fresh[2]
    else:
        hits, pil, rect = opened
    pil.save(PRE_RESULT)
    log(f"点击前快照(面板): {PRE_RESULT}")
    dump(hits, "[panel-pre]")
    reg0 = panel_region(hits, rect)
    if reg0 is None:
        log("[panel] 未找到面板锚点 → S3（面板未正常打开）")
        return None
    inside = [h for h in hits if in_box(h, reg0)]
    hit_claim = best_hit(inside, KEY_CLAIMS, 0.5)
    hit_done, _kw = best_hit_any(inside, KEY_DONES, 0.5)
    d0, p0 = parse_t2(hits, reg0)
    log(f"[panel-pre] T2 基线: 已领={d0}天 累计={p0}分  "
        f"按钮={'claim' if hit_claim else ('done' if hit_done else 'none')}")

    if hit_done and not hit_claim:
        pil.save(OUTPUT_RESULT)
        log("[panel] 面板显示「已领」且无可点按钮 → S2")
        log("CLAIM_ACTION=ALREADY_CLAIMED")
        log("CLAIM_STATUS=ALREADY_DONE")
        return "ALREADY_DONE"
    if not hit_claim:
        log("[panel] 面板内既无「立即领取」也无已领字样 → S3（面板未正常打开）")
        return None

    data = hit_claim           # 首次直接用刚读到的坐标，省一次 OCR
    for i in range(1, max_clicks + 1):
        if i > 1:
            act_i, data_i = panel_state(hwnd)
            if act_i == "done":
                pil.save(OUTPUT_RESULT)
                log("[panel] 点击前已是「今日已领」→ S2")
                log("CLAIM_ACTION=ALREADY_CLAIMED")
                log("CLAIM_STATUS=ALREADY_DONE")
                return "ALREADY_DONE"
            if act_i != "claim" or not data_i:
                log(f"[panel] 第 {i} 次点击前未能在面板区内定位「立即领取」→ 放弃")
                break
            data = data_i
        cx, cy, sc = data[0], data[1], data[2]
        log(f"CLAIM_ACTION=CLICKED (面板第 {i} 次) @({cx},{cy}) s={sc:.2f}")
        click(cx, cy, KEY_CLAIM)
        time.sleep(3.0)
        lock_card1()               # 点击后轮播可能已转走，锁回第 1 张卡再读
        hits2, pil2, rect2, _ = read_sidebar(hwnd)
        dump(hits2, f"[panel-post{i}]")
        act2, data2 = panel_state(hwnd, preloaded=(hits2, pil2, rect2))
        d1, p1 = parse_t2(hits2, panel_region(hits2, rect2))
        log(f"[panel-post{i}] T2: 已领={d1}天 累计={p1}分")

        # 文本证据（T1）读不到时，用数值增量兜底：+1 天或 +100 分即领取成功
        t2_hit = ((d0 is not None and d1 is not None and d1 == d0 + 1) or
                  (p0 is not None and p1 is not None and p1 == p0 + 100))
        if act2 == "done" or t2_hit:
            pil2.save(OUTPUT_RESULT)
            if act2 == "done":
                log("T1 证据(面板)：立即领取 → 今日已领，按钮消失")
            else:
                log("T2 证据(面板)：文本不可读，数值增量达标 → 判领取成功")
            if d0 is not None and d1 is not None and d1 == d0 + 1:
                log(f"T2 证据：已领 {d0} → {d1} 天 (+1)")
            if p0 is not None and p1 is not None and p1 == p0 + 100:
                log(f"T2 证据：累计 {p0} → {p1} 分 (+100)")
            log("CLAIM_STATUS=SUCCESS")
            return "SUCCESS"

        if act2 is None:
            _l2, _t2, _r2, _b2 = rect2
            cap2 = _l2 + min(sidebar_w(rect2) + 250, int((_r2 - _l2) * 0.30))
            left2 = [h for h in hits2 if h[0] <= cap2]
            post_btn = best_hit(left2, KEY_CLAIMS, 0.5)
            post_card = any(("每日可领" in norm_txt(h[3])) or ("累计领取" in norm_txt(h[3]))
                            for h in left2)
            popup_alive = any(k in norm_txt(h[3]) for h in left2
                              for k in ("积分包", "做任务", "连登"))
            if not post_btn and not post_card and popup_alive:
                pil2.save(OUTPUT_RESULT)
                log("T1 证据(面板/v8.1)：立即领取 → 点击后领取卡片整体消失"
                    "（弹窗仍开、其他卡片可见）")
                log("CLAIM_STATUS=SUCCESS")
                return "SUCCESS"
            log(f"[WARN] 面板第 {i} 次点击后左列状态 btn={bool(post_btn)} "
                f"card={post_card} popup={popup_alive} → 重试")
            time.sleep(2.0)
            continue
        if act2 == "claim":
            log(f"[WARN] 面板第 {i} 次点击后仍是 S1 → 判为假成功，重试")
            time.sleep(2.0)
            continue
        log(f"[WARN] 面板第 {i} 次点击后面板区无有效读数，重试")
        time.sleep(2.0)
    return None


def try_claim_via_panel(hwnd, max_clicks=2):
    """面板路径领取（完整流程）：账户菜单 → Buddy加油站 → (v8.1 列表层) → 点「立即领取」→ 强校验。"""
    opened = open_gas_panel(hwnd)
    if not opened:
        return None
    entered = enter_claim_panel(hwnd, opened, max_list_scrolls=5)
    if entered == "ALREADY_DONE":
        log("[panel] 列表层已判定今日已领 → S2")
        return "ALREADY_DONE"
    if not entered:
        return None
    return claim_on_panel(hwnd, entered, max_clicks)


def fast_claim(hwnd, rect, cache):
    """快路径：按**缓存的坐标**直接走 账户行 → Buddy加油站，全程用区域 OCR 校验。"""
    l, t, r, b = rect
    acc = (l + cache["acc"]["dx"], b - cache["acc"]["dy_from_bottom"])
    gas = (acc[0] + cache["gas"]["dx"], acc[1] + cache["gas"]["dy"])
    MENU_ONLY = ("积分余额", "购买积分", "去邀约", "成长计划", "记忆与进化", "退出登录")

    dw = abs((r - l) - int(cache.get("win_w") or (r - l)))
    dh = abs((b - t) - int(cache.get("win_h") or (b - t)))
    if dw > 80 or dh > 80:
        log(f"[fast] 窗口尺寸差异过大（Δ{dw}x{dh}px）→ 本次不用缓存")
        return None

    move_to(l + int((r - l) * 0.55), t + int((b - t) * 0.5), duration=0.15)
    try:
        press_esc()
    except Exception:
        pass
    time.sleep(0.8)

    log(f"[fast] 复用缓存坐标：账户行 ({acc[0]},{acc[1]})")
    click(acc[0], acc[1], "account(fast)")
    time.sleep(2.2)

    hits, pil, rect2 = read_narrow(hwnd, acc[1], up=int((b - t) * 0.55))
    if not best_hit(hits, MENU_ONLY, 0.5):
        drop_fastpath("点账户行后菜单未弹出（坐标可能已失效）")
        return None
    log("[fast] ✓ 账户菜单已弹出")

    log(f"[fast] 复用缓存坐标：「Buddy加油站」({gas[0]},{gas[1]})")
    click(gas[0], gas[1], "gas-entry(fast)")
    time.sleep(3.2)

    hits2, pil2, rect3 = read_narrow(hwnd, acc[1], up=int((b - t) * 0.22))
    entered = enter_claim_panel(hwnd, (hits2, pil2, rect3), max_list_scrolls=5)
    if entered == "ALREADY_DONE":
        res = "ALREADY_DONE"
    elif not entered:
        drop_fastpath("点加油站后未进入积分面板/列表")
        return None
    else:
        log("[fast] ✓ 积分面板已打开，进入与完整流程相同的判定")
        res = claim_on_panel(hwnd, entered, max_clicks=2)
    if res is None:
        drop_fastpath("面板已开但判定为 S3")
    return res


def try_claim(hwnd, max_clicks=3):
    """命中 S1 → 点击 → 强校验。返回 'SUCCESS' / 'ALREADY_DONE' / None(S3)。"""
    hits, box, pil, rect = read_card(hwnd)
    pil.save(PRE_RESULT)
    log(f"点击前快照: {PRE_RESULT} ({pil.size[0]}x{pil.size[1]})")
    dump(hits, "[pre]")
    act, data = judge(hits, "[pre]")
    if act == "done":
        pil.save(OUTPUT_RESULT)
        log(f"终态截图: {OUTPUT_RESULT}")
        log("CLAIM_ACTION=ALREADY_CLAIMED")
        log("CLAIM_STATUS=ALREADY_DONE")
        return "ALREADY_DONE"
    if act != "claim":
        log("[S3] 卡片区既无「立即领取」也无「今日已领」→ 导航失败，换路径")
        return None

    d0, p0 = parse_t2(hits)
    log(f"[pre ] T2 基线: 已领={d0}天 累计={p0}分")

    for i in range(1, max_clicks + 1):
        cx, cy, sc, _ = data
        log(f"CLAIM_ACTION=CLICKED (第 {i} 次)")
        click(cx, cy, KEY_CLAIM)
        time.sleep(3.0)
        hits2, box2, pil2, rect2 = read_card(hwnd)
        dump(hits2, f"[post{i}]")
        act2, data2 = judge(hits2, f"[post{i}]")
        d1, p1 = parse_t2(hits2)
        log(f"[post{i}] T2: 已领={d1}天 累计={p1}分")

        if act2 == "done":
            pil2.save(OUTPUT_RESULT)
            log(f"校验截图: {OUTPUT_RESULT}")
            log("T1 证据：立即领取 → 今日已领，按钮消失")
            if d0 is not None and d1 is not None and d1 == d0 + 1:
                log(f"T2 证据：已领 {d0} → {d1} 天 (+1)")
            if p0 is not None and p1 is not None and p1 == p0 + 100:
                log(f"T2 证据：累计 {p0} → {p1} 分 (+100)")
            log("CLAIM_STATUS=SUCCESS")
            return "SUCCESS"
        if act2 == "claim":
            log(f"[WARN] 第 {i} 次点击后仍是 S1 → 判为假成功，重试")
            data = data2
            time.sleep(2.0)
            continue
        pil2.save(OUTPUT_RESULT)
        log(f"[WARN] 点击后卡片区既无按钮也无已领字样（第 {i} 次）")
        time.sleep(2.5)
        hits3, box3, pil3, _ = read_card(hwnd)
        act3, data3 = judge(hits3, f"[recheck{i}]")
        if act3 == "done":
            pil3.save(OUTPUT_RESULT)
            log("T1 证据（复检）：今日已领")
            log("CLAIM_STATUS=SUCCESS")
            return "SUCCESS"
        if act3 == "claim":
            data = data3
            continue
    return None


def reset_ui_state(hwnd, tries=2):
    """把客户端 UI 复位到「主界面、无任何弹层」的干净状态。"""
    OVERLAY_MARKERS = ("积分余额", "购买积分", "累计领取", "体验Buddy应用")
    safe_x = safe_y = None
    try:
        _, _r = capture(hwnd)          # rect = (l,t,r,b)，不依赖前台
        l, t, r, b = _r
        safe_x = l + int((r - l) * 0.55)
        safe_y = t + int((b - t) * 0.5)
        move_to(safe_x, safe_y, duration=0.15)
        time.sleep(0.4)
    except Exception:
        pass
    for i in range(tries):
        try:
            hits, pil, rect, _reg = read_sidebar(hwnd)
        except Exception as e:
            log(f"[reset] 读取失败: {e}")
            return False
        if not best_hit(hits, OVERLAY_MARKERS, 0.5):
            log(f"[reset] UI 已干净（第 {i} 次检查）")
            return True
        log(f"[reset] 检测到残留浮层 → 移开鼠标 + Esc（第 {i+1}/{tries} 次）")
        if safe_x is not None:
            try:
                move_to(safe_x, safe_y, duration=0.15)
            except Exception:
                pass
        press_esc()
        time.sleep(1.2)
    log("[reset] 仍有浮层标记，继续（路径 1 会自行打开面板，无影响）")
    return False


def main():
    log("=" * 60)
    log("WorkBuddy 每日积分 - GUI 自动化 v8.1 (Windows系统OCR + 快路径缓存 + 区域OCR + 账户菜单主路径 + v8.1 活动列表层适配)")
    log(f"DPI 模式: {DPI_MODE}")
    _ocr_check_env()

    wins = find_window()
    if not wins:
        log("[FAIL] 未找到 WorkBuddy 桌面客户端窗口（已排除浏览器）")
        return False, "NO_WINDOW"
    hwnd, title = wins[0]
    log(f"窗口: {title}  hwnd={hwnd}")

    # 锁屏前置检查：锁屏时点击进不了应用，继续跑只会白重启 renderer，必须立刻停。
    if session_locked():
        log("[FAIL] 检测到会话处于锁屏状态（前台窗口为 Windows Default Lock Screen）。")
        log("       锁屏下 SendInput 点击无法送达 WorkBuddy，PrintWindow 却仍能取到画面，")
        log("       表现为「OCR 正常但永远点不动」。请解锁后重跑，或把定时任务调到")
        log("       用户在场时段（如09:05）。")
        return False, "SESSION_LOCKED"

    if not input_injectable():
        # 2026-10-23 实测：输入注入确实不可用，但 Chromium 的 UIA 无障碍树**可用**
        # （账户行/菜单项/卡内按钮都能 Invoke），因此不必在此直接放弃 —— 改走 UIA 通道。
        log("[FAIL] 当前进程运行在非交互桌面，无法注入键鼠输入（SendInput 送不到任何应用）。")
        log("       但 UIA 无障碍通道仍可用，改走路径 U（Invoke，不依赖坐标点击）。")
        try:
            import uia_claim_path
            ok_u, st_u = uia_claim_path.claim_via_uia(hwnd)
        except Exception as e:
            log(f"[路径U] 异常: {type(e).__name__}: {e}")
            ok_u, st_u = False, "UNKNOWN"
        if ok_u:
            log(f"RESULT={st_u}")
            return True, st_u
        log(f"[FAIL] UIA 通道亦未达成（{st_u}）")
        log("       处置：改由用户在已解锁的交互会话中手动执行本脚本。")
        return False, "NO_INPUT_DESKTOP"

    fg = activate(hwnd)
    log(f"置前: {'成功' if fg else '失败（PrintWindow 不依赖前台，继续）'}")
    time.sleep(0.6)

    cache = load_fastpath()
    if cache:
        log(f"[路径0] 发现本机成功坐标缓存（连续成功 {cache.get('streak', '?')} 次，"
            f"固化于 {cache.get('saved_at', '?')}）→ 尝试快路径")
        _r0 = capture(hwnd)[1]
        res = fast_claim(hwnd, _r0, cache)
        if res:
            log(f"[路径0] 快路径命中：{res}")
            return True, res
        log("[路径0] 快路径不可用 → 尝试关闭更新条后回退完整流程")
        dismiss_update_bar(hwnd)
        time.sleep(0.5)
    else:
        log("[路径0] 无快路径缓存（本机首跑，或缓存已失效）→ 走完整流程")

    reset_ui_state(hwnd)

    hwnd2, revived = ensure_live_ui(hwnd)
    if revived and hwnd2 and hwnd2 != hwnd:
        hwnd = hwnd2
        log(f"[路径0.5] 自愈成功，切换新窗口 hwnd={hwnd}")
        activate(hwnd)
        time.sleep(1.2)
        reset_ui_state(hwnd)

    pil, rect = capture(hwnd)
    log(f"窗口矩形: {rect}  抓取 {pil.size[0]}x{pil.size[1]}")
    log(f"自适应几何: 侧栏宽≈{sidebar_w(rect)}  卡片区高≈{card_h(rect)}")


    dismiss_update_bar(hwnd)
    time.sleep(0.5)
    log("[路径1] 主路径：账户菜单 → Buddy加油站 完整面板")
    res = try_claim_via_panel(hwnd, max_clicks=2)
    if res:
        if _LAST_NAV.get("acc") and _LAST_NAV.get("gas"):
            save_fastpath(rect, _LAST_NAV["acc"], _LAST_NAV["gas"])
        return True, res
    close_gas_panel(hwnd)

    res = try_claim(hwnd)
    if res:
        return True, res


    pil, rect = capture(hwnd)
    pil.save(GROWTH_SHOT)
    allhits = ocr_pil(pil, rect[0], rect[1])
    hits_txt = " | ".join(h[3] for h in allhits)
    log(f"[路径3] 整屏 OCR ({len(allhits)}): {hits_txt}")
    allhits = sanitize_hits(allhits)
    claim = best_hit(allhits, KEY_CLAIMS, 0.6)
    band = card_band(allhits)
    if claim and band and not (band[0] <= claim[1] <= band[1]):
        c2 = best_hit([h for h in allhits if band[0] <= h[1] <= band[1]], KEY_CLAIMS, 0.6)
        if c2:
            log(f"[路径3][fix] 忽略卡片带外候选 ({claim[0]},{claim[1]})，改用卡片内 ({c2[0]},{c2[1]})")
            claim = c2
    if claim:
        log(f"[路径3] 整屏命中「{KEY_CLAIM}」({claim[0]},{claim[1]}) → 点击")
        pil.save(PRE_RESULT)
        click(claim[0], claim[1], KEY_CLAIM)
        time.sleep(3.5)
        res = try_claim(hwnd, max_clicks=2)
        if res:
            return True, res

    log("[FAIL] 全部路径均未获得 T1/T2 领取证据 → UNKNOWN（agent 未搞定，不得结案）")
    pil.save(OUTPUT_RESULT)
    log("CLAIM_STATUS=UNKNOWN")
    return False, "UNKNOWN"


if __name__ == "__main__":
    try:
        ok, status = main()
    except Exception:
        import traceback
        traceback.print_exc()
        ok, status = False, "EXCEPTION"
    log(f"RESULT={status}")
    sys.exit(0 if ok else 1)
