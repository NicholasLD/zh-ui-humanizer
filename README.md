# zh-ui-humanizer

去除前端 UI/UX 与中文产品文案中的 AI 味（`zh_llm` 腔调与 AI Slop 反模式）。适用于开发、重构和审查网页应用、桌面端应用（Electron / Tauri / Qt）、管理后台、落地页及界面文案。

## 结构

```
zh-ui-humanizer/
├── SKILL.md                      # 四个根因、严重度、三种工作模式、状态矩阵、核心规则速查
├── references/
│   ├── copywriting.md            # zh_llm 腔调分类、各场景文案公式、改写对照、中文排版与标点
│   ├── visual-slop.md            # 视觉 AI 味清单、层级与颜色、工具/营销密度、中文字体与排版
│   ├── layout-geometry.md        # 页面骨架、圆角裁切、Portal 浮层、热区、动效
│   ├── states-data.md            # 数据四态、语义色、校验与异常、上下文连续性、交付前清理
│   └── responsive-a11y.md        # dvh、移动端入口、浮层定位、触控、键盘与可访问性
└── scripts/
    └── slop_scan.py              # 静态扫描器（零依赖，Python 3.9+）
```

## 特性

- **方法而不只是清单**：先讲 AI 味的四个根因（自证讨好、默认值堆砌、孤立生成、只渲染理想路径），遇到清单没写到的情况也能推导。
- **明确的工作流**：构建 / 审查 / 改写文案三种模式，审查有固定的报告格式和 P0–P2 严重度。
- **状态矩阵**：交互态 × 数据态 × 内容态 × 视口 × 输入方式 × 主题，专门覆盖模型最常漏检的地方。
- **中文文案**：15 类 zh_llm 腔调速查、12 个场景的写法公式、20+ 条改写对照、中文标点与排版规范。
- **视觉层**：紫色渐变、渐变文字、emoji 图标、卡片堆砌、虚构数据、工具与营销密度混用、中文字体栈与字重回退。
- **布局与状态**：页面骨架复用、圆角裁切、Portal 浮层、交互热区、数据四态、校验与异常、上下文连续性。
- **响应式与可访问性**：dvh、移动端替代入口、浮层定位、焦点可见、图标按钮、弹窗焦点管理、对比度。
- **防矫枉过正**：明确哪些说明是有信息量、应当保留的。
- **自动扫描**：`slop_scan.py` 覆盖 30 条文案与样式规则，跨文件检查你/您混用，支持 JSON 输出与 CI 退出码。
- **渐进加载**：`SKILL.md` 只放速查，细节按需读取 references，节省上下文。

## 扫描器

```bash
python3 scripts/slop_scan.py src                 # 扫描目录
python3 scripts/slop_scan.py src --min-level P1  # 只看 P1
python3 scripts/slop_scan.py src --pangu         # 额外检查中英文之间的空格
python3 scripts/slop_scan.py src --json          # JSON 输出
python3 scripts/slop_scan.py src --fail-on P1    # CI：存在 P1 时退出码为 1
python3 scripts/slop_scan.py --list-rules        # 列出全部规则
```

在某一行写 `slop-ignore` 可以跳过该行。扫描器只做文本匹配，几何、状态与响应式问题仍需按 `SKILL.md` 的状态矩阵检查。

## 安装方式

```bash
# Claude Code
git clone https://github.com/NicholasLD/zh-ui-humanizer.git ~/.claude/skills/zh-ui-humanizer

# 支持 ~/.agents/skills 的工具
git clone https://github.com/NicholasLD/zh-ui-humanizer.git ~/.agents/skills/zh-ui-humanizer

# Codex
git clone https://github.com/NicholasLD/zh-ui-humanizer.git ~/.codex/skills/zh-ui-humanizer
```
