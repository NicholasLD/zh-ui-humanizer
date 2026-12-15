#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
slop_scan.py — 扫描前端代码与文案资源中的「AI 味」线索。

覆盖两类问题：
  copy/*   中文界面文案：营销空话、翻译腔、客服腔、含糊报错、标点、emoji、占位残留、虚构数据、人称混用
  style/*  样式反模式：100vh、overflow-x-clip、去掉焦点环、渐变文字、紫色渐变、发光阴影、z-index 军备竞赛…

只做逐行文本匹配：能发现措辞和可疑写法，发现不了几何、状态与交互问题。
命中项是线索，不是结论——P2 需要结合上下文判断。行内写 `slop-ignore` 可跳过该行。
注释会被尽量剔除，不参与匹配。

用法:
  python3 slop_scan.py [路径 ...]            # 默认扫描当前目录
  python3 slop_scan.py src --min-level P1   # 只看 P1 及以上
  python3 slop_scan.py src --pangu          # 额外检查中英文/数字之间的空格
  python3 slop_scan.py src --json           # 机器可读输出
  python3 slop_scan.py src --fail-on P1     # 有 P1 及以上命中时退出码为 1（可用于 CI）
  python3 slop_scan.py --list-rules         # 列出全部规则
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# 文件类型
# ---------------------------------------------------------------------------

CODE_EXT = {
    ".tsx", ".jsx", ".ts", ".js", ".mjs", ".cjs", ".vue", ".svelte", ".astro",
    ".html", ".htm", ".qml", ".ui", ".dart", ".swift", ".kt", ".py",
}
STYLE_EXT = {".css", ".scss", ".sass", ".less", ".styl"}
TEXT_EXT = {".json", ".yaml", ".yml", ".po", ".properties", ".strings", ".arb", ".toml", ".ftl"}
ALL_EXT = CODE_EXT | STYLE_EXT | TEXT_EXT

# 注释语法族：c = // 与 /* */，html = c + <!-- -->，hash = #，none = 无注释
FAMILY = {}
for _e in (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".dart", ".swift", ".kt", ".qml", ".strings") + tuple(STYLE_EXT):
    FAMILY[_e] = "c"
for _e in (".vue", ".svelte", ".astro", ".html", ".htm", ".ui"):
    FAMILY[_e] = "html"
for _e in (".py", ".yaml", ".yml", ".toml", ".properties", ".po", ".ftl"):
    FAMILY[_e] = "hash"
for _e in (".json", ".arb"):
    FAMILY[_e] = "none"

SKIP_DIRS = {
    "node_modules", "dist", "build", "out", "coverage", "vendor", "target",
    "__pycache__", "venv", "bower_components", "storybook-static",
}
SKIP_FILES = {"package-lock.json", "pnpm-lock.yaml", "yarn.lock", "composer.lock", "Cargo.lock"}
MAX_BYTES = 1_500_000

CJK = "\u3400-\u4dbf\u4e00-\u9fff"
HAS_CJK = re.compile(f"[{CJK}]")
LEVELS = ("P0", "P1", "P2")


@dataclass
class Rule:
    id: str
    level: str
    scope: str          # "copy" 适用于代码与文案资源；"style" 适用于代码与样式文件
    pattern: re.Pattern
    message: str
    needs_cjk: bool = False
    code_only: bool = False
    unless: re.Pattern | None = None   # 同一行命中则跳过
    also: re.Pattern | None = None     # 同一行必须同时命中


def _r(p: str, flags: int = 0) -> re.Pattern:
    return re.compile(p, flags)


# ---------------------------------------------------------------------------
# 规则
# ---------------------------------------------------------------------------

