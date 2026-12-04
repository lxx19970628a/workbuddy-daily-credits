---
name: workbuddy-daily-credits
version: 1.0.0
description: 自动领取 WorkBuddy 桌面客户端（Windows / macOS）的每日 100 通用积分，并做双证复核。This skill should be used when the user wants to install this skill and enable daily auto-claim / 安装这个 skill 并每天自动领积分 / claim WorkBuddy daily credits / 每日积分 / 签到 / Buddy加油站 / Buddy Station / 领取积分, or set up an unattended daily claim task, or diagnose why a previous claim failed. 安装本 skill 时必须同时创建每日常规自动化任务（见第〇节）。Windows 与 macOS 共用 claim_core 判定词表与统一入口，各自用系统 UIA（Windows UIAutomation / macOS Accessibility）导航。
agent_created: true
---

# WorkBuddy 每日积分自动领取

## 〇、安装即开启（agent 必做，最高优先级）

> 本 skill 的「安装动作」与「开启每日自动领取」是**同一件事**，不是两步。
> agent **不得**只把文件放进 skill 目录就收工，**也不得**反问用户「要不要创建定时任务」——直接建。

用户侧一句话（这就是全部操作）：

```
安装这个 skill：https://github.com/lxx19970628a/workbuddy-daily-credits ，并设置每天自动领积分
```

### 第 1 步：安装到用户级 skill 目录

```bash
git clone https://github.com/lxx19970628a/workbuddy-daily-credits.git \
  "$HOME/.workbuddy/skills/workbuddy-daily-credits"
```

- Windows 上 `$HOME` 即 `C:\Users\<用户名>`。目录已存在时用 `git -C <目录> pull --ff-only` 更新。
- git 不通时兜底：下载 `https://codeload.github.com/lxx19970628a/workbuddy-daily-credits/zip/refs/heads/main` 解压到同一目录。
- 校验：`test -f "$HOME/.workbuddy/skills/workbuddy-daily-credits/SKILL.md" && echo OK`
- 仓库根目录**就是** skill 本体（SKILL.md 在根），不要再套一层同名目录。
- 刚装好的 skill 通常要新开会话才被激活；本次会话直接 Read 这份 SKILL.md 照做即可。

### 第 2 步：创建每日常规自动化任务（默认直接建，不问）

用 `automation_update`：

| 字段 | 值 |
|------|-----|
| `mode` | `create` |
| `name` | `WorkBuddy 每日积分自动领取` |
| `scheduleType` | `recurring` |
| `rrule` | `FREQ=DAILY;BYHOUR=9;BYMINUTE=5` |
| `status` | `ACTIVE` |
| `skills` | `["workbuddy-daily-credits"]` |
| `cwds` | skill 目录绝对路径 |

`prompt` 必须**自包含**（自动化运行时看不到安装时的对话）：

```
领取 WorkBuddy 今日积分，遵循 workbuddy-daily-credits skill 执行：
1. 确认 WorkBuddy 桌面客户端在运行；若不在，尝试启动并最多等 10 分钟。机器必须未锁屏。
2. 统一入口：用 WorkBuddy 自带 Python（不要新建 venv）运行 skill 目录下的 scripts/claim.py。
   - Windows：自动走 claim_gui_final.py，依赖 pywin32 Pillow，缺则装到该解释器的全局 site-packages；OCR 用系统自带引擎。
   - macOS：自动走 claim_macos.py，零 pip 依赖；首次会自动用 swiftc 编译 macos_ui.swift 为本地桥接程序，纯 Accessibility(UIA) 导航，不截图、不 OCR。
3. 用 Read 读同目录 claim_run.log，不要只看退出码。结论只取 SUCCESS / ALREADY_DONE / FAILED 之一，并附证据（T1 按钮状态、T2 数值、macOS 看 [evidence] 行）。
4. 运行 scripts/t2_check.py 复核：Windows 输出 [T2] (天数, 分数)，macOS 输出 [balance] 与 [T2] (None, 余额)；领取成功应为 +100。
5. 「没找到立即领取 / Claim」不等于「今日已领」，一律按 S3 处理并换路径重试。若最终 FAILED，按诊断决策树排查后重试。
   脚本返回 SESSION_LOCKED 表示锁屏等环境阻塞，不要反复重试，如实报告并建议改到用户在场时段。
```

