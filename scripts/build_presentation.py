"""用已有验收快照离线生成《Impact-Trace-LLM》答辩材料。

在 ppt-venv 中运行 python -B scripts/build_presentation.py。无需启动服务或调用模型。
与 JSON 无关的截图读数、源码行含义及实验结论见各页备注中的来源。
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import warnings
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import FancyBboxPatch, Rectangle
from matplotlib.text import Text
from PIL import Image, ImageFont, ImageStat
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
ASSETS = REPORTS / "generated/ppt-assets"
CHARTS, SHOTS = ASSETS / "charts", ASSETS / "screenshots"
PPT = REPORTS / "Impact-Trace-LLM-项目汇报.pptx"
SCRIPT = REPORTS / "Impact-Trace-LLM-汇报讲稿.md"
DPI = 300
CHART_SIZES = {"arch-diagram.png": (12, 6.8), "coverage-chart.png": (8.4, 5.2),
               "benchmark-chart.png": (12.2, 4.2)}
W, H, M = 13.333, 7.5, 0.48
CW = W - 2 * M
NAVY, SLATE, STEEL = "#0F172A", "#1E293B", "#334155"
BLUE, CYAN, RED, GREEN, AMBER = "#2563EB", "#0891B2", "#DC2626", "#059669", "#D97706"
WHITE, PAPER, BORDER, MUTED = "#FFFFFF", "#F8FAFC", "#E2E8F0", "#52647C"
SKY, AQUA, LIGHT = "#3B82F6", "#22D3EE", "#CBD5E1"
TINT = {BLUE: "#EFF6FF", CYAN: "#ECFEFF", GREEN: "#ECFDF5",
        AMBER: "#FFFBEB", RED: "#FEF2F2", STEEL: "#F1F5F9"}

FONT_DIR = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
REGULAR, BOLD = FONT_DIR / "msyh.ttc", FONT_DIR / "msyhbd.ttc"
if not REGULAR.is_file():
    REGULAR = BOLD = FONT_DIR / "simhei.ttf"
if not BOLD.exists():
    BOLD = REGULAR
FONT_NAME = "Microsoft YaHei" if REGULAR.name == "msyh.ttc" else "SimHei"
mpl.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Microsoft YaHei", "SimHei"],
                     "axes.unicode_minus": False, "text.parse_math": False, "savefig.dpi": DPI})
GLYPH_WARNINGS = []


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def require(ok, message):
    if not ok:
        raise ValueError(message)


class Evidence:
    """让图、页、备注和讲稿共享同一组数字，拒绝与固定截图不符的案例。"""

    def __init__(self):
        self.gate = g = read_json(ASSETS / "coverage-gate.json")
        self.bench = b = read_json(ASSETS / "tinydb-benchmark.json")
        self.ci = ci = read_json(ROOT / "tmp/chapter5-completion/metrics.json")
        self.limit = g["thresholds"]["lines"]
        self.rates = [g[k]["lines"]["pct"] for k in ("backend", "frontend")]
        require(g["passed"] and min(self.rates) >= self.limit and g["thresholds"]["branches"] is None,
                "行覆盖率门禁与讲稿不一致")
        # 门禁 JSON 不含用例数量。取验收表中与该报告对应的两行。
        evidence = (ROOT / "docs/verification-evidence.md").read_text(encoding="utf-8")
        self.passed = []
        for key, folder in (("backend", "backend/"), ("frontend", "frontend/")):
            row = next(r for r in evidence.splitlines() if r.startswith(f"| `{folder}`") and " passed" in r)
            self.passed.append(int(re.search(r"(\d+) passed", row)[1]))
            for metric in ("lines", "branches"):
                d = g[key][metric]
                require(f"{d['pct']:.2f}%" in row and f"{d['covered']:,} / {d['total']:,}" in row,
                        f"{folder} 的覆盖率门禁与验收表不一致")
        self.test_files = int(re.search(r"(\d+) 个测试文件", row)[1])
        self.base, self.head = (b["case"][k][:8] for k in ("baseSha", "headSha"))
        require((self.base, self.head) == ("8a2dc204", "76d21d26"), "提交与实机截图不匹配")
        self.pair = f"{self.base} → {self.head}"
        self.diag, self.tests = b["diagnostics"], b["existingTestsSummary"]
        self.calls = self.diag["unresolvedCallCount"]
        self.graphs = {k: b["flowComparisons"][k]["flowGraph"]
                       for k in ("Table.update", "Table.upsert", "Table.remove")}
        self.ambiguous = self.graphs["Table.update"]["ambiguousCount"]
        self.impact, = b["impactRadius"]
        i = self.impact
        require(i["chain"] == "Table.update → Table.upsert" and i["distance"] == 1
                and i["alsoChanged"] and i["revision"] == "head"
                and not b["assertions"]["hasUpdateToUpdateMultiple"]
                and all(x["hasEdgeChanges"] for x in self.graphs.values())
                and not self.diag["parseErrorFiles"] and not self.diag["skippedFiles"]
                and not self.diag["truncated"], "案例 B 的证据边界已改变")
        require(len(b["existingTests"]) == self.tests["total"] and b["assertions"]["allFiveRegressionTestsDetected"]
                and all(t["status"] == "not_run" for t in b["existingTests"]), "测试线索与案例不一致")
        # 导入后的 Cobertura 实测值仅见 07-checks-coverage.png，基准 JSON 是导入前。
        self.missing = 598
        self.changed = f"{5 / 6:.1%}"
        require(self.missing in b["changedHeadLines"]["tinydb/table.py"]
                and b["coverageBaseline"]["status"] == "not_imported", "检查导入前后口径")
        t = b["timingsMs"]
        self.ms = [t[k] for k in ("parseBaseMs", "parseHeadMs", "topologyBuildMs",
                                  "analyzeChangeMs", "exportTotalMs")]
        self.parse, self.core, self.total = t["parseTotalMs"], sum(self.ms[:4]), sum(self.ms)
        require(round(sum(self.ms[:2]), 2) == self.parse and self.core < 2200
                and round(t["exportJsonMs"] + t["exportMarkdownMs"], 2) == self.ms[-1]
                and b["assertions"]["redactionVerified"], "基准计时或脱敏校验与材料不符")
        self.stages = [[ci[k]["seconds"][s] for s in ("clean_install", "compile", "test", "package")]
                       for k in ("clean", "repeat")]
        self.clean, self.repeat = map(sum, self.stages)
        self.saved = (self.clean - self.repeat) * 100 / self.clean
        self.zip_size = ci["clean"]["zip_bytes"]
        require(all(ci["clean"][k] == ci["repeat"][k] for k in ("files", "zip_bytes", "zip_sha256"))
                and len(ci["clean"]["files"]) == 3, "两轮构建产物不一致")
        self.ci_tests = int(re.search(r"两轮各\s*(\d+)\s*项", ci["build_summary"])[1])

    def flow(self, method):
        g = self.graphs[method]
        return " → ".join(f"{g[v+'NodeCount']}/{g[v+'EdgeCount']}" for v in ("base", "head"))


def label(ax, x, y, value, size=12, color=NAVY, bold=False, align="left", **kw):
    prop = FontProperties(fname=str(BOLD if bold else REGULAR), size=size)
    return ax.text(x, y, value, color=color, fontproperties=prop, ha=align, va="center", **kw)


def finish_chart(fig, name):
    """先在最终 DPI 渲染，再按实际包围盒检查图中文字，不使用会改变画布的 tight 裁剪。"""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    labels = []
    for obj in fig.findobj(Text):
        if not obj.get_visible() or not obj.get_text().strip():
            continue
        box = obj.get_window_extent(renderer)
        if box.width == 0 or box.height == 0:
            continue
        require(box.x0 >= 0 and box.x1 <= fig.bbox.width and box.y0 >= 0 and box.y1 <= fig.bbox.height,
                f"{name} 图中文字越界 {obj.get_text()}")
        for other, bound in labels:
            require(not box.overlaps(bound), f"{name} 图中文字相交 {obj.get_text()} / {other}")
        labels.append((obj.get_text(), box))
    fig.savefig(CHARTS / name, dpi=DPI, facecolor=WHITE)
    plt.close(fig)


def architecture_chart():
    name = "arch-diagram.png"
    fig = plt.figure(figsize=CHART_SIZES[name], dpi=DPI)
    ax = fig.add_axes([0, 0, 1, 1], xlim=(0, 12), ylim=(0, 6.8))
    ax.axis("off")
    rows = [
        ("交互展示层", BLUE, "Vue 3 + TypeScript + Vite    /    Dagre + SVG",
         "架构拓扑、代码仓库、提交与分支、合并请求",
         "问答与批注抽屉支持行级定位，适配 390 px 窄屏"),
        ("应用与契约层", CYAN, "Python 3.13 + FastAPI    /    61 个 API 路由与同源 SPA",
         "双层 RBAC 控制账号与项目权限，写请求校验 CSRF 和 Host",
         "SQLAlchemy 2.x + SQLite 共 14 张表，图与报告按 JSON 保存"),
        ("静态分析与图引擎层", BLUE, "Git CLI 快照    /    固定 SHA、merge-base、WORKTREE 与 RLock",
         "Python AST 用 _owned_nodes 区分作用域，Kotlin Tree-sitter 读取 Gradle / Room",
         "L1–L3 拓扑、双版 CFG 对齐、分版本反向 BFS（最深 3 层，最多 25 项）"),
        ("增强服务与交付底座", CYAN, "LLM 协议    /    OpenAI 兼容（含 DeepSeek）、Anthropic、Gemini",
         "模型失败时保留静态结果。覆盖率支持 5 种格式、5 种状态和 XXE 防护",
         "离线脱敏导出 MD / JSON     ·     Docker 多阶段镜像、CI 与 Playwright E2E"),
    ]
    for index, (title, color, head, a, b) in enumerate(rows):
        y = 6.04 - index * 1.565
        ax.add_patch(FancyBboxPatch((.10, y-.622), 11.8, 1.244,
                     boxstyle="round,pad=0.008,rounding_size=0.135", facecolor=TINT[color],
                     edgecolor="#CADCF2" if color == BLUE else "#BCE7EC", linewidth=1))
        label(ax, .34, y+.19, f"L{index+1}", 20, color, True)
        label(ax, .34, y-.235, title, 13.6, NAVY, True)
        ax.plot([2.38]*2, [y-.38, y+.38], color="#C0D5E8", lw=1.1)
        label(ax, 2.63, y+.345, head, 13.1, color, True)
        label(ax, 2.63, y-.015, a, 12.5, STEEL)
        label(ax, 2.63, y-.36, b, 12.5, STEEL)
        if index < 3:
            ax.annotate("", xy=(1.18, y-.94), xytext=(1.18, y-.635),
                        arrowprops=dict(arrowstyle="-|>", color=color, lw=1.8, mutation_scale=14,
                                        shrinkA=0, shrinkB=0))
    ax.add_patch(FancyBboxPatch((.10, .06), 11.8, .49, boxstyle="round,pad=0,rounding_size=0.09",
                               facecolor=SLATE, edgecolor="none"))
    label(ax, .36, .305, "跨层约束", 13, AQUA, True)
    label(ax, 2.63, .305, "项目权限隔离     /     版本与源码锚点     /     审核冻结     /     敏感信息脱敏", 12.7, WHITE)
    finish_chart(fig, name)


def coverage_chart(d):
    name = "coverage-chart.png"
    fig = plt.figure(figsize=CHART_SIZES[name], dpi=DPI)
    ax = fig.add_axes([0, 0, 1, 1], xlim=(0, 8.4), ylim=(0, 5.2))
    ax.axis("off")
    for x, color, text in ((.24, BLUE, "行覆盖率"), (1.96, CYAN, "分支覆盖率")):
        ax.add_patch(Rectangle((x, 4.83), .18, .18, fc=color))
        label(ax, x+.27, 4.92, text, 12.2, STEEL, True)
    ax.plot([4.08, 4.54], [4.92]*2, color=RED, ls="--", lw=1.9)
    label(ax, 4.66, 4.92, f"{d.limit:.1f}% 课程行覆盖率门禁红线", 12.1, RED, True)
    y = lambda v: .94 + .0297 * v
    for v in (0, 25, 50, 75, 100):
        label(ax, .68, y(v), f"{v}%", 10.5, MUTED, align="right")
        ax.plot([.82, 8.26], [y(v)]*2, lw=.85, color=BORDER, zorder=0)
    for k, (key, scope, mid) in enumerate((("backend", "后端 app/", 2.66), ("frontend", "前端 src/", 6.42))):
        for metric, offset, c in (("lines", -.817, BLUE), ("branches", .817, CYAN)):
            x = mid + offset
            stat = d.gate[key][metric]
            val = stat["pct"]
            ax.bar(x, y(val)-y(0), width=1.29, bottom=y(0), color=c)
            label(ax, x, y(val)+.442, f"{val:.2f}%", 15, c, True, "center")
            label(ax, x, y(val)+.158, f"({stat['covered']}/{stat['total']})", 11.5, STEEL, False, "center",
                  bbox=dict(boxstyle="square,pad=0.025", facecolor=WHITE, edgecolor="none"))
        label(ax, mid, .602, f"{scope}   ·   {d.passed[k]} passed", 13.1, NAVY, True, "center")
        label(ax, mid, .233, f"行覆盖率余量   +{d.rates[k]-d.limit:.2f}pp", 12.1, GREEN, True, "center")
    ax.plot([.82, 8.26], [y(d.limit)]*2, lw=3.3, color=WHITE, alpha=.65, zorder=3)
    ax.plot([.82, 8.26], [y(d.limit)]*2, lw=1.9, color=RED, ls=(0, (4, 2.2)), zorder=4)
    finish_chart(fig, name)


def benchmark_chart(d):
    name = "benchmark-chart.png"
    fig, (left, right) = plt.subplots(1, 2, figsize=CHART_SIZES[name], dpi=DPI)
    fig.subplots_adjust(left=.01, bottom=.01, right=.99, top=.99, wspace=.11)
    for ax in (left, right):
        ax.set(xlim=(0, 5.66), ylim=(0, 4.12))
        ax.axis("off")
    fig.add_artist(plt.Line2D([.5, .5], [.05, .95], color=BORDER, linewidth=1.2))
    label(left, .05, 3.85, "TinyDB 案例 B 各阶段耗时", 15, NAVY, True)
    label(left, 5.59, 3.85, "毫秒", 11, MUTED, align="right")
    titles = ("Base 解析", "Head 解析", "架构拓扑", "影响与 CFG 分析", "离线脱敏导出")
    for j, (text, v) in enumerate(zip(titles, d.ms)):
        y = 3.29 - j*.605
        label(left, .05, y, text, 12.1, STEEL, j == 3)
        length = v / max(d.ms) * 2.64
        left.barh(y, length, height=.294, left=1.61, color=(SKY, SKY, CYAN, BLUE, GREEN)[j])
        label(left, 1.735+length, y, f"{v:.2f} ms", 11.7, NAVY, True)
    label(left, .05, .25, f"核心解析、拓扑与分析 {d.core/1000:.2f} s（<2.2 s） · 含导出 {d.total/1000:.2f} s",
          12.25, BLUE, True)
    label(right, .015, 3.85, "第五章 CI 构建耗时", 15, NAVY, True)
    label(right, 5.57, 3.85, f"-{d.saved:.1f}%  耗时缩短", 13.2, GREEN, True, "right")
    colors = ("#93C5FD", BLUE, CYAN, AMBER)
    for j, item in enumerate(("安装", "编译", "测试", "打包")):
        x = .48+1.25*j
        right.add_patch(Rectangle((x, 3.35), .158, .158, fc=colors[j]))
        label(right, x+.23, 3.423, item, 11.7, STEEL)
    for k, (text, stages) in enumerate(zip(("干净构建", "复用依赖"), d.stages)):
        x, baseline = 1.45+k*2.69, .84
        for part, (s, c) in enumerate(zip(stages, colors)):
            h = s * 1.989 / d.clean
            if s:
                right.bar(x, h, bottom=baseline, width=1.52, color=c)
                if h > .27:
                    label(right, x, baseline+h/2, f"{s:.3f}", 11.5, NAVY if not part else WHITE, True, "center")
            baseline += h
        label(right, x, baseline+.193, f"{sum(stages):.3f} s", 13.1, NAVY, True, "center")
        label(right, x, .63, text, 11.5, STEEL, True, "center")
    label(right, 2.83, .225, f"ZIP {d.zip_size:,} B  ·  SHA-256 100% 一致", 12.4, GREEN, True, "center")
    finish_chart(fig, name)


def make_charts(d):
    CHARTS.mkdir(parents=True, exist_ok=True)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        architecture_chart()
        coverage_chart(d)
        benchmark_chart(d)
    GLYPH_WARNINGS[:] = [str(w.message) for w in caught if re.search("glyph.*missing", str(w.message), re.I)]
    require(not GLYPH_WARNINGS, "缺字告警 " + str(GLYPH_WARNINGS))


# 幻灯片坐标均为英寸。底板包住子项，正文、图注、标签和图片各占一块互斥区域。
def rgb(hex_color):
    return RGBColor.from_string(hex_color[1:])


def rect(slide, x, y, w, h, color=WHITE, edge=BORDER, radius=.12, *, role="底板"):
    kind = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    obj = slide.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    obj.name = f"{role} {obj.shape_id}"
    if radius:
        obj.adjustments[0] = min(.5, radius/min(w, h))
    obj.fill.solid()
    obj.fill.fore_color.rgb = rgb(color)
    if edge:
        obj.line.color.rgb, obj.line.width = rgb(edge), Pt(.85)
    else:
        obj.line.fill.background()
    obj.shadow.inherit = False
    return obj


def rule(slide, x, y, w, h=.012, color=BORDER):
    return rect(slide, x, y, w, h, color, None, 0, role="分隔线")


def set_font(run, size, color, bold):
    f = run.font
    f.name, f.size, f.bold = FONT_NAME, Pt(size), bold
    f.color.rgb = rgb(color)
    props = run._r.get_or_add_rPr()
    props.set("lang", "zh-CN")
    for tag in ("a:ea", "a:cs"):
        font = OxmlElement(tag)
        font.set("typeface", FONT_NAME)
        props.append(font)


def txt(slide, x, y, w, text, size=11, color=STEEL, bold=False,
        align="left", *, height=None, spacing=1.4, bg=None, edge=None, radius=.08):
    """固定行距，不让 Office 的自动缩字掩盖溢出。y 是文字框顶端。"""
    rows = text.split("\n")
    h = height if height is not None else (len(rows) * size * spacing + 1.5) / 72
    if bg:
        shape = rect(slide, x, y, w, h, bg, edge, radius, role="标签")
    else:
        shape = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    shape.name = ("标签 " if bg else "文本 ") + rows[0][:32]
    frame = shape.text_frame
    frame.clear()
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.word_wrap = True
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    frame.margin_left = frame.margin_right = Pt(2 if bg else 0)
    frame.margin_top = frame.margin_bottom = Pt(0)
    for i, line in enumerate(rows):
        p = frame.add_paragraph() if i else frame.paragraphs[0]
        p.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}[align]
        p.space_after = p.space_before = Pt(0)
        p.line_spacing = Pt(round(size*spacing, 2))
        # 中文允许按字折行，拉丁字母尽量保留完整单词。
        pp = p._p.get_or_add_pPr()
        pp.set("eaLnBrk", "1")
        pp.set("latinLnBrk", "0")
        run = p.add_run()
        run.text = line
        set_font(run, size, color, bold)
    return shape


def tag(slide, x, y, w, value, color=BLUE, *, h=.35, size=9.5, dark=False):
    txt(slide, x, y, w, value, size, color, True, "center", height=h,
        bg=SLATE if dark else TINT[color], edge=STEEL if dark else None, radius=h/2)


def picture(slide, path, x, y, w, h):
    with Image.open(path) as im:
        iw, ih = im.size
    ratio = min(w/iw, h/ih)
    pw, ph = ratio*iw, ratio*ih
    obj = slide.shapes.add_picture(str(path), Inches(x+(w-pw)/2), Inches(y+(h-ph)/2),
                                   width=Inches(pw), height=Inches(ph))
    obj.name = path.name
    return obj


def framed(slide, path, x, y, w, h, caption, *, pad=.085, cap=.405, dark=False):
    # 图注独占图外底部一行。嵌入原文件，无缩图、裁切或透明遮罩。
    rect(slide, x, y, w, h, SLATE if dark else WHITE, STEEL if dark else BORDER, .14)
    img = picture(slide, path, x+pad, y+pad, w-2*pad, h-cap-pad)
    img._element.nvPicPr.cNvPr.set("descr", caption)
    txt(slide, x+.08, y+h-cap+.025, w-.16, caption, 9.7, LIGHT if dark else MUTED,
        False, "center", height=cap-.07)


def shot(n):
    path, = SHOTS.glob(f"{n:02d}-*.png")
    return path


def base_slide(pres, dark=False):
    slide = pres.slides.add_slide(pres.slide_layouts[6])
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = rgb(NAVY if dark else PAPER)
    rule(slide, 0, 0, 9.73, .072 if dark else .06, SKY if dark else BLUE)
    rule(slide, 9.73, 0, W-9.73, .072 if dark else .06, AQUA if dark else CYAN)
    return slide


def header(pres, talk, section, takeaway):
    s = base_slide(pres)
    n = len(pres.slides)
    tag(s, M, .275, 1.35, section, h=.395, size=10.1)
    txt(s, 2.025, .20, 9.65, talk[n-1].title, 23, NAVY, True)
    tag(s, 11.855, .275, 1, f"{n:02d} / 14", STEEL, h=.395)
    txt(s, M+.02, .833, CW-.04, takeaway, 11.5, MUTED)
    rule(s, M, 7.038, CW)
    txt(s, M, 7.163, 4, "Impact-Trace-LLM", 8.5, MUTED, True)
    txt(s, 8.25, 7.163, W-M-8.25, f"{section}     /     {n:02d}", 8.5, MUTED, False, "right")
    return s


def stack(slide, x, w, items, y=1.285, bottom=6.87):
    """右侧要点纵排，每项标题后跟一至三行解说。"""
    gap = .108
    h = (bottom-y-(len(items)-1)*gap)/len(items)
    for i, (color, title, body) in enumerate(items):
        start = y+i*(h+gap)
        rect(slide, x, start, w, h)
        rule(slide, x+.176, start+.182, .048, .235, color)
        highlight = color == GREEN and ("→" in title or "%" in title)
        txt(slide, x+.34, start+.118, w-.465, title, 13.25, GREEN if highlight else NAVY, True)
        txt(slide, x+.18, start+.47, w-.34, body, 10.65, STEEL, height=h-.58, spacing=1.47)


def pair_screens(s, first, left, right):
    w = (CW-.17)/2
    for index, text in enumerate((left, right)):
        framed(s, shot(first+index), M+index*(w+.17), 1.265, w, 4.19, text, pad=.065, cap=.39)


def strip(s, columns):
    n = len(columns)
    x, y, h = M, 5.635, 1.23
    rect(s, x, y, CW, h)
    w = CW/n
    for i, (title, body, color) in enumerate(columns):
        x0 = x+i*w
        if i:
            rule(s, x0, y+.23, .012, h-.46)
        txt(s, x0+.085, y+.13, w-.17, title, 13.1, color, True, "center")
        txt(s, x0+.08, y+.485, w-.16, body, 10.5, STEEL, False, "center", height=.59)


def opening(pres, d):
    s = base_slide(pres, True)
    rule(s, .68, .59, .055, .245, AQUA)
    txt(s, .87, .562, 6.5, "软件工程课程答辩     /     产品演示", 11.25, LIGHT, True)
    txt(s, 9, .562, 3.63, "方案 B     /     项目汇报", 11.25, AQUA, True, "right")
    txt(s, .62, 1.62, 7.53, "Impact-Trace-LLM", 43, WHITE, True)
    txt(s, .695, 2.79, 7.38, "基于 LLM 与代码知识图谱的\n软件变更影响与 Git 审阅工作台", 22.5, WHITE, True, spacing=1.53)
    for j, item in enumerate(("三层架构拓扑", "双版流程对照", "调用影响追踪", "双角色审阅")):
        tag(s, .695+j*1.815, 4.37, 1.67, item, AQUA if j % 2 else "#93C5FD",
            h=.48, size=10.8, dark=True)
    framed(s, shot(1), 8.19, 1.65, 4.47, 3.39, "工作台登录入口   ·   开发者与审核者分工协作",
           dark=True, cap=.505, pad=.12)
    rule(s, .69, 5.83, 11.96, .015, STEEL)
    txt(s, .69, 6.11, 7.48, "Python 3.13   /   FastAPI   /   SQLAlchemy 2.x   /   SQLite", 11.5, WHITE, True)
    txt(s, .69, 6.56, 7.48, "Vue 3   /   TypeScript   /   Vite   /   Dagre + SVG", 11.5, LIGHT)
    txt(s, 8.2, 6.11, 4.44, "TinyDB 案例 B     ·     PR #616", 11.5, AQUA, True, "right")
    txt(s, 8.2, 6.56, 4.44, d.pair, 11.5, LIGHT, False, "right")


def motivation(pres, talk):
    s = header(pres, talk, "项目背景", "AI 改完代码后，审核者还要查清影响传到了哪里，以及哪些判断有测试支持。")
    for j, (color, title, text) in enumerate((
        (BLUE, "改动会传到哪些调用方？", "当 update 遇到缺失的文档 ID 时，处理方式变了。\n依赖原先异常分支的 upsert 还能正确插入吗？"),
        (CYAN, "哪些结论值得签字确认？", "一份报告里可能同时有原始要求、模型推测和人工意见。\n如果看不到版本和执行记录，审核者就难以核实结论。"))):
        x = M+j*6.275
        rect(s, x, 1.305, 6.095, 1.8)
        txt(s, x+.23, 1.52, .65, f"0{j+1}", 20, color, True)
        txt(s, x+.95, 1.58, 4.94, title, 16.2, NAVY, True)
        txt(s, x+.24, 2.159, 5.67, text, 11.4, STEEL, spacing=1.55)
    rows = [
        ("审核问题", "只看行级 Diff", "只让 LLM 阅读差异"),
        ("调用影响", "能看见代码增删，还需逐个查找调用者。", "缺少调用图时，容易漏掉未出现在补丁中的调用者。"),
        ("执行路径", "分支和异常处理分散在多处，需要手动还原。", "遇到重复代码块，模型可能给出未经核实的对应关系。"),
        ("测试证据", "新增测试能在补丁中看到，执行结果仍要另查。", "建议补测的场景，可能被误读为已有测试。"),
        ("审阅追溯", "补丁本身没有记录审核意见和测试条件。", "再次生成的解释可能变化，难以还原审核时的依据。"),
    ]
    rect(s, M, 3.34, CW, 3.51)
    for idx, (x, width) in enumerate(((.72, 1.67), (2.55, 4.8), (7.47, 5.23))):
        for i, row in enumerate(rows):
            txt(s, x, 3.415+i*.69, width, row[idx], 12.8 if i == 0 else 10.9,
                (BLUE if idx else NAVY) if not i else (NAVY if not idx else STEEL),
                not i or not idx, height=.56)
    for i in range(4):
        rule(s, .68, 4.03+.69*i, CW-.4)


def panorama(pres, talk, d):
    s = header(pres, talk, "功能全景", "开发者发起分析，审核者核对证据。账号角色和项目权限共同决定每个人能做什么。")
    phases = [
        ("F1–F3", "入口治理", "登录并分配项目\n选择仓库和 Git 版本"),
        ("F4", "结构解析", "解析 Python 与 Kotlin\n建立带源码位置的代码图谱"),
        ("F5–F8", "变更影响", "比较差异、回查调用者\n对照流程图，按需启用 LLM"),
        ("F9–F10", "审阅留痕", "核对覆盖率并追加审核\n重开历史或导出报告"),
    ]
    for i, (ids, title, body) in enumerate(phases):
        x, color = M+3.13*i, (BLUE, CYAN, BLUE, GREEN)[i]
        rect(s, x, 1.3, 2.98, 1.81)
        txt(s, x+.18, 1.475, 1.36, ids, 10.3, color, True)
        if i < 3:
            txt(s, x+2.32, 1.389, .44, "→", 17, color, True, "right")
        txt(s, x+.18, 1.83, 2.56, title, 14.4, NAVY, True)
        txt(s, x+.18, 2.323, 2.65, body, 10.7, STEEL, spacing=1.5)
    rect(s, M, 3.29, CW, 2.375)
    txt(s, .69, 3.443, 3.92, "双层 RBAC 权限矩阵", 13.7, NAVY, True)
    txt(s, 5, 3.474, 7.62, "owner 按 maintainer 授权，viewer 只读。多人项目的 PR 发起人不得自审。", 10, MUTED, False, "right")
    rows = [("操作", "账号角色限制", "项目权限要求"),
            ("分析、导入与 Git 写入", "admin、user、developer 可操作", "维护者或协作者"),
            ("追加审核", "admin、user、reviewer 可操作", "维护者或协作者"),
            ("管理项目及成员", "reviewer 无管理权限", "管理员或项目维护者")]
    for i, values in enumerate(rows):
        if i:
            rule(s, .675, 4.264+.412*(i-1), CW-.39)
        for (x, w), val in zip(((.696, 3.45), (4.44, 4.69), (9.58, 3.04)), values):
            txt(s, x, 3.885+i*.412, w, val, 10.8, BLUE if not i else STEEL, not i)
    rect(s, M, 5.856, CW, 1.005, SLATE, None)
    txt(s, .717, 6.194, 1.72, "方案 B 终版", 13.5, WHITE, True)
    for j, (num, desc) in enumerate((("61", "个 API 路由"), ("14", "张业务表"), ("3", "种模型协议"),
                                    ("5", "种报告格式"), (str(sum(d.passed)), "项平台单测通过"))):
        x = 2.48+j*2.05
        txt(s, x, 5.928, 1.96, num, 18.25, AQUA, True, "center")
        txt(s, x, 6.444, 1.96, desc, 9.5, WHITE, False, "center")


def architecture(pres, talk):
    s = header(pres, talk, "技术架构", "FastAPI 同源提供工作台与 API。固定版本的拓扑和分析报告存入 SQLite，模型服务可选。")
    framed(s, CHARTS/"arch-diagram.png", M, 1.28, 8.58, 5.59,
           "四层系统架构   ·   61 个 /api 路由，加上同源 SPA 入口 GET / 共 62 个路由")
    txt(s, 9.279, 1.31, 3.5, "ADR-0001 的三项取舍", 14, BLUE, True)
    stack(s, 9.25, 3.60, [
        (BLUE, "Cytoscape.js → Dagre + SVG",
         "Dagre 只负责布局，Vue 绘制 SVG。\n减少图形依赖，复用 DOM 样式、\n焦点管理和键盘事件。"),
        (CYAN, "按快照保存图谱",
         "拓扑按项目和 SHA 缓存，分析结果\n以 JSON 存入任务表，省去逐个\n维护节点表与边表的成本。"),
        (GREEN, "单仓构建，同源部署",
         "Node 22 编译前端，Python 3.13\n镜像提供页面和接口。当前单服务\n使用 SQLite，写锁限于进程内。"),
    ], y=1.805)


def algorithms(pres, talk, d):
    s = header(pres, talk, "核心算法", "先在每个版本内找出真实路径，再合并结果。无法可靠配对的节点保留给审核者判断。")
    rows = [
        (BLUE, "分版本反向 BFS 隔离新旧调用路径",
         "从变更方法出发，在 base 和 head 各自反查调用者。\n按符号合并最短路径，等距时优先保留 head 的源码位置。\n这样可以避免把两版的边拼成一条从未存在的路径。",
         "深度上限 3 层，最多 25 项。实际截断时标记为部分完成。"),
        (CYAN, "保留同时改动的调用者，排除同名误报",
         "不再把全部变更方法预先标成已访问，避免漏掉 upsert。\n调用者本身也有变化时，保留 alsoChanged 标记。\n_owned_nodes 跳过内部定义，按实际作用域归属调用。",
         "内部函数调用的是 dict.update，排除 update_multiple 误报。"),
        (AMBER, "双语言控制流图按节点和连线对照",
         "Python AST 和 Kotlin Tree-sitter 生成两版控制流图。\n按符号配对函数，再比较分支、回边和退出路径。\n旧图标红修改与删除，复杂语法折叠后给出提示。",
         f"Table.update 有 {d.ambiguous} 处待确认对应，重复分支留给人工判断。"),
        (GREEN, "模型失败时仍可核对静态证据",
         "三种协议共用锚点校验，过滤非法路径和行号。\n模型调用失败时保留分析结果，报告标记为部分完成。\n写回解释前再次检查审核记录，避免并发覆盖。",
         "已审核的任务拒绝原地解读，返回 HTTP 409。"),
    ]
    for j, (color, title, body, note) in enumerate(rows):
        x, y = M+(j%2)*6.278, 1.28+(j//2)*2.87
        rect(s, x, y, 6.095, 2.703)
        tag(s, x+.207, y+.218, .52, f"0{j+1}", color, h=.38, size=10.2)
        txt(s, x+.88, y+.242, 5.02, title, 13.8, NAVY, True)
        txt(s, x+.225, y+.833, 5.655, body, 11.15, STEEL, spacing=1.64)
        rule(s, x+.22, y+1.997, 5.63)
        txt(s, x+.22, y+2.196, 5.7, note, 10.35, color if color != AMBER else "#995006", True)


def demos(pres, talk, d):
    s = header(pres, talk, "实机演示 ①", "沿导入边或调用边打开源码。在固定提交上选中代码行，就能把问题与批注留在同一处。")
    pair_screens(s, 2, "架构拓扑   ·   查看模块间的导入与调用关系，切换横向或纵向布局",
                 f"代码仓库   ·   {d.head} 的 tinydb/table.py 第 449 行与右侧批注")
    strip(s, [
        ("L1 至 L3 逐层下钻", "模块、子模块、核心文件\n逐层缩小阅读范围", BLUE),
        ("语义边回源", "点击带源码锚点的依赖边\n查看对应的导入或调用位置", CYAN),
        ("固定 SHA 浏览", "高亮指定行，支持 Markdown、\nHTML 与 PDF 预览", BLUE),
        ("行级问答与批注", "右侧抽屉保留当前行上下文\n问答历史按会话和快照筛选", CYAN),
    ])

    s = header(pres, talk, "实机演示 ②", "这次修复改变了缺失文档 ID 的处理逻辑。反查调用者后，唯一确认的直接影响落在 Table.upsert。")
    framed(s, shot(4), M, 1.28, 8.13, 5.59, "影响与总览   ·   分析、模型和审阅状态分别显示，拓扑下方列出受影响的调用者")
    i = d.impact
    a = i["anchor"]
    stack(s, 8.79, 4.06, [
        (BLUE, "PR #616  修复问题 #591", f"{d.pair}\n固定两次提交，对比同一份历史修复。"),
        (GREEN, i["chain"], f"唯一真阳性，距离 {i['distance']}，标注「自身也有改动」。\n{i['revision']} 版 {a['path']} 的 L{a['line']}–L{a['end']}。"),
        (RED, "排除 Table.update_multiple 误报", "第 535 行实际调用 dict.update。\n按作用域剪枝后，这条历史误报已消除。"),
        (AMBER, f"两版共 {d.calls} 条未解析调用", f"解析失败 {d.diag['parseErrorFiles']} 个文件，跳过 {len(d.diag['skippedFiles'])} 个文件。\n诊断保留动态转发等无法确定的调用。"),
    ])

    s = header(pres, talk, "实机演示 ③", f"三个方法的连线都有变化。Table.update 中有 {d.ambiguous} 处对应关系待确认，复杂语法的折叠位置单独提示。")
    pair_screens(s, 5, "前后对照   ·   双图共享缩放，匹配节点联动高亮，按 Enter 返回源码",
                 "旧图标红   ·   直接标出删除和修改，新增逻辑以旁注说明，右侧可批注")
    strip(s, [
        (f"{name}      {d.flow(name)}", "节点 / 边     ·     "+result, c)
        for name, result, c in zip(d.graphs, ("先过滤缺失 ID，再更新", "空列表转入插入分支", "先过滤缺失 ID，再删除"),
                                   (BLUE, CYAN, BLUE))])

    s = header(pres, talk, "实机演示 ④", f"同版报告覆盖了 6 行变更可执行代码中的 5 行。唯一未覆盖的 L{d.missing} 正是 upsert 调用 update 的位置。")
    framed(s, shot(7), M, 1.28, 8.13, 5.59,
           "TinyDB 导入实测   ·   整体行覆盖率 56.0%（352/629），整体分支覆盖率 28.2%（48/170）")
    stack(s, 8.79, 4.06, [
        (GREEN, f"{d.changed}（5/6 行）    版本匹配",
         f"cobertura_xml 报告定位到未覆盖行\ntinydb/table.py L{d.missing} 的 self.update(...)。"),
        (BLUE, "区分五种状态，保留缺失值", "未导入、版本不匹配、不适用、部分匹配、\n版本匹配。缺少指标时不显示虚假的 0%。"),
        (CYAN, f"{d.tests['total']} 条已有测试与模型建议分栏",
         f"含 {d.tests['changedTestCount']} 项新增回归测试和 {d.tests['staticCallTestCount']} 项静态调用关联。\n平台记录均为 not_run，不能据此判定通过。"),
        (AMBER, "支持五种格式，防范 XXE", "Cobertura、JaCoCo、coverage.py、Vitest /\nIstanbul 和自定义 JSON。拒绝 XML 实体声明。"),
    ])

    s = header(pres, talk, "实机演示 ⑤", "开发者保留修改过程，审核者追加意见。审核生效后，重新分析会创建关联任务，原报告保持不变。")
    pair_screens(s, 8, "AI 修改记录   ·   admin 与 reviewer 追加审核，已审报告禁用原地解读",
                 "Git 工作区   ·   在 fix/unique-doc-ids 分支预审工作区，查看实时 Diff 并暂存、提交")
    strip(s, [
        ("原始材料与解读分开", "原始要求、日志、来源和缺失阶段\n与事后生成的模型解读分区显示", BLUE),
        ("四态均须填写 test_notes", "通过、失败、阻塞、未执行\n均标注「手动记录，平台未执行」", CYAN),
        ("审核后冻结", "原地解读返回 HTTP 409\n重试用 parent_task_id 关联", BLUE),
        ("Git 写入保护", "同进程按仓库用 RLock 串行写入\n提交时禁用本地 Git 钩子", CYAN),
    ])


def quality(pres, talk, d):
    s = header(pres, talk, "工程质量", f"平台后端和前端的行覆盖率分别为 {d.rates[0]:.2f}% 和 {d.rates[1]:.2f}%，均高于 {d.limit:.1f}% 课程门禁。分支覆盖率单独报告。")
    rect(s, M, 1.28, 6.27, 5.59)
    txt(s, .694, 1.49, 5.8, "平台自身的行覆盖率与分支覆盖率", 13.6, NAVY, True)
    picture(s, CHARTS/"coverage-chart.png", .56, 1.938, 6.105, 3.872)
    rule(s, .695, 5.98, 5.83)
    txt(s, .59, 6.173, 6.05, f"平台单元测试共 {sum(d.passed)} 项通过，前端覆盖 {d.test_files} 个测试文件。", 10.4, STEEL, True, "center")
    txt(s, .59, 6.50, 6.05, "图中分数为已覆盖数 / 总数，pp 表示百分点。", 9.4, MUTED, False, "center")
    stack(s, 6.914, 3.31, [
        (BLUE, "自包含的端到端测试", "Playwright 使用独立端口 18765，\n临时数据库与 Git 仓库覆盖双角色\n登录、分析、导入及审核操作。"),
        (GREEN, "GitHub Actions 门禁", f"后端 pytest 与前端 Vitest 分别\n统计行覆盖率。任一端低于 {d.limit:g}%，\n该轮检查即失败。"),
        (CYAN, "接口与导出防护", "写请求校验 CSRF，服务端校验\nHost。XML 导入防范 XXE，导出\n遮蔽本机路径与常见凭据。"),
    ])
    rect(s, 10.39, 1.28, 2.463, 5.59)
    rect(s, 10.484, 1.445, 2.276, 4.873, NAVY, STEEL, .182)
    picture(s, shot(10), 10.556, 1.57, 2.132, 4.622)
    txt(s, 10.43, 6.463, 2.38, "390 × 844 窄屏实测", 9.8, MUTED, True, "center")


def performance(pres, talk, d):
    s = header(pres, talk, "实证基准", "左图记录一次 TinyDB 静态分析和离线导出。右图来自独立 CI 环境，第二轮复用依赖，仍重新编译并运行测试。")
    framed(s, CHARTS/"benchmark-chart.png", M, 1.232, CW, 3.955,
           f"两轮各通过 {d.ci_tests} 项前端测试，打包均用时 {d.stages[0][3]:.3f} s。3 个 dist 文件与 ZIP 的 SHA-256 逐一相同。", pad=.045, cap=.35)
    for j, (title, body) in enumerate((
        (f"核心耗时 {d.core/1000:.2f} s，含导出共 {d.total/1000:.2f} s",
         f"两版解析共 {d.parse:.2f} ms，加上拓扑与影响分析共 {d.core:,.2f} ms。\n"
         f"离线导出 JSON 和 Markdown 用时 {d.ms[-1]:.2f} ms，脱敏检查通过。\n"
         f"含导出合计 {d.total:,.2f} ms，不含模型调用和外部测试耗时。"),
        ("第五章独立实验与终版验收",
         "Codex R1 → R3 实现原子回滚与保序去重，定位 D1–D3。\n"
         "PR #6 验证 Vite 补丁后高危项从 1 降至 0，PR #12 验证评审修复。\n"
         "方案 B 前后端契约问题 P1/P2 清零，Playwright 端到端验收通过。"),
    )):
        x = M+j*6.277
        rect(s, x, 5.331, 6.095, 1.56)
        txt(s, x+.18, 5.46, 5.76, title, 13.25, BLUE if not j else CYAN, True)
        txt(s, x+.18, 5.88, 5.77, body, 10.6, STEEL, spacing=1.47)


def roadmap(pres, talk, d):
    s = header(pres, talk, "边界与规划", "动态转发和外部测试需要额外证据。后续工作依照可复现的样例、明确的使用需求和实测瓶颈安排。")
    for j, heading in enumerate(("明确边界与诚实披露", "分阶段演进路线图")):
        x = M+j*6.278
        rect(s, x, 1.285, 6.095, 5.58)
        txt(s, x+.251, 1.524, 5.55, heading, 15.2, NAVY, True)
        rule(s, x+.255, 2.073, 5.565)
    for i, (title, body) in enumerate((
        ("动态转发可能漏报",
         f"TinyDB.__getattr__ 在运行时转发调用。两版共 {d.calls} 条未解析调用，\n其中包含动态转发，无法确认的边不纳入影响图。"),
        ("目标仓库测试由外部环境执行",
         "平台提供静态测试线索，按提交接收覆盖率报告。\n执行条件、观察结果和未执行原因由审核者填写。"),
        ("本次交付范围",
         "未纳入 E3 误漏报反馈、E4 历史对比、FR-23 自动多场景活动图、\nTypeScript / JavaScript 解析及外部 PR 同步与 Webhook。"),
    )):
        y = 2.32+i*1.46
        txt(s, .74, y, 5.535, title, 13.2, AMBER if not i else STEEL, True)
        txt(s, .74, y+.429, 5.62, body, 10.7, STEEL, spacing=1.55)
    for i, (title, body, color) in enumerate((
        ("有标注与跨任务需求时，补足评估依据",
         "明确标注任务和评价分母后，再记录误报与遗漏。\n需要跨任务跟踪时，先对齐版本、配置和实体身份。\n重复解析成为瓶颈后，验证增量结果与全量结果一致。", BLUE),
        ("有固定样例和团队需求时，扩展集成",
         "具备固定语法样例后，评估 TS / JS 解析。\n明确跨函数场景入口与分支后，评估自动活动图。\n需要接入托管平台事件时，先确定授权和版本映射。", CYAN),
    )):
        y = 2.312+i*2.07
        tag(s, 7, y, .602, f"P{i+1}", color, h=.375, size=10.5)
        txt(s, 7.75, y+.015, 4.93, title, 13.2, NAVY, True)
        txt(s, 7.015, y+.548, 5.58, body, 11.05, STEEL, spacing=1.59)
    txt(s, 7.02, 6.405, 5.56, "P1、P2 为建议评估顺序，具体排期取决于触发条件。", 9.65, MUTED)


def closing(pres, d):
    s = base_slide(pres, True)
    txt(s, .625, .512, 6.6, "Impact-Trace-LLM    /    项目总结", 12, AQUA, True)
    txt(s, 10.5, .512, 2.16, "14 / 14", 11, LIGHT, True, "right")
    txt(s, .598, 1.085, 12.09, "一次代码修改，留下可复查的审阅依据", 28, WHITE, True)
    items = [
        ("静态分析与代码图谱", "两版调用图独立追踪，控制流变化可回源。\n案例 B 从 upsert 追到未覆盖的 L598。"),
        ("开发与审核分工", "原始记录、模型建议和人工意见分别保存。\n审核后冻结原报告，关联重试保留历史。"),
        ("高覆盖与可复现交付", f"后端 {d.rates[0]:.2f}%，前端 {d.rates[1]:.2f}%。\n两轮构建的 3 个文件与 ZIP 哈希均相同。")
    ]
    for i, (title, body) in enumerate(items):
        x = .63+i*4.08
        rect(s, x, 2.19, 3.91, 1.737, SLATE, STEEL)
        txt(s, x+.19, 2.42, 3.55, title, 14, AQUA if i == 1 else "#93C5FD", True)
        txt(s, x+.19, 3.015, 3.55, body, 10.55, WHITE, spacing=1.59)
    rect(s, .63, 4.17, 12.068, 1.227, SLATE, STEEL)
    for j, (label_text, command) in enumerate((
        ("部署工作台", "docker compose up -d --build"),
        ("归档已复核提交", "git archive --format=zip --prefix=Impact-Trace-LLM/ --output=../Impact-Trace-LLM.zip HEAD"),
    )):
        y = 4.365+.524*j
        txt(s, .858, y, 1.674, label_text, 10.8, AQUA, True)
        txt(s, 2.637, y-.019, 9.86, command, 11.25, WHITE, True)
    txt(s, .653, 5.558, 11.95, "归档前核对 HEAD 中的文档与许可，确认本机凭据、数据库及生成目录未被跟踪。", 9.8, LIGHT)
    rule(s, .64, 6.065, 12.03, .013, STEEL)
    txt(s, .646, 6.508, 7.18, "github.com/Flysky701/Impact-Trace-LLM    ·    MIT License", 11.5, LIGHT)
    txt(s, 8.085, 6.274, 4.6, "谢谢大家    Q&A", 24, WHITE, True, "right")


@dataclass(frozen=True)
class Speech:
    title: str
    seconds: int
    cue: str
    key: str
    text: str
    bridge: str
    source: str


def speeches(d):
    design = "docs/architecture.md、docs/adr/0001-mvp-technology.md"
    case = "docs/demo-scenario.md、tinydb-benchmark.json"
    proof = "docs/verification-evidence.md"
    return [
        Speech("Impact-Trace-LLM", 20,
               "停留在项目名和登录入口，点出右下角的真实案例。",
               "今天追踪一次修复，看审核者怎样判断它能否合并。",
               "各位老师好。假设 AI 修改了一个更新函数，让它跳过不存在的文档编号。这听起来很合理，可原来靠捕获异常做判断的调用方怎么办？今天我用 TinyDB 的一次真实修复，演示这套工作台怎样帮审核者找到答案。",
               "我们先把审核者面前的难题拆开。", "README.md、01-login.png、docs/demo-scenario.md"),
        Speech("项目背景与核心痛点", 33,
               "先读左右两个问题，再沿表格扫过调用、路径、测试和历史四行。",
               "审核者要找到受影响的调用者，也要核实每条测试结论的依据。",
               "开发者交给我一份补丁，我可以很快看出哪几行变了，但还得翻遍调用方，确认谁依赖原来的行为。遇到分支和异常处理，几段分散的差异还要在脑子里拼成一条执行路径。"
               "如果请模型总结，它可能建议我们补一项测试。几天后再打开报告，另一个人还得弄清楚，这项测试原本就有吗，谁跑过，针对哪次提交？这就是影响难追踪、审阅记录也难核实的原因。",
               "所以我们按两个人实际交接工作的顺序来设计产品。", "README.md、docs/demo-scenario.md"),
        Speech("系统定位与功能全景", 36,
               "从左到右走一遍四阶段，再用矩阵交叉说明开发者和审核者的权限。",
               "十项功能围绕同一次变更组织，账号与项目两层权限同时生效。",
               "工作台把十项核心功能分成四段。先登录并选定项目和版本，接着解析代码，把模块、文件和函数关系画出来。开发者发起比较，查看流程变化和受影响的调用者，需要时再请模型解释。最后，审核者核对覆盖率，写下测试情况，保存结论。"
               "中间这张表要横着读。比如开发者即使是项目维护者，也不能提交审核。审核者可以追加意见，却不能替开发者写入 Git。只有查看权限的成员可以读历史，不能改共享数据。",
               "这几步怎样共用同一份版本证据？", "docs/requirements.md、"+proof),
        Speech("系统总体架构与技术演进", 39,
               "沿四层架构自上而下说明数据流，再看右侧三项技术决定。",
               "后端确定版本和图的含义，前端布局并展示。图和任务按快照保存。",
               "最上层是浏览器里的工作台。用户选中两个版本后，服务端先检查项目权限，再把版本解析成确定的提交。静态引擎分别读出两份代码，生成调用关系和控制流图。模型解读与覆盖率导入都可以稍后补充。"
               "这里有三项工程取舍。后端已经确定了节点和连线的含义，前端只需要布局，所以改用 Dagre，配合 SVG 复用页面的焦点和键盘事件。审核时通常整份读取报告，直接保存图谱快照就够用。前端编译以后由同一个服务提供页面和接口，部署也简单一些。",
               "下面看最容易误判的调用关系。", design),
        Speech("核心分析算法与工程突破", 46,
               "先看上排的路径隔离与作用域，再看下排的流程对齐和失败降级。",
               "两版独立反查，保留自身也改动的调用者，排除内部函数的同名误报。",
               "假设甲只在旧版调用乙，乙只在新版调用丙。先把两版的边合在一起，就会凭空出现甲到丙的路径。我们在两个版本里分别做反向广度优先搜索，最后才合并结果。每次最多向上找三层，保留二十五个受影响符号，实际截断时给出提示。"
               "另一个细节是，调用者自己也可能被修改。如果一开始就把所有改过的方法标成已访问，就会把它漏掉。反过来，内部函数里的同名调用也不能随便算给外层。流程图同样保留不确定的对应关系。模型如果返回了无效行号，系统会过滤引用。即使解读失败，源码和静态结果依然可查。",
               "我们切到实际界面，从一条依赖边开始。", design+"、"+case),
        Speech("三层架构拓扑与多格式源码浏览", 33,
               "先指左侧语义边，再指右图版本选择器、L449 高亮与批注抽屉。",
               f"拓扑用来找方向，切到 {d.head} 后用第 449 行固定讨论位置。",
               "左图是结构浏览。先看模块之间的依赖，再展开子模块，最后进入核心文件。边上的文字区分了导入和调用。图太宽时可以切换布局，也可以放大局部。带源码位置的边能够直接打开对应文件。"
               f"右图切到了这次修复的目标提交。看高亮的第 449 行，它先把已更新编号的列表初始化为空。我们可以就在这里追问，全部编号都缺失时会返回什么，并把问题作为批注留下来。仓库里的说明文档和 PDF 也能直接预览。",
               "接着看谁会用到这个返回值。", "02-topology-overview.png、03-code-explorer.png、docs/architecture.md"),
        Speech("TinyDB 案例 B 的变更影响追踪", 48,
               "核对 PR #616 和双提交，指向拓扑下方的「自身也有改动」，最后看诊断数字。",
               "影响方向从 update 指向 upsert。实际源码里，是 upsert 调用 update。",
               "这是 TinyDB 的第 616 号合并请求，修复了第 591 号问题。旧代码遇到缺失编号可能中途抛错，前面的文档却已经更新了。新版先筛出存在的编号，再统一执行操作。"
               "请看拓扑下面这条影响链。箭头从被修改的 update 指向它的调用者 upsert，读源码时方向刚好相反。新版第五百九十八行就是直接调用点。调用者这次也改了，所以界面特意标注自身也有改动。"
               "还有一个名字很像的方法曾经被误报。回到第五百三十五行就能看到，内部函数更新的是字典。区分作用域后，这条误报消失了。两版中还有一千三百四十四条调用没有静态解析出来，所以只能说当前确认了一条直接影响。",
               "这条影响究竟改变了哪条执行路径？", case+"、04-tinydb-impact.png"),
        Speech("前后流程图 Diff 与旧图标红", 41,
               "左图看同步缩放与待确认提示，右图看删除和修改，再横读底部三组节点数与边数。",
               f"三个函数都改了连线，{d.ambiguous} 处待确认说明存在重复分支。",
               "左侧把新旧控制流图并排展开。缩放一边，另一边同步变化。悬停在已配对的节点上，可以找到另一版对应的节点，按回车就能打开源码。右侧切到旧图标红，删除和修改的位置更醒目。"
               f"底下三个方法的连线都发生了变化。最值得看的是 upsert，它删掉了原先捕获异常的处理，改为检查返回的列表。列表为空时，才会进入插入分支。"
               f"再看左图上方，update 有 {d.ambiguous} 处对应关系待确认。几个分支里重复出现了相同代码，系统把歧义和折叠位置标出来，留给人判断。",
               "路径看明白了，再查测试有没有走到这里。", case+"、05-flow-diff-compare.png、06-flow-diff-old-marked.png"),
        Speech("检查指标与覆盖率报告导入", 49,
               "依次指向版本匹配、5/6、L598、下方左右分栏。强调外部执行与静态线索的区别。",
               f"目标仓库变更行覆盖率 {d.changed}，未覆盖的 L598 正好落在已确认的调用链上。",
               "先看左上角的绿色标记。这份外部测试报告与目标提交匹配，才可以用来核对这次修改。报告中有六行变更可执行代码，实际覆盖五行，覆盖率是百分之八十三点三。旁边两个比例分别统计整份报告的行和分支，分母不同。"
               "点开唯一没覆盖的第五百九十八行，正好是刚才那一次调用。审核者现在可以提出一个具体的补测要求，给一组全部缺失的编号，检查更新返回空列表以后，插入分支能不能按预期工作。"
               "下面的两栏也很重要。仓库里静态找到二十五项测试，包括五项新增回归测试，平台都没有运行。模型建议单独列在右边。报告缺失或者版本不对时，系统会说明原因，保留空值。这样就能区分还没有数据和确实一行都没有覆盖。",
               "接下来把补测意见和判断依据一起留下来。", "07-checks-coverage.png（导入后）、"+case+"（静态线索）"),
        Speech("AI 修改记录、双角色审阅与 Git 工作区", 45,
               "说明换到重复 ID 的独立示例。先看左侧原始记录和追加审核，再看右侧工作区。",
               "已审核的分析内容不可原地改写，重试创建新任务，人工记录始终标明来源。",
               "这里换到另一个例子，要求重复的文档编号只处理一次。左图上方保存原始要求、操作记录、材料来源，还明确注明哪些阶段缺了记录。后来生成的模型解释单独保存，避免事后推测混进原始日志。"
               "下面有管理员和审核者追加的意见。无论测试通过、失败、阻塞，还是没有执行，都要写说明。页面和导出同时标明这是人工记录，平台没有代跑。"
               "审核以后，再要求模型覆盖原来的解释，接口会返回四零九。要重算就创建关联任务。右图是开发者的工作区，可以预审、查看差异、暂存并提交。同一进程内按仓库串行写入，提交时禁用本地钩子。",
               "工作台自身的这些行为，怎样验证？", "08-ai-change-and-review.png、09-git-and-admin.png、docs/architecture.md"),
        Speech("自动化测试、覆盖率门禁与移动端适配", 37,
               "沿红线对照蓝柱，再解释青柱，最后展示右侧手机中的纵向拓扑。",
               f"平台两端分别越过 {d.limit:g}% 行覆盖率门禁，窄屏验收独立运行。",
               f"现在换一个统计对象，左图只看工作台自身的代码。蓝柱是行覆盖率，后端通过 {d.passed[0]} 项测试，覆盖率为 {d.rates[0]:.2f}%。前端在 {d.test_files} 个文件中通过 {d.passed[1]} 项，覆盖率为 {d.rates[1]:.2f}%。两端各自都要达到百分之七十五。青柱是分支覆盖率，单独报告。"
               "单测之外，我们用独立端口、临时数据库和临时仓库启动浏览器验收。开发者发起分析后，换审核者登录，走完导入和审核流程。右边是宽三百九十像素的实机截图，拓扑可以纵向展开。",
               "除了功能正确，我们也记录了耗时和构建结果。", proof+"、coverage-gate.json、10-mobile-responsive.png"),
        Speech("实证性能基准与工程迭代", 55,
               "先读左图的核心耗时与含导出总耗时，再看右图的安装阶段。最后说明独立实验与主仓的关系。",
               "核心分析与含导出要分开计时。构建复用依赖后耗时缩短，产物相同。",
               f"左图记录了一次固定案例的实测。两版解析合计约零点八八秒，加上拓扑和影响分析，核心用时 {d.core/1000:.2f} 秒。再算上两种格式的脱敏导出，全程是 {d.total/1000:.2f} 秒。低于二点二秒的说法只适用于核心步骤。"
               f"右图是第五章的独立构建实验。第二轮省掉了安装，仍然重新编译和测试，耗时缩短 {d.saved:.1f}%。两轮各通过三十九项测试，三个构建文件和压缩包的哈希逐一相同。"
               "另一次独立实验里，Codex 分三轮改进批量便签，先解决整批回滚，再处理重复编号的顺序和计数。我们还定位了三个缺陷，核对了重构前后的输出。依赖补丁消除了审计中的一项高危问题，评审发现的行号异常也在独立分支上修复并验证。工作台终版修复了前后端契约问题，并完成端到端验收。",
               "这些结果都需要说明适用范围。", case+"、tmp/chapter5-completion/metrics.json、"+proof+"、契约修复提交 32b8b2d"),
        Speech("已知局限与后续规划", 35,
               "先指出动态转发，再按右侧 P1、P2 说明触发条件。这里的顺序是建议。",
               "保留静态分析的未知项，按有无评价数据和实际需求决定后续投入。",
               "回到开头的例子。在 TinyDB 里，数据库对象会把一部分调用动态转给默认表。静态分析无法可靠判断运行时的接收者，因此报告保留未解析记录。要判断漏掉了多少，需要有标注样本和明确的评价分母。"
               "我建议第一阶段先在有标注任务时收集误报和遗漏，有跨任务需要时再做历史对比。第二阶段等语法样例和团队需求明确，再评估新语言、跨函数活动图和外部平台接入。目标仓测试仍放在外部受控环境执行。",
               "最后回到审核者要做的决定。", "docs/roadmap.md、docs/demo-scenario.md"),
        Speech("总结与 Q&A", 23,
               "回指第 598 行，停在仓库和两条命令上。结束后保留本页供提问。",
               "审核者能指出具体的风险行、缺失的测试和判断所依据的版本。",
               "如果现在由我审核这次修改，我会请开发者补测第五百九十八行，确认全部编号缺失时确实会插入。这个要求有调用关系、有代码位置，也有覆盖率依据。补测后，下一位审核者还可以重开原报告，看到我们当时为什么做出这个判断。",
               "屏幕上保留了部署命令、源码归档命令和仓库地址。谢谢各位老师，欢迎提问。", "README.md、LICENSE、07-checks-coverage.png"),
    ]


def qa(d):
    return [
        ("为什么不直接让 LLM 阅读全仓 Diff？",
         "补丁未必包含依赖旧行为的调用方。即使把上下文补齐，也需要可重复核对的版本、路径和行号。工作台先按版本解析调用图和控制流，再选择是否生成解释。模型不可用时，审核者仍能查源码、审核和导出。锚点校验可以剔除无效位置，语义正确性还要人工判断。"),
        ("如何判断 TinyDB.__getattr__ 带来的误报和漏报？",
         f"`tinydb/database.py` 的 L251–L255 会把部分调用转发给默认表。静态图无法确认运行时接收者，所以保留诊断。{d.calls} 是两版未解析调用的总数，明细最多显示 50 条，不能把总数当成漏报数。案例中 L598 是已确认真阳性，L535 则是已排除的同名误报。要计算精确率和召回率，还得先准备标注集。"),
        ("为什么放弃 Cytoscape.js，选择 Dagre + SVG？",
         "项目已在后端确定节点类型、连线含义和匹配关系。Dagre 负责布局，Vue 渲染 SVG，标签、旁注、点击和键盘焦点能复用页面的 DOM 与样式。这样减少了需要维护的图形交互代码。ADR 没有量化包体差值，大图成本目前通过分层下钻控制。"),
        ("为什么不在平台里直接运行目标仓库的测试？",
         "不同仓库的依赖、测试服务和执行权限不同。当前工作台没有为任意仓库提供隔离执行环境。由外部 CI 在确定的提交上运行，再导入带版本的报告，更容易确认执行条件。案例 B 的 5 项 `changed_test` 和 20 项 `static_call` 都标为 `not_run`，外部覆盖率不能倒推出这 25 项全部运行过。"),
        ("已有审核后为何返回 409？直接覆盖解释有什么问题？",
         "原审核针对的是当时的报告。覆盖解释会改变审核意见所指的内容。接口在调用模型前检查一次，写回时再做条件更新。期间如果有人追加审核，写回也会失败。重试会重新解析输入引用，通过 `parent_task_id` 关联新旧任务，旧审核留在原任务。后续导入的覆盖率独立聚合。"),
        (f"后端 {d.rates[0]:.2f}%、前端 {d.rates[1]:.2f}% 和目标仓 {d.changed} 有什么区别？",
         f"前两项分别以平台 `app/` 与 `src/` 为分母，要求各自达到 {d.limit:.1f}%。第三项只统计 TinyDB 在目标提交上的变更可执行行，覆盖 5/6。该外部报告的整体行覆盖率为 56.0%（352/629），分支为 28.2%（48/170）。未导入时指标为空，不能填成零。"),
        ("第五章 Codex 受控实验和工作台主仓是什么关系？",
         "实验从 `ab9b07e` 开始。R1 逐条提交，遇错会留下部分修改。R2 用单事务保障原子回滚，但重复 ID 会误报 404。R3 按首次出现顺序去重，以唯一 ID 计数。D1、D2、D3 分别定位赋值反转、提前提交和计数分母错误。抽取 `_flow_comparisons` 后，同一输入的输出 SHA-256 一致。实验提交 `e2626938…` 保存在独立归档，批量接口不计入主仓的 61 个 API。"),
        ("性能和依赖升级结果能否推广到其他仓库？",
         f"这是固定案例的一次测量，不是线上延迟承诺。核心 {d.core:,.2f} ms，另加离线导出 {d.ms[-1]:.2f} ms。构建对比来自第五章 CI，依赖安装、编译、测试、打包依次为 "
         + " / ".join(f"{v:.3f}" for v in d.stages[0]) + " 秒，第二轮为 "
         + " / ".join(f"{v:.3f}" for v in d.stages[1])
         + " 秒。Dependabot PR #6 验证了 Vite 7.3.6 到 7.3.8 的补丁，高危项由 1 降为 0，仍有 8 项中危。验证 PR #12 修复行号异常，57 项后端测试通过。验证通过与正式合并是两个环节。"),
    ]


def clock(seconds):
    return f"{seconds//60:02d}:{seconds%60:02d}"


def speech_size(talk):
    return len(re.sub(r"\s+", "", "".join(t.text+t.bridge for t in talk)))


def write_script(talk, d):
    out = ["# Impact-Trace-LLM 项目汇报讲稿", "", "## 总览与时间分配", "",
           f"全程 **9 分钟（540 秒）**，共 14 页。口播与过渡共 {speech_size(talk):,} 字符，含标点，不计空白和操作提示。答辩问答另计。", "",
           "主线围绕一个审核决定展开。TinyDB 跳过缺失编号后，调用者会走哪条路径，已有测试是否覆盖了关键调用？第 10 页切换到重复编号的独立示例，第 12 页另讲第五章受控实验。", "",
           "| 页码 | 画面主题 | 建议时长 | 累计时间段 |", "| ---: | --- | ---: | :---: |"]
    elapsed = 0
    for n, t in enumerate(talk, 1):
        out.append(f"| {n:02d} | {t.title} | {t.seconds} 秒 | {clock(elapsed)}–{clock(elapsed+t.seconds)} |")
        elapsed += t.seconds
    out.extend(["| | **合计** | **540 秒** | **09:00** |", "", "## 逐页讲稿"])
    for n, t in enumerate(talk, 1):
        out.extend(["", f"### 第 {n} 页　{t.title}", "", f"**建议时长**　{t.seconds} 秒", "",
                    "**画面看点/操作节奏**　"+t.cue, "", "**完整口播文稿**", "", t.text, "",
                    "**过渡衔接句**　"+t.bridge])
    out.extend(["", "## 常见答辩 Q&A 应对预案"])
    for n, (q, a) in enumerate(qa(d), 1):
        out.extend(["", f"### {n}. {q}", "", a])
    out.extend(["", "## 现场备查", "",
                f"- 案例 B 的完整提交为 `{d.bench['case']['baseSha']}` → `{d.bench['case']['headSha']}`，对应 PR #616，Fixes #591。",
                "- [基准 JSON](generated/ppt-assets/tinydb-benchmark.json) 记录导入前状态。第 9 页来自[同版 Cobertura 导入截图](generated/ppt-assets/screenshots/07-checks-coverage.png)。",
                "- [课程门禁](generated/ppt-assets/coverage-gate.json) 与[主仓验收表](../docs/verification-evidence.md)记录平台自身的覆盖率。[第五章数据](../tmp/chapter5-completion/metrics.json)单独统计构建与审计。",
                "- 调用链的关键字段为 `distance=1`、`alsoChanged=True`、`revision=\"head\"`，锚点为 `tinydb/table.py:L566-L606`。三个变更方法的 `hasEdgeChanges` 均为真。",
                "- 契约初审针对 `d785cf8`，列出 P1、P2 各 5 项。终版修复见 `32b8b2d`。这里的 P1/P2 缺陷等级与第 13 页建议的规划顺序含义不同。",
                "- [演示步骤与实验记录](../docs/demo-scenario.md)、[架构决策](../docs/adr/0001-mvp-technology.md)、[路线图](../docs/roadmap.md)和[交付说明](../README.md)可供追问时核对。跨机部署应配置 `IMPACT_PUBLIC_URL`，归档前检查所选提交。"])
    SCRIPT.write_text("\n".join(out)+"\n", encoding="utf-8", newline="\n")


def build_ppt(d, talk):
    p = Presentation()
    p.slide_width, p.slide_height = Inches(W), Inches(H)
    p.core_properties.title = "Impact-Trace-LLM 项目汇报"
    p.core_properties.subject = "基于 LLM 与代码知识图谱的软件变更影响与 Git 审阅工作台"
    p.core_properties.author = "Impact-Trace-LLM"
    p.core_properties.language = "zh-CN"
    p.core_properties.comments = ""
    p._element.set("autoCompressPictures", "0")
    opening(p, d)
    motivation(p, talk)
    panorama(p, talk, d)
    architecture(p, talk)
    algorithms(p, talk, d)
    demos(p, talk, d)
    quality(p, talk, d)
    performance(p, talk, d)
    roadmap(p, talk, d)
    closing(p, d)
    elapsed = 0
    for slide, t in zip(p.slides, talk, strict=True):
        slide.notes_slide.notes_text_frame.text = (
            f"建议 {t.seconds} 秒  ·  {clock(elapsed)}–{clock(elapsed+t.seconds)}\n"
            f"{t.key}\n{t.cue}\n衔接　{t.bridge}\n依据　{t.source}")
        for paragraph in slide.notes_slide.notes_text_frame.paragraphs:
            for run in paragraph.runs:
                set_font(run, 12, NAVY, False)
        elapsed += t.seconds
    # 固定 ZIP 元数据，重建时不因当前时间改变演示文稿；不落地临时包。
    original = io.BytesIO()
    p.save(original)
    with ZipFile(original) as source, ZipFile(PPT, "w", ZIP_DEFLATED) as dest:
        for entry in source.namelist():
            info = ZipInfo(entry, (2026, 12, 29, 0, 0, 0))
            dest.writestr(info, source.read(entry), compress_type=ZIP_DEFLATED)


@lru_cache(maxsize=64)
def measure_font(points, bold):
    # 8 倍采样，缩小到点。Pillow 用真实中文字形、数字、英文与标点的前进宽度。
    return ImageFont.truetype(str(BOLD if bold else REGULAR), round(points * 8))


def measure_frame(obj):
    tf = obj.text_frame
    usable = (obj.width-tf.margin_left-tf.margin_right) / 12700
    needed = (tf.margin_top+tf.margin_bottom) / 12700
    lines = 0
    for p in tf.paragraphs:
        ink, line_width, n = 0, 0, 1
        for run in p.runs:
            f = measure_font(run.font.size.pt, bool(run.font.bold))
            ink = max(ink, sum(f.getmetrics())/8)
            for token in re.findall(r"[A-Za-z0-9_]+(?:[./-][A-Za-z0-9_]+)*|.", run.text):
                advance = f.getlength(token)/8
                if advance > usable:
                    raise ValueError(f"单词超宽 {token}")
                if line_width + advance > usable:
                    n += 1
                    line_width = 0
                line_width += advance
        space = p.line_spacing
        leading = space.pt if hasattr(space, "pt") else ink*(space or 1)
        needed += max(ink, leading) + (n-1)*leading
        needed += ((p.space_before or 0) + (p.space_after or 0))/12700
        lines += n
    return needed, lines


def overlaps(a, b):
    return (max(a.left, b.left) < min(a.left+a.width, b.left+b.width)
            and max(a.top, b.top) < min(a.top+a.height, b.top+b.height))


def contains(a, b):
    return (a.left <= b.left and a.top <= b.top and a.left+a.width >= b.left+b.width
            and a.top+a.height >= b.top+b.height)


def verify_presentation(pptx_path):
    """重新打开已落盘的 PPTX，检查媒体内容、文字、备注、几何关系和配套讲稿。"""
    deck = Presentation(pptx_path)
    errors, charts, seen, pages = [], {}, [], []
    marker = re.compile(r"\b(?:TODO|TBD|Lorem|FIXME|placeholder)\b|单击此处|点击添加|待填写", re.I)
    max_ratio, comparisons, num_text, num_shapes = 0, 0, 0, 0

    def check(test, msg):
        if not test:
            errors.append(msg)

    width, height = deck.slide_width, deck.slide_height
    check(len(deck.slides) == 14, "页数应为 14")
    check((width, height) == (Inches(W), Inches(H)), "幻灯片尺寸错误")
    check(not GLYPH_WARNINGS, "中文缺字 " + str(GLYPH_WARNINGS))
    for name, inches in CHART_SIZES.items():
        try:
            with Image.open(CHARTS / name) as im:
                dpi = im.info.get("dpi", (0, 0))
                contrast = ImageStat.Stat(im.convert("L")).stddev[0]
                charts[name] = dict(pixels=im.size, dpi=[round(v, 2) for v in dpi],
                                    stddev=round(contrast, 2))
                check(im.format == "PNG" and im.size == tuple(round(v*DPI) for v in inches),
                      name+" 格式或像素不足")
                check(all(abs(v-DPI) < .1 for v in dpi), name+" 不是 300 DPI")
                check(contrast > 8, name+" 图像近似空白")
        except OSError as exc:
            errors.append(f"{name} 文件无效 {exc}")
    notes_durations = []
    expected = {1: [shot(1)], 4: [CHARTS/"arch-diagram.png"], 6: [shot(2), shot(3)],
                7: [shot(4)], 8: [shot(5), shot(6)], 9: [shot(7)], 10: [shot(8), shot(9)],
                11: [CHARTS/"coverage-chart.png", shot(10)], 12: [CHARTS/"benchmark-chart.png"]}
    for n, slide in enumerate(deck.slides, 1):
        prefix = f"第 {n} 页 "
        before = len(errors)
        notes = slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ""
        time = re.search(r"建议 (\d+) 秒", notes)
        check(time and len(notes.splitlines()) >= 3 and not marker.search(notes), prefix+"备注不完整")
        notes_durations.append(int(time[1]) if time else 0)
        shapes = list(slide.shapes)
        num_shapes += len(shapes)
        texts, pics, plates = [], [], set()
        for obj in shapes:
            name = prefix+obj.name
            check(0 <= obj.left <= obj.left+obj.width <= width and
                  0 <= obj.top <= obj.top+obj.height <= height, name+" 越界")
            if obj.shape_type == MSO_SHAPE_TYPE.PICTURE:
                pics.append(obj.name)
                seen.append(obj.name)
                with Image.open(io.BytesIO(obj.image.blob)) as im:
                    iw, ih = im.size
                ratio_error = abs((obj.width/obj.height)/(iw/ih)-1)
                max_ratio = max(max_ratio, ratio_error)
                check(ratio_error < .005, name+f" 宽高比误差 {ratio_error:.4%}")
                check(not any((obj.crop_top, obj.crop_bottom, obj.crop_left, obj.crop_right)),
                      name+" 发生裁切")
                src = next((path for path in expected.get(n, []) if path.name == obj.name), None)
                check(src and src.is_file() and src.read_bytes() == obj.image.blob, name+" 与原图不符")
            elif obj.has_text_frame and obj.text.strip():
                texts.append(obj.text)
                check(not marker.search(obj.text), name+" 含占位文字")
                try:
                    points, lines = measure_frame(obj)
                    check(points <= obj.height.pt+.05,
                          f"{name} 预计折成 {lines} 行，需 {points:.1f} pt，实际 {obj.height.pt:.1f} pt")
                except (ValueError, AttributeError) as exc:
                    errors.append(f"{name} 字体或行宽无效 {exc}")
            elif obj.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE and obj.name.startswith(("底板 ", "分隔线 ")):
                if obj.name.startswith("底板 "):
                    plates.add(obj.shape_id)
            else:
                errors.append(name+" 空文本框或未识别的占位符")
        num_text += len(texts)
        check(pics == [f.name for f in expected.get(n, [])], prefix+" 图片编排与原始清单不一致")
        for a, b in combinations(shapes, 2):
            comparisons += 1
            if not overlaps(a, b):
                continue
            # 仅允许位于下方的空底板完整包含前景。文字标签也按有内容的形状处理。
            if a.shape_id in plates and contains(a, b):
                continue
            errors.append(prefix+f"形状重叠 {a.name} / {b.name}")
        pages.append(dict(page=n, text=len(texts), images=len(pics), seconds=notes_durations[-1],
                          errors=len(errors)-before))
    check(len(seen) == 13 and len(set(seen)) == 13, "须完整嵌入 10 张实机截图和 3 张图表")
    doc = SCRIPT.read_text(encoding="utf-8")
    durations = list(map(int, re.findall(r"\*\*建议时长\*\*\s*(\d+) 秒", doc)))
    passages = re.findall(r"\*\*完整口播文稿\*\*\s+(.+?)\n\n\*\*过渡衔接句\*\*\s+([^\n]+)", doc, re.S)
    characters = len(re.sub(r"\s+", "", "".join(a+b for a, b in passages)))
    check(durations == notes_durations and sum(durations) == 540, "时间表与备注不一致或总计不是 540 秒")
    check(len(passages) == 14 and 2700 <= characters <= 3200 and not marker.search(doc), "讲稿篇幅或内容异常")
    report = dict(result="FAIL" if errors else "PASS", slide_count=len(deck.slides),
                  inches=[round(width.inches, 3), round(height.inches, 3)], font=FONT_NAME, glyph_warnings=len(GLYPH_WARNINGS),
                  images=len(seen), max_ratio_error_percent=round(max_ratio*100, 7),
                  text_frames=num_text, shapes=num_shapes, pairs_checked=comparisons, charts=charts,
                  spoken_characters=characters, seconds=sum(durations), slides=pages, errors=errors)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    require(not errors, f"质量检查发现 {len(errors)} 个问题，详见上方报告")
    return report


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    data = Evidence()
    talk = speeches(data)
    make_charts(data)
    build_ppt(data, talk)
    write_script(talk, data)
    verify_presentation(PPT)


if __name__ == "__main__":
    main()