RULES: list[Rule] = [
    # ---------------- 文案 ----------------
    Rule("copy/vague-result", "P1", "copy",
         _r(r"操作(成功|失败|异常)|未知(错误|异常)|系统(异常|错误|繁忙)|服务器(开小差|繁忙)|出错了|发生(了)?(错误|异常)"
            r"|出现(了)?(问题|异常|错误)|请稍后(再)?(重试|尝试|再试)|网络(异常|错误|不给力)"),
         "含糊结果：说清是什么操作、哪个对象、已确认的原因和下一步；原因确实未知时也要给出可执行的下一步"),
    Rule("copy/placeholder-residue", "P1", "copy",
         _r(r"\bTODO\b|\bFIXME\b|\bTBD\b|待实现|待开发|敬请期待|功能开发中|即将上线|即将推出|(?i:coming soon|lorem ipsum)"),
         "占位能力或开发残留：未接入真实逻辑的入口要么做完，要么移除，不要让用户以为它可用"),
    Rule("copy/fake-metrics", "P1", "copy",
         _r(r"\d[\d,.]*\s*(\+|万\+?|[kKwWmM]\+)\s*(位|名|家|个)?\s*(用户|开发者|企业|团队|客户|下载|users|customers|developers|teams)"
            r"|好评率|[\d.]+%\s*的?(用户|客户)(满意|推荐|信赖)|深受[^，。,.]{0,8}信赖|值得信赖"),
         "疑似虚构数据或背书：没有真实来源就删除；有来源的话写明口径与时间"),
    Rule("copy/marketing", "P2", "copy",
         _r(r"赋能|助力|一站式|全方位|全链路|全场景|无缝|极致|卓越|业界领先|行业领先|新一代|革命性|颠覆|重新定义|触手可及"
            r"|尽在掌握|随心所欲|海量|开启[^，。,.!！]{0,8}?(之旅|新篇章|新时代|新体验)|释放[^，。,.]{0,6}?(潜力|潜能|价值|创造力)"
            r"|让[^，。,.]{1,12}?更(简单|高效|轻松|智能|便捷)"),
         "营销空话：换成具体能力（做了什么、对谁、快多少），说不出具体内容就删除"),
    Rule("copy/translationese", "P2", "copy",
         _r(r"对[^，。,.；;：:\"'`<>]{1,15}?进行\S{0,2}|进行(了)?(删除|修改|配置|操作|处理|设置|编辑|更新|保存|查看|搜索|筛选|排序"
            r"|导入|导出|上传|下载|安装|卸载|登录|注册|验证|校验|检查|测试|部署|发布|备份|恢复|同步|连接|授权|认证|选择|确认|提交"
            r"|创建|添加|重试|刷新|加载|分析|生成|管理|填写|输入|绑定|解绑|切换|调整|优化)"),
         "翻译腔：去掉“进行/对…进行”，直接用动词（对文件进行删除 → 删除文件）"),
    Rule("copy/service-tone", "P2", "copy",
         _r(r"亲爱的|温馨提示|友情提示|哎呀|哎哟|糟糕|呜呜|哦豁|小主|亲[，,~～]|给您?带来(的)?不便|敬请谅解"
            r"|感谢(您|你)的(耐心|理解|支持|等待)|我们正在(努力|全力|加紧)|请(您)?放心|别担心|不用担心"),
         "客服腔/卖萌/安抚：界面不需要情绪铺垫，直接说状态和下一步"),
    Rule("copy/ai-voice", "P2", "copy",
         _r(r"作为一(个|名|款)|以下是|希望(这|以上|本)?(能|对你|对您)(有所)?帮助|值得(注意|一提)的是|需要注意的是|总的来说"
            r"|综上所述|简而言之|总而言之|换句话说|说白了|本质上"),
         "模型腔/作文腔：界面文案不需要铺垫、过渡和总结"),
    Rule("copy/redundant", "P2", "copy",
         _r(r"已成功|成功地|已经成功|正在进行中|当前正在"),
         "冗余状态词：已保存 / 已删除 / 正在同步 即可"),
    Rule("copy/exclaim", "P2", "copy",
         _r(f"！|[{CJK}]!"),
         "感叹号：成功和失败都不需要情绪，界面文案不用感叹号"),
    Rule("copy/ellipsis", "P2", "copy",
         _r(f"[{CJK}](\\.{{2,}}|。{{2,}})"),
         "省略号：用“…”并全局统一，不要用 ... 或 。。。"),
    Rule("copy/halfwidth-punct", "P2", "copy",
         _r(f"[{CJK}][,;?:]"),
         "中文语境里用全角标点（，；？：）"),
    Rule("copy/label-period", "P2", "copy",
         _r(f"(?<=[\"'`>])[{CJK}A-Za-z0-9 ]{{1,6}}。(?=[\"'`<])"),
         "按钮、标签、短 Toast 结尾不加句号"),
    Rule("copy/emoji", "P2", "copy",
         _r("[\U0001F300-\U0001FAFF\U0001F000-\U0001F2FF\u2600-\u26FF\u2700-\u27BF\u2B50]"),
         "装饰性 emoji / 符号图标：改用图标组件或删除；状态需要图标时用设计系统里的图标"),
    Rule("copy/bare-confirm", "P2", "copy",
         _r(r"(?<=[\"'`>])\s*(确定|好的)\s*(?=[\"'`<])"),
         "确认框按钮写具体动作（删除 / 保存 / 离开）；仅告知信息的提示框可用“知道了”"),
    Rule("copy/naked-verb", "P2", "copy",
         _r(r"(?<=[\"'`>])\s*(导入|导出|选择|管理|添加|新建|创建|上传|提交)\s*(?=[\"'`<])"),
         "裸动词按钮：同一视图存在多种资源时写明对象（导入配置、添加数据源）；只有一种资源时可保留"),
    Rule("copy/personal-env", "P2", "copy",
         _r(r"\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b|/Users/[A-Za-z][\w.-]*|C:\\\\Users\\\\|/home/[a-z][\w.-]*"),
         "默认值或示例里带入了个人环境/私有地址：换成中性示例（如 example.com、/path/to/project）",
         code_only=True),

    # ---------------- 样式 ----------------
    Rule("style/vh-height", "P1", "style",
         _r(r"(?<![-\w])h-screen\b|h-\[100vh\]|(?<!min-)(?<!max-)\bheight\s*:\s*['\"]?100vh"),
         "移动端地址栏展开时底部会被遮住：应用外壳用 100dvh / h-dvh（可保留 100vh 作回退）",
         unless=_r(r"dvh|svh|lvh")),
    Rule("style/overflow-clip", "P1", "style",
         _r(r"overflow-x-clip|overflow-x\s*:\s*['\"]?clip"),
         "宽表格/时间轴在窄屏无法横向滑动：用 overflow-x-auto"),
    Rule("style/outline-none", "P1", "style",
         _r(r"(?<![-\w:])outline-none\b|\boutline\s*:\s*['\"]?(none|0)\b"),
         "去掉了焦点环：确认同一组件有 :focus-visible 替代样式（ring / outline-offset），否则键盘用户看不到焦点",
         unless=_r(r"focus-visible|ring|outline-offset|box-shadow")),
    Rule("style/vh-min", "P2", "style",
         _r(r"(?<![-\w])min-h-screen\b|min-height\s*:\s*['\"]?100vh"),
         "移动端建议用 min-h-dvh / 100dvh",
         unless=_r(r"dvh|svh|lvh")),
    Rule("style/gradient-text", "P2", "style",
         _r(r"bg-clip-text|background-clip\s*:\s*text"),
         "渐变文字：最典型的 AI 模板元素之一，除非品牌明确要求，用纯色和字重建立层级"),
    Rule("style/ai-gradient", "P2", "style",
         _r(r"(?:from|via|to)-(?:indigo|purple|violet|fuchsia|pink)-\d{2,3}"
            r"|linear-gradient\([^)]*(?:#667eea|#764ba2|#6366f1|#8b5cf6|#a855f7|#7c3aed|#9333ea|#ec4899|#d946ef)", re.I),
         "默认紫蓝/紫粉渐变：AI 生成界面的头号标志。颜色应来自品牌或设计 token"),
    Rule("style/glow", "P2", "style",
         _r(r"shadow-(?:indigo|purple|violet|blue|fuchsia|pink|cyan|sky|emerald)-\d{3}|drop-shadow-\[0_0_|shadow-\[0_0_\d{2,}px"),
         "彩色发光阴影：装饰性强、信息量为零，工具类界面用中性阴影或分割线"),
    Rule("style/glass", "P2", "style",
         _r(r"backdrop-blur"),
         "玻璃拟态卡片：吸顶栏用模糊是合理的，但卡片、按钮、面板到处毛玻璃是模板味",
         also=_r(r"bg-white/(?:5|10|15|20)\b|bg-white/\[0?\.\d+\]|border-white/")),
    Rule("style/hover-lift", "P2", "style",
         _r(r"hover:scale-(?:10[2-9]|11\d)|hover:-translate-y-(?:0\.5|1|2)\b|group-hover:scale-1\d\d"),
         "悬停放大/上浮：工具界面里卡片不需要“弹起来”，用背景色或边框变化表示可交互"),
    Rule("style/transition-all", "P2", "style",
         _r(r"(?<![-\w])transition-all\b|\btransition\s*:\s*['\"]?all\b"),
         "transition-all：指定具体属性（colors / opacity / transform），避免宽高等布局属性被意外动画"),
    Rule("style/ping", "P2", "style",
         _r(r"animate-ping|animate-bounce"),
         "装饰性呼吸灯/跳动：除非真实反映实时状态并可点开诊断，否则移除"),
    Rule("style/z-index", "P2", "style",
         _r(r"z-\[(?:\d{5,}|9{3,})\]|z-index\s*:\s*['\"]?(?:\d{5,}|9{3,})\b|zIndex\s*:\s*(?:\d{5,}|9{3,})\b"),
         "z-index 军备竞赛：用分层 token（dropdown / sticky / modal / toast），浮层问题多半该用 Portal 解决"),
    Rule("style/native-select", "P2", "style",
         _r(r"<select\b"),
         "原生 <select>：自定义/深色主题下会露出系统样式，用设计系统的 Select 组件；纯原生风格页面可忽略",
         code_only=True),
    Rule("style/italic-cjk", "P2", "style",
         _r(r"\bitalic\b|font-style\s*:\s*['\"]?italic"),
         "中文没有真正的斜体（浏览器会机械倾斜字形）：用字重或颜色强调",
         needs_cjk=True),
]