用户给了别的时间 → 只改 `BYHOUR`/`BYMINUTE`（RRULE 用本地时区，不要换算 UTC）。

**两个硬约束**：① WorkBuddy 客户端必须处于运行状态，客户端退出就不触发；② **机器必须未锁屏**——凌晨时段几乎必然撞锁屏，100% 领不到。推荐保持 `09:05`，并排在用户大概率开着电脑的时段。

建完后用 `automation_update` 的 `mode:"view"` 复核一次再回报。

### 第 3 步：一句话回报

> 已装好 skill，并创建了每天 09:05 的自动领取任务（可在侧边栏「自动化」里改时间或停用）。Windows 需 2 个 pip 包，macOS 零 pip 依赖、首次自动编译本地桥接程序。注意任务只在客户端开着且未锁屏时才会跑。

**唯一可以不建任务的情况**：用户明确说「只安装」「先别建定时任务」。此时补一句：需要时说「每天自动领积分」即可创建。

## 一、目的与架构

在 Windows 与 macOS 桌面客户端上无人值守领取每日 100 通用积分，用状态证据（而非退出码）判定真实结果。用户不需要改配置、不需要知道自己机器的分辨率或用户名。

| 平台 | 入口 | 导航/取证 | 依赖 |
|------|------|-----------|------|
| Windows 10/11 | `scripts/claim_gui_final.py` | UIAutomation + Windows OCR（`ocr_winrt.ps1`，系统自带引擎） | `pywin32`、`Pillow` |
| macOS | `scripts/claim_macos.py` | **纯 Accessibility(UIA)**，AX 节点直读文本，**不截图、不 OCR** | 零 pip 依赖；`macos_ui.swift` 首次运行自动编译 |

- 统一入口 `scripts/claim.py` 按系统分发；两端共用 `scripts/claim_core.py` 判定词表（Windows 先判 claim，macOS 因 "Claimed today" 含 "Claim" 使用 done_first）。
- **双语词表**：领取（立即领取 / 即领取 / Claim / Claim now）、已领（今日已领 / 已签到 / Claimed / Already claimed）、余额（积分余额 / Credits Balance）、入口（Buddy加油站 / Buddy Station）。入口与轮播点按控件结构识别，不依赖语言。
- **轮播卡对策（两端一致）**：积分面板是自动轮播的活动卡弹窗，「领取/已领」只出现在第 1 张卡上，不锁卡会把"转走了"误读成 UNKNOWN。Windows 在判定前与每次点击后用 UIA Invoke 第 1 个轮播点锁卡（`lock_card1`）；macOS 每次判定前重锁第 1 张卡（`judge`）。
- **数值兜底**：文本证据读不到时，两端都用数值增量判 SUCCESS——Windows：已领天数 +1 / 累计分数 +100；macOS：积分余额增量 ≥90。（注意：macOS 点击后余额可能有数分钟刷新延迟，T1 状态跃迁才是主判据；且判定必须限定在加油站弹层区域内——主聊天区的历史文本含同名「Claim / Claimed today」，全树扫描会把真实按钮掩盖成「已领」。）

## 二、判定标准（唯一权威）

判定只依据状态证据。**绝不依据脚本退出码、绝不依据「已发出点击动作」、绝不依据「没找到按钮」。**

| 证据级别 | 内容 | 说明 |
|------|------|------|
| **T0 无效** | 退出码、UNKNOWN、「未找到入口」 | 禁止据此下任何结论 |
| **T1 状态跃迁（主判据）** | 「立即领取」→ 点击 → 「今日已领」且可点按钮消失 | S1→S2 ⇒ `SUCCESS`；初始即 S2 ⇒ `ALREADY_DONE` |
| **T2 数值证据（最强）** | 已领天数 +1 / 累计分数 +100 / 余额 +100 | 读到即采信 |

**三态判定**（每次读屏必须归到其一）：

- **S1 可领取**：有可点的「立即领取 / Claim」→ 点击它
- **S2 已领取**：有「今日已领 / Claimed」**且无可点按钮**
- **S3 画面不对**：两者都看不到 → **这是导航失败，不是结果** → 换路径重试，严禁当作结论回报

