# WorkBuddy 每日积分自动领取 Skill（Windows / macOS 双平台）

> 自动领取 WorkBuddy 桌面客户端的每日 100 通用积分，并用页面状态证据判定真实结果。支持 Windows 10/11 与 macOS，基于系统 UI Automation（Windows UIAutomation / macOS Accessibility），不读取、不解密、不上传任何凭据。

**版本 1.0.0** · MIT License · 关键词：WorkBuddy 积分、WorkBuddy 每日签到、WorkBuddy 自动领积分、WorkBuddy daily credits、claim WorkBuddy credits、Buddy Station、Buddy 加油站、WorkBuddy skill。

## 它能做什么

- **每日自动签到**：每天定时领取 100 通用积分，无需人工点开客户端。
- **双平台一致体验**：Windows 与 macOS 共用统一入口和判定核心，各自调用系统原生无障碍通道。
- **中英双语客户端**：词表同时覆盖「立即领取 / 今日已领」与 `Claim / Claimed today`。
- **轮播弹窗免疫**：积分面板是自动轮播的活动卡弹窗，两端都会先锁定领取卡再判定，不会把"卡转走了"误判成失败。
- **真结果判定**：不靠退出码、不靠"脚本跑完了"，而是看按钮状态跃迁（T1）和积分数值变化（T2）。
- **已领不重复领**：当天已领取时直接返回 `ALREADY_DONE`，不空跑、不误报失败。
- **零凭据依赖**：只模拟本机正常点击，不碰登录态、不调私有接口。

## 为什么需要它

WorkBuddy 的每日积分需要手动打开账户菜单 → Buddy 加油站 / Buddy Station → 点击领取。这个 skill 把这条路径做成无人值守任务，适合不想每天记着点、但希望积分连续累计的用户。

## 安装（一句话，装完即开启自动领取）

在 WorkBuddy 里发这句话即可：

> **安装这个 skill：https://github.com/lxx19970628a/workbuddy-daily-credits ，并设置每天自动领积分**

它会一次性完成：clone 到 `~/.workbuddy/skills/workbuddy-daily-credits` → 创建每天 09:05 的自动化任务 → 回报结果。要自定义时间就直接说「每天 9:30 自动领积分」。

手动安装：

```bash
git clone https://github.com/lxx19970628a/workbuddy-daily-credits.git \
  "$HOME/.workbuddy/skills/workbuddy-daily-credits"
```

无 git 权限时：在仓库页点 **Code → Download ZIP**，在 WorkBuddy 里选「技能 → 添加技能 → 上传技能」导入解压后的文件夹，再说一句「每天自动领积分」补建任务。

> ⚠️ 仓库根目录就是 skill 本体。安装后必须能看到 `~/.workbuddy/skills/workbuddy-daily-credits/SKILL.md`，不要多套一层同名目录。

## 平台支持

| 平台 | 自动化通道 | 取证方式 | 依赖 |
|------|-----------|---------|------|
| Windows 10 / 11 | UIAutomation + 窗口定位（注入受阻时自动转 UIA 通道） | Windows.Media.Ocr + UIA 直读 | `pywin32`、`Pillow` |
| macOS | Accessibility（AXUIElement），**纯 UIA，不截图、不 OCR** | AX 节点文本 + 积分余额增量 | 零 pip 依赖，`swiftc` 首次自动编译桥接程序 |

统一入口都是 `scripts/claim.py`，按系统自动分发；两端共用 `scripts/claim_core.py` 的判定词表和状态匹配。

## 使用

安装后直接对 WorkBuddy 说：

```text
帮我领今天的 WorkBuddy 积分
```

改时间或停用：直接说「改成 8:40」，或到侧栏「自动化」里改。任务默认 `FREQ=DAILY;BYHOUR=9;BYMINUTE=5`，使用本机时区。

## 判定机制：T1 + T2

| 证据 | Windows | macOS |
|------|---------|-------|
| T1 状态 | 「立即领取」→「今日已领」 | `Claim` → `Claimed today` |
| T2 数值 | 已领天数 / 累计领取分数 +1 | 账户 Credits Balance +100 |

「没找到领取按钮」不等于「今日已领」。只有状态跃迁或数值证据成立，才会报告 `SUCCESS` 或 `ALREADY_DONE`。

## 运行产物

脚本目录下固定同名覆盖，不会按日期堆积：

- `claim_run.log`：本轮日志（结论行 `RESULT=SUCCESS|ALREADY_DONE|FAILED`，两端都有）
- `claim_pre.png` / `claim_result.png` / `claim_diag.png`：点击前 / 终态 / 失败诊断截图（仅 Windows）
- `claim_fastpath.json`：Windows 本机坐标缓存（删掉即重新探测；macOS 不生成）
- `[evidence]` 日志行：macOS 的 AX 文本证据（macOS 不产截图）

## 安全边界

- 只在本机模拟正常点击，**不读取、不解密、不传输任何账号凭据**。
- 不修改客户端、不伪造请求、不绕过服务端限制。
- 服务端本身保证每日幂等，重复点击不会加分也不会扣分。

## 已知限制

- 需要 WorkBuddy 桌面客户端处于登录且运行状态；客户端退出时自动化不会触发。
- 机器需未锁屏（锁屏时脚本返回 `SESSION_LOCKED`）。凌晨等无人时段容易撞上锁屏，建议保持默认 09:05 或选你在场的时间。
- 客户端 UI 改版后可能需要更新锚点字符串，见 [`SKILL.md`](SKILL.md) 第十节。

## 常见问题

**今天已经领过了会怎样？**
按钮显示 `Claimed today` / 「今日已领」，脚本返回 `ALREADY_DONE`，退出码 0。

**macOS 需要装 Python 依赖吗？**
不需要。首次运行会用 `swiftc` 编译 `scripts/macos_ui.swift`（窗口定位 / 按键 / 置前 / 读 AX 树 / 按序号点击五个命令），之后直接调用系统框架。

**弹窗会自动轮换，会不会点错？**
不会。「领取 / 已领」只出现在第一张「Buddy加油站」卡上，两端脚本都会在判定前把轮播锁回第一张卡，再读状态。

**可以不建定时任务吗？**
安装时说「只安装，先别建定时任务」即可；之后说「每天自动领积分」再补建。

## 目录结构

```text
SKILL.md                       完整执行契约与诊断决策树
scripts/claim.py               跨平台统一入口
scripts/claim_core.py          两平台共用判定词表
scripts/claim_gui_final.py     Windows 领取逻辑（含快路径与自愈）
scripts/claim_macos.py         macOS 领取逻辑（纯 Accessibility UIA）
scripts/macos_ui.swift         macOS 系统框架桥接源码
scripts/ocr_winrt.ps1          Windows 系统 OCR 调用器
scripts/t2_check.py            T2 复核统一入口
scripts/balance_check.py       积分余额读数探针
references/troubleshooting.md  历史故障与根因
```

## English summary

**WorkBuddy daily credits auto-claim skill** for Windows and macOS. It drives the WorkBuddy desktop client UI (Windows UIAutomation / macOS Accessibility), opens Buddy Station / 加油站, locks the rotating carousel card, clicks the daily claim button, and verifies the result with T1 button-state and T2 credit-balance evidence — bilingual (zh/en) clients supported. No screenshots or OCR on macOS. No credentials are read or transmitted. Install by telling WorkBuddy: `Install this skill: https://github.com/lxx19970628a/workbuddy-daily-credits and claim daily credits automatically`.

## 故障排查

详见 [`references/troubleshooting.md`](references/troubleshooting.md)。

## License

MIT