PANGU_RULE = Rule("copy/spacing", "P2", "copy",
                  _r(f"[{CJK}][A-Za-z0-9]|[A-Za-z0-9][{CJK}]"),
                  "中英文/数字之间加空格（如项目约定不加，则忽略本规则）")

PRONOUN_NIN = re.compile("您")
PRONOUN_NI = re.compile("你(?!们)")


# ---------------------------------------------------------------------------
# 扫描
# ---------------------------------------------------------------------------

def strip_comments(line: str, in_block: str | None, fam: str) -> tuple[str, str | None]:
    """粗略剔除注释，返回 (非注释部分, 跨行块注释的结束标记或 None)。"""
    out: list[str] = []
    i, n = 0, len(line)
    while i < n:
        if in_block:
            end = line.find(in_block, i)
            if end == -1:
                return "".join(out), in_block
            i = end + len(in_block)
            in_block = None
            continue
        prev = line[i - 1] if i else " "
        if fam in ("c", "html"):
            if line.startswith("/*", i) and prev in " \t;{}(),":
                in_block, i = "*/", i + 2
                continue
            if line.startswith("//", i) and prev in " \t;{}(),":
                break
        if fam == "html" and line.startswith("<!--", i):
            in_block, i = "-->", i + 4
            continue
        if fam == "hash" and line[i] == "#" and prev in " \t":
            break
        out.append(line[i])
        i += 1
    return "".join(out), in_block