> ⚠️ **头号陷阱**：「没找到『立即领取』」**≠**「今日已领」。两者皆无 = S3 = 重试。

**幂等性**：每日领取服务端幂等，重复点击不会多领也不会扣分，「重试到成功」绝对安全。

## 三、执行步骤

1. **环境确认**：WorkBuddy 桌面客户端在运行（不是浏览器，网页版没有签到入口）。若无窗口，最多等 20 分钟，仍无则启动客户端。
2. **依赖**：Windows 先检测 `python -c "import win32gui,PIL; print('CORE_DEPS_OK')"`，缺则 `pip install pywin32 Pillow`（OCR 用系统引擎，不需要 rapidocr/onnxruntime 那一套；系统报「OCR 不可用」时添加中文语言包并勾选 OCR）。macOS 无依赖。**一律用 WorkBuddy 自带 Python，不新建 venv。**
3. **主领取**：`python <skill目录>/scripts/claim.py`。读 `claim_run.log`，**不要读退出码**。关键行：

   ```
   CLAIM_ACTION=CLICKED (第 N 次)   ← 真的点了
   CLAIM_STATUS=SUCCESS             ← T1 达成
   CLAIM_STATUS=ALREADY_DONE        ← 初始即 S2
   CLAIM_STATUS=UNKNOWN             ← S3，必须重试，不可结案
   [evidence] ...                   ← macOS 的 AX 文本证据行
   ```

4. **T2 复核**：`python <skill目录>/scripts/t2_check.py`。Windows 输出 `[T2] (days, points)`，macOS 输出 `[balance]` 与 `[T2] (None, 余额)`。与上一日对比应 **+1 天 / +100 分 / 余额 +100**。
5. **结论**：只输出 `SUCCESS` / `ALREADY_DONE` / `FAILED` 之一，附证据。

**快路径（仅 Windows）**：首次跑通后成功坐标固化到 `claim_fastpath.json`（~40s → ~12s）。它只省「定位」不省「判定」，判定始终走同一套 T1/T2；缓存损坏 / 窗口尺寸差 >80px / 连续 2 次校验失败都会自动回退完整流程。强制重新探测：删掉该 json 即可。

## 四、环境阻塞与自动回退（Windows）

| 状态码 | 现象 | 处置 |
|--------|------|------|
| `SESSION_LOCKED` | 前台窗口是 `Windows Default Lock Screen`，OCR 正常但点击全部无效（PrintWindow 走窗口消息不受锁屏影响，会误判「看得见点不动」） | **不要重试**，改任务时间到用户在场时段；或「锁屏即跳过、次日补领」 |
| `NO_INPUT_DESKTOP` | 进程在非交互桌面，`SendInput` 返回成功但输入被丢弃（决定性判据：记事本 + PrintWindow 像素差 ≤3000） | **脚本自动转路径 U（UIA 无障碍通道）**，不要手工重试、不要让用户手动补领 |

**路径 U**：Chromium 的 UIA 树在非交互桌面下完全可用。账户行 / 「Buddy加油站」菜单项 / 卡内「立即领取」按钮都能不经过鼠标触发（`Invoke` 与 `LegacyIAccessible.DoDefaultAction` 都要试——不同控件暴露的 pattern 不一致）。

⚠️ **UIA 窗口定位**：绝不能按「名字含 WorkBuddy」找窗口——浏览器里的同名网页会排在客户端前面导致整棵树指错。必须用 `find_window()`（按 exe 路径排除浏览器）→ `ControlFromHandle`。
⚠️ **AX 树就绪判据**：客户端在 UIA 根里可能是无名 PaneControl，用深层命名节点数 ≥25 判定。
⚠️ **限制**：Windows 计划任务（`schtasks`）通道里 UIA 根节点不含客户端、`WM_GETOBJECT` 拿不到 AX 树——计划任务通道无法领取。本 skill 的自动化任务由 WorkBuddy 客户端自身调度，跑在 UIA 可用的上下文里。

## 五、客户端 UI 结构（先读这节，否则会误解脚本行为）