def iter_files(paths: list[str]):
    for p in paths:
        if os.path.isfile(p):
            yield p
            continue
        for root, dirs, files in os.walk(p):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
            for f in sorted(files):
                if f in SKIP_FILES or ".min." in f:
                    continue
                if os.path.splitext(f)[1].lower() in ALL_EXT:
                    yield os.path.join(root, f)


def snippet(line: str, m: re.Match, width: int = 36) -> str:
    s, e = max(0, m.start() - width), min(len(line), m.end() + width)
    text = line[s:e].strip()
    return ("…" if s > 0 else "") + text + ("…" if e < len(line) else "")


def scan(paths: list[str], rules: list[Rule]):
    findings = []
    pronouns = defaultdict(lambda: {"您": 0, "你": 0})
    scanned = 0
    for path in iter_files(paths):
        ext = os.path.splitext(path)[1].lower()
        kind = "style" if ext in STYLE_EXT else "text" if ext in TEXT_EXT else "code"
        fam = FAMILY.get(ext, "c")
        try:
            if os.path.getsize(path) > MAX_BYTES:
                continue
            with open(path, encoding="utf-8", errors="ignore") as fh:
                lines = fh.read().splitlines()
        except OSError:
            continue
        scanned += 1
        in_block = None
        for lineno, raw in enumerate(lines, 1):
            line, in_block = strip_comments(raw, in_block, fam)
            if "slop-ignore" in raw or not line.strip():
                continue
            has_cjk = bool(HAS_CJK.search(line))
            if kind != "style" and has_cjk:
                pronouns[path]["您"] += len(PRONOUN_NIN.findall(line))
                pronouns[path]["你"] += len(PRONOUN_NI.findall(line))
            for rule in rules:
                if rule.scope == "copy" and kind == "style":
                    continue
                if rule.scope == "style" and kind == "text":
                    continue
                if rule.code_only and kind != "code":
                    continue
                if rule.needs_cjk and not has_cjk:
                    continue
                if rule.unless and rule.unless.search(line):
                    continue
                if rule.also and not rule.also.search(line):
                    continue
                m = rule.pattern.search(line)
                if m:
                    findings.append({
                        "rule": rule.id, "level": rule.level, "file": path,
                        "line": lineno, "col": m.start() + 1, "match": m.group(0),
                        "snippet": snippet(line, m),
                    })

    # 跨文件：人称混用
    total_nin = sum(v["您"] for v in pronouns.values())
    total_ni = sum(v["你"] for v in pronouns.values())
    pronoun_summary = None
    if total_nin and total_ni:
        minority = "您" if total_nin < total_ni else "你"
        files = sorted((p for p, v in pronouns.items() if v[minority]), key=lambda p: -pronouns[p][minority])
        pronoun_summary = {
            "rule": "copy/pronoun-mix", "level": "P1",
            "message": f"人称混用：“您” {total_nin} 处，“你” {total_ni} 处。全产品统一一种（或省略人称），"
                       f"少数派“{minority}”主要出现在：",
            "files": [f"{p}（{pronouns[p][minority]}）" for p in files[:8]],
        }
    return scanned, findings, pronoun_summary