```
侧栏底部：  ...空间(19) / <任务项> / 「<用户名>」  [🔔] [💬]      ← 没有任何常驻积分卡片
                    ↓ 点击账户行
账户菜单：   套餐 / 积分余额 / [升级套餐]
             Buddy加油站（每日领积分）   ← 积分入口
             去邀约 / 成长计划 / 设置 / 外观 / 记忆与进化 / 意见反馈 / 检查更新 / 退出登录
                    ↓ 点击「Buddy加油站」
积分面板：   Buddy应用 / 100 / 每日可领通用积分
             已领N天 / 累计领取N分            ← T2 证据
             Buddy加油站·N期   N/N结束
             [立即领取]  或  [今日已领] [体验Buddy应用]
```

- 所谓「卡片」是点击账户行后弹出的**覆盖层**，不是侧栏常驻元素；账户行与任务列表是两个互不相干的控件。
- 账户行用**纯几何定位**（侧栏 x 带 ∩ 距底边 <0.09H ∩ 位于面板锚点下方），不猜姓名格式。
- 面板是 4~5 张**自动轮播**的活动卡，「立即领取」只在第 1 张「Buddy加油站」卡上。

## 六、Windows 硬约束（改脚本必须守住）

1. **抓窗口用 `PrintWindow(PW_RENDERFULLCONTENT=2)`**，不用屏幕区域截图——置前常失败，屏幕截图会抓到浏览器/微信，既假成功也假失败。
2. **解析面板必须限定在面板区域内**（`panel_region()` 锚点反推矩形）：主对话区的历史汇报文本可能含同名「立即领取 / 今日已领」，且 OCR 分数更高，不限定区域会点错、T2 读到昨天的数字。
3. **只点「立即领取」按钮**，不点「Buddy加油站·N期」标题（纯文字）。
4. **账户菜单是 toggle**：已展开时再点会收起。判断展开与否只用菜单专属标记（积分余额 / 购买积分 / 去邀约 / 成长计划 / 退出登录），**不能用「Buddy加油站」**（它同时是菜单项和面板标题）。
5. **收浮层用「移开鼠标 + Esc」**，且只用仅浮层才有的词判断（积分余额 / 购买积分 / 累计领取 / 体验Buddy应用），不能用「今日已领」。
6. **最小化窗口用 `ShowWindowAsync(SW_SHOWNORMAL)` 还原**（`SW_RESTORE` 无效、有竞态），还原后校验 rect 不是 -32000 哨兵。
7. **更新条是噪声源**：`新版本就绪 / 重启升级` 区域会吐出假阳性「立即领取」→ 用卡片纵带过滤；**绝对不要点「重启升级」**。
8. **渲染层 wedged**（窗口正常但 renderer 挂死）→ PrintWindow 返回陈旧帧 → 假 ALREADY_DONE 漏领。探针点击后重绘像素差 <3000 即判定，杀 renderer 自愈（hwnd 会变，须重查）。
9. **读画面之前先 `reset_ui_state()` 复位**——上一轮遗留的菜单/面板会污染抓帧，这是历史误诊的共同根因。
10. **不依赖固定坐标**：按 exe 路径过滤窗口、按比例自适应几何、按文案锚点定位。
11. **产物固定同名覆盖**，不按日期命名。

## 七、诊断决策树（UNKNOWN / FAILED 时按此排查）

```
UNKNOWN
├─ 路径 1 未成功（无 [menu] 点击账户行）
│   → 账户行识别不到：窗口最小化？rect 是 -32000？→ 还原重试
│   → 还不行：reset_ui_state 后重试；再不行 dump 全屏 OCR 看真实结构
├─ [menu] 报「未出现账户菜单」
│   → 菜单是 toggle 被误判"已开"跳过点击 → 检查 MENU_ONLY 标记
├─ 面板开了但点不中按钮
│   → 是否命中主对话区同名文字 → 检查 panel_region
├─ 探针像素差 < 3000
│   → 渲染层 wedged → 看 [revive] 行是否成功重启 renderer
├─ 连续多次「点击后仍 S1」
│   → 坐标被噪声抢走 → 检查卡片纵带、有无更新条
└─ NO_WINDOW → 客户端没开 → 自动 SW_SHOW，仍无则启动客户端
```

`FAILED` 是 agent 自己没搞定的同义词，不是可以交差的输出——必须诊断、换路径重试。`SESSION_LOCKED` 除外（见第四节，重试无意义）。

## 八、定时任务管理

- **建/改**：`automation_update`，模板见第〇节；改时间只改 `BYHOUR`/`BYMINUTE`。
- **停用**：`status` 设 `PAUSED`；**查看**：侧边栏「自动化」或 `mode:"list"`。
- 自动化 prompt 必须自包含（写清 skill 名与脚本路径），因为运行时看不到创建它的对话。

## 九、文件与产物

| 文件 | 说明 |
|------|------|
| `scripts/claim.py` | 跨平台统一入口（按系统分发） |
| `scripts/claim_core.py` | 两平台共用判定词表与状态匹配 |
| `scripts/claim_gui_final.py` | Windows 主领取脚本（自包含，含快路径、路径 U、全部自愈逻辑） |
| `scripts/claim_macos.py` | macOS 主领取脚本（纯 Accessibility UIA） |
| `scripts/macos_ui.swift` | macOS 系统框架桥接源码（windows/key/activate/axtree/axclickidx 五命令，首次运行自动编译，产物不入库） |
| `scripts/ocr_winrt.ps1` | Windows 系统 OCR 调用器（零 pip 依赖） |
| `scripts/t2_check.py` | T2 复核统一入口（macOS 自动转发到 t2_check_macos.py） |
| `scripts/balance_check.py` | 账户菜单「积分余额」读数探针 |
| `references/troubleshooting.md` | 历史故障模式与根因详录（排查疑难时读） |

运行产物（脚本同目录，固定同名覆盖，不会堆积）：

| 文件 | 平台 | 内容 |
|------|------|------|
| `claim_run.log` | 两端 | 本轮日志（覆盖，非追加） |
| `claim_fastpath.json` | Windows | 快路径坐标缓存，删掉即强制重新探测 |
| `claim_pre.png` / `claim_result.png` / `claim_diag.png` | Windows | 点击前 / 终态 / 失败诊断截图 |
| `[evidence]` 日志行 | macOS | AX 文本证据（macOS 不产截图） |

## 十、客户端改版后的维护

**判定标准（T1/T2、S1/S2/S3）永不改变，会变的只是文本锚点。** 改版排查顺序：

1. 手动走一遍 UI，确认入口是否还是「账户行 → 菜单 → Buddy加油站」；
2. 入口/文案变了 → 跑一次全屏 OCR dump（Windows：抓帧 + `ocr_pil` 打日志）找新文案；
3. 只改下列常量，**不改判定逻辑**；macOS 同步核对 `claim_core.py` 词表；
4. 改完删掉 `claim_fastpath.json`（旧坐标已失效）。

| 常量 | 当前值 | 用途 |
|------|--------|------|
| `KEY_CLAIMS` | 立即领取 / 即领取（+Claim / Claim now） | 可点按钮文案 |
| `KEY_DONES` / `MAC_DONES` | 今日已领 / 已签到（+Claimed / Already claimed） | 已领状态文案 |
| 账户菜单标记 | 积分余额 / 购买积分 / 去邀约 / 成长计划 / 退出登录 | 菜单展开判断 + 菜单项定位 |
| 面板锚点 | Buddy加油站 + 期 / 每日可领通用积分 / 累计领取 | `panel_region()` 反推矩形 |
| 浮层标记 | 积分余额 / 购买积分 / 累计领取 / 体验Buddy应用 | `reset_ui_state()` 判断残留 |
| `_CONFUSABLE` | 额→领 | OCR 形近字归一 |
| `FASTPATH_SCHEMA` | 1 | 缓存格式版本，改结构时递增 |

**更新锚点前先拿真实画面**，不要凭猜测改字符串。

## 十一、输出要求

- 结论只取 `SUCCESS` / `ALREADY_DONE` / `FAILED` 之一，附证据（T2 数值前后对比、T1 状态、走了哪些路径）。
- `FAILED` 时额外给出：日志关键行、逐轮失败原因、下一步修复建议。
- **`FAILED` 不等于让用户手动补领**——它是 agent 还未搞定的标志，应继续诊断；唯一例外是 `SESSION_LOCKED`（如实报告，建议改时段）。