# ---------------------------------------------------------------------------
# 输出
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description="扫描前端代码与文案中的 AI 味线索")
    ap.add_argument("paths", nargs="*", default=["."])
    ap.add_argument("--min-level", choices=LEVELS, default="P2", help="只显示该级别及更严重的命中（默认 P2，即全部）")
    ap.add_argument("--fail-on", choices=LEVELS, help="存在该级别及更严重的命中时以退出码 1 结束")
    ap.add_argument("--pangu", action="store_true", help="检查中英文/数字之间是否有空格")
    ap.add_argument("--max-per-rule", type=int, default=25, help="每条规则最多显示多少处（0 = 不限，默认 25）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--list-rules", action="store_true", help="列出全部规则后退出")
    args = ap.parse_args()

    rules = RULES + ([PANGU_RULE] if args.pangu else [])
    if args.list_rules:
        for r in rules:
            print(f"[{r.level}] {r.id:<26} {r.message}")
        return 0

    rank = {lv: i for i, lv in enumerate(LEVELS)}
    limit = rank[args.min_level]
    scanned, findings, pronoun = scan(args.paths, rules)
    findings = [f for f in findings if rank[f["level"]] <= limit]
    if pronoun and rank[pronoun["level"]] > limit:
        pronoun = None

    if args.json:
        print(json.dumps({"files_scanned": scanned, "findings": findings, "global": [pronoun] if pronoun else []},
                         ensure_ascii=False, indent=2))
    else:
        counts = {lv: sum(1 for f in findings if f["level"] == lv) for lv in LEVELS}
        if pronoun:
            counts[pronoun["level"]] += 1
        print(f"slop_scan · 扫描 {scanned} 个文件 · 命中 {sum(counts.values())} 处"
              f"（P1 {counts['P1']} · P2 {counts['P2']}）\n")
        if pronoun:
            print(f"[{pronoun['level']}] {pronoun['rule']} — {pronoun['message']}")
            for f in pronoun["files"]:
                print(f"  {f}")
            print()
        msg = {r.id: r.message for r in rules}
        by_rule = defaultdict(list)
        for f in findings:
            by_rule[(rank[f["level"]], f["rule"])].append(f)
        for (_, rid), items in sorted(by_rule.items()):
            print(f"[{items[0]['level']}] {rid} — {msg[rid]}")
            shown = items if args.max_per_rule <= 0 else items[: args.max_per_rule]
            for f in shown:
                print(f"  {f['file']}:{f['line']}  {f['snippet']}")
            if len(items) > len(shown):
                print(f"  …另有 {len(items) - len(shown)} 处（--max-per-rule 0 显示全部）")
            print()
        if not findings and not pronoun:
            print("没有发现文本层面的 AI 味线索。\n")
        print("注：静态扫描只覆盖措辞与可疑写法。数据失真、浮层裁切、圆角破损、窄屏入口缺失等问题"
              "需要读代码并按 SKILL.md 的状态矩阵检查。")

    if args.fail_on:
        threshold = rank[args.fail_on]
        if any(rank[f["level"]] <= threshold for f in findings) or (pronoun and rank[pronoun["level"]] <= threshold):
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
