"""本地重建 14 页汇报和配套讲稿。入口只写 3 张 v2 配图、PPTX 和 Markdown。
运行 python -B scripts/build_presentation.py。验收 JSON 仅写标准输出。
"""
from __future__ import annotations

import hashlib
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
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo

from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont, ImageStat
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
ASSETS = REPORTS / "generated/ppt-assets"
CHARTS, SHOTS = ASSETS / "charts-v2", ASSETS / "screenshots-v2"
PPT = REPORTS / "Impact-Trace-LLM-项目汇报.pptx"
SCRIPT = REPORTS / "Impact-Trace-LLM-汇报讲稿.md"
ARCH, COV, PERF = "arch-diagram.png", "coverage-chart.png", "benchmark-chart.png"
DPI = 300
CHART_SIZES = {ARCH: (2352, 1740), COV: (1875, 870), PERF: (2970, 870)}
W, H, M = 13.333, 7.5, .40
CW = W - 2*M
INK, TEXT, GRAY = "#0F172A", "#334155", "#475D76"
WHITE, PAPER, LINE = "#FFFFFF", "#F8FAFC", "#E2E8F0"
BLUE, TEAL, RED = "#1859CC", "#007E80", "#C8273B"
BLACK, DARK, EDGE = "#0A0D12", "#131822", "#243042"
SKY, CYAN, SILVER = "#60A5FA", "#22D3EE", "#C8D5E5"
FONTS = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
REG, BOLD = FONTS / "msyh.ttc", FONTS / "msyhbd.ttc"
if not REG.exists():
    REG = BOLD = FONTS / "simhei.ttf"
if not BOLD.exists():
    BOLD = REG
FACE = "Microsoft YaHei" if REG.name == "msyh.ttc" else "SimHei"
SHOTS_BY_ID = dict(enumerate((
    "01-landing-hero-dark", "02-limingjie-desktop-topology",
    "03-limingjie-desktop-drilldown", "04-limingjie-room-er",
    "05-limingjie-nn-and-chat", "06-rbac-admin-modal", "07-tinydb-impact",
    "08-flow-diff-compare", "09-flow-diff-old-marked", "10-checks-coverage",
    "11-ai-change-and-review", "12-mobile-responsive"), 1))
IMAGES = {1: [1], 3: [ARCH], 6: [1, 2], 7: [3, 4], 8: [5], 9: [6],
          10: [7], 11: [8, 9], 12: [10, 11], 13: [COV, PERF, 12]}
DEMO = range(6, 13)
PRODUCT = "Impact-Trace-LLM"
SUBTITLE = "基于 LLM 与代码知识图谱的软件变更影响与 Git 审阅平台"
DEPLOY = "docker compose up -d --build"
REPO_URL = "github.com/Flysky701/Impact-Trace-LLM"
PASSWORD = "123456"


def source(key):
    return SHOTS / (SHOTS_BY_ID[key]+".png") if isinstance(key, int) else CHARTS / key


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def same(actual, expected, field):
    require(actual == expected, f"{field} 实测 {actual!r}，预期 {expected!r}")


def frac(metric):
    return f"{metric['covered']:,} / {metric['total']:,}"


class Evidence:
    """展示值只取自输入快照。固定预期用于阻止新统计与旧截图混用。"""

    def __init__(self):
        self.metrics = m = read(ASSETS/"final-metrics.json")
        gate = read(ASSETS/"coverage-gate.json")
        self.limit = gate["thresholds"]["lines"]
        same(m["thresholds"], gate["thresholds"], "门禁")
        same((gate["passed"], m["coverage_gate_passed"], self.limit, gate["thresholds"]["branches"]),
             (True, True, 75.0, None), "课程行覆盖率门禁")
        self.sides = [m["backend"], m["frontend"]]
        for side, expected in zip(("backend", "frontend"), (
                (288, 18, 4089, 4313, 94.81, 1620, 1842, 87.95),
                (154, 11, 2494, 2600, 95.92, 3174, 3671, 86.46))):
            z = m[side]
            values = [z["tests_passed"], z["test_files"]]
            require(z["passed"] and gate[side]["passed"] and z["tests_failed"] == 0, side)
            for k in ("tests_passed", "test_files", "tests_failed"):
                same(z[k], m[f"{side}_{k}"], side+k)
            for k in ("lines", "branches"):
                metric = z[k]
                same(metric, gate[side][k], side+k)
                same(round(100*metric["covered"]/metric["total"], 2), metric["pct"], k)
                values.extend(metric[a] for a in ("covered", "total", "pct"))
            same(tuple(values), expected, side)
        self.passed, self.files = m["total_tests_passed"], m["total_test_files"]
        for field in ("tests_passed", "tests_failed", "test_files"):
            same(sum(side[field] for side in self.sides), m["total_"+field], field)
        same((self.passed, self.files, m["total_tests_failed"]), (442, 29, 0), "测试汇总")
        self.bl, self.fl = (s["lines"]["pct"] for s in self.sides)
        self.bb, self.fb = (s["branches"]["pct"] for s in self.sides)
        self.gaps = [round(r-self.limit, 2) for r in (self.bl, self.fl)]
        same(self.gaps, [19.81, 20.92], "门禁余量")

        repos = read(ASSETS/"demo-repos-stats.json")
        self.desktop, self.nn = a, n = repos["LimingjieDesktop"], repos["LimingjieNN"]
        for r, row in ((a, ("kotlin", "6271e88f", 392, 324, 109456, 6, 28, 7141.74)),
                       (n, ("python", "6dc79e80", 40, 9, 15789, 2, 11, 1388.53))):
            same(tuple(r[k] for k in ("language", "short_sha_8", "files", "test_files", "lines",
                                      "l1_module_count", "l2_subdomain_count", "build_time_ms")),
                 row, r["repo_name"])
            same(r["commit"][:8], r["short_sha_8"], "演示版本")
            same(len(r["l1_modules"]), r["l1_module_count"], "模块")
            same(sum(len(t) for t in r["l2_subdomains_by_module"].values()), r["l2_subdomain_count"], "子域")
        self.deps = n["dependency_edges"]["file_dependency_pairs"]
        self.tables, self.keys = a["room_table_count"], a["room_foreign_key_count"]
        same((a["l3_node_count"], self.tables, self.keys, self.deps), (181, 10, 9, 195), "ER 与依赖")
        same((len(a["data_graph"]["tables"]), a["data_graph"]["foreign_key_count"]),
             (self.tables, self.keys), "Room")
        self.account = next(t["subtitle"] for t in a["data_graph"]["tables"] if t["title"] == "账号管理表")
        same(self.account, "accounts", "主表")
        self.hub = next(t for t in a["l1_modules"] if t["id"] == "desktop:app")
        self.hub_name = self.hub["title"]
        same(self.hub_name, "桌面界面与总控中枢", "下钻入口")
        self.ds, self.ns = (r["build_time_ms"]/1000 for r in (a, n))
        # 口头规模按千行截取，精确行数始终同时给出。
        self.dw, self.nw = (f"{r['lines']//1000/10:.1f}" for r in (a, n))
        self.dsha, self.nsha = (r["short_sha_8"] for r in (a, n))

        self.bench = b = read(ASSETS/"tinydb-benchmark.json")
        self.base, self.head = (b["case"][s][:8] for s in ("baseSha", "headSha"))
        self.pair = f"{self.base} → {self.head}"
        self.pr = re.search(r"#\d+", b["case"]["name"])[0]
        same((self.base, self.head, self.pr), ("8a2dc204", "76d21d26", "#616"), "TinyDB B")
        self.head_metrics = b["case"]["headMetrics"]
        same(self.head_metrics, b["topologySummary"]["stats"], "TinyDB 新版规模")
        self.impact, = b["impactRadius"]
        self.chain = self.impact["chain"]
        anchor = self.impact["anchor"]
        self.location = f"{anchor['path']}:L{anchor['line']}-L{anchor['end']}"
        same((self.chain, self.impact["alsoChanged"], self.impact["distance"], self.location, anchor["revision"]),
             ("Table.update → Table.upsert", True, 1, "tinydb/table.py:L566-L606", "head"), "反向传播")
        checks = b["assertions"]
        require(checks["hasUpdateToUpsert"] and checks["updateToUpsertAlsoChanged"]
                and not checks["hasUpdateToUpdateMultiple"] and not checks["updateMultipleCallsTableUpdateInSource"]
                and "dict.update" in b["verificationNotes"]["updateToUpdateMultiple"]
                and checks["allFiveRegressionTestsDetected"] and checks["redactionVerified"], "案例断言")
        self.tests = t = b["existingTestsSummary"]
        same((t["total"], t["changedTestCount"], t["staticCallTestCount"]), (25, 5, 20), "静态线索")
        same(len(b["existingTests"]), len(t["changedTests"])+len(t["staticCallTests"]), "测试分组")
        same(len(b["existingTests"]), t["total"], "测试条目")
        self.graphs = {}
        for method, values in (("update", (19, 20, 21, 22)), ("upsert", (13, 11, 16, 13)),
                               ("remove", (13, 14, 14, 15))):
            g = b["flowComparisons"]["Table."+method]["flowGraph"]
            self.graphs[method] = tuple(g[k+"Count"] for k in ("baseNode", "headNode", "baseEdge", "headEdge"))
            same(self.graphs[method], values, method)
        self.times = tm = b["timingsMs"]
        same(round(tm["parseBaseMs"]+tm["parseHeadMs"], 2), tm["parseTotalMs"], "解析")
        same(round(tm["exportJsonMs"]+tm["exportMarkdownMs"], 2), tm["exportTotalMs"], "离线导出")
        self.stages = [tm[k] for k in ("parseTotalMs", "topologyBuildMs", "analyzeChangeMs", "exportTotalMs")]
        self.core, self.total = round(sum(self.stages[:3]), 2), round(sum(self.stages), 2)
        same(self.stages + [self.core, self.total], [879.99, 394.26, 860.07, 71.80, 2134.32, 2206.12], "毫秒")
        self.ci = ci = read(ROOT/"tmp/chapter5-completion/metrics.json")
        phases = ("clean_install", "compile", "test", "package")
        self.builds = [[ci[k]["seconds"][s] for s in phases] for k in ("clean", "repeat")]
        same(self.builds, [[4.138, 5.571, 3.901, .016], [0, 5.256, 4.052, .016]], "独立 CI")
        self.clean, self.repeat = [round(sum(row), 3) for row in self.builds]
        self.saved = round(100*(self.clean-self.repeat)/self.clean, 1)
        self.zip_size, self.dist = ci["clean"]["zip_bytes"], len(ci["clean"]["files"])
        same((self.clean, self.repeat, self.saved, self.zip_size, self.dist),
             (13.626, 9.324, 31.6, 135008, 3), "构建产物")
        for k in ("zip_sha256", "zip_bytes", "files"):
            same(ci["clean"][k], ci["repeat"][k], k)
        require(all(re.fullmatch("[0-9a-f]{64}", x) for x in
                    [ci["clean"]["zip_sha256"], *ci["clean"]["files"].values()]), "SHA-256")

        # 其余读数是实机画面和项目文档的事实，基准 JSON 记录的是导入前状态。
        readme = (ROOT/"README.md").read_text(encoding="utf-8-sig")
        self.business, self.routes = map(int, re.search(r"(\d+) 张业务表、(\d+) 个 API 路由", readme).groups())
        same((self.business, self.routes), (14, 61), "系统规模")
        capture = (ROOT/"scripts/capture_ppt_screenshots.mjs").read_text(encoding="utf-8")
        self.path = re.search(r"const source = '(src/[^']+/critic.py)'", capture)[1]
        self.end = int(re.search(r"assert.equal\(previewEnd, (\d+)\)", capture)[1])
        self.missing = int(re.search(r"uncovered .*?toHaveText\('L(\d+)'\)", capture)[1])
        self.hit, self.count = map(int, re.search(r"toContainText\('(\d+) / (\d+) 行'\)", capture).groups())
        self.changed = f"{self.hit/self.count:.1%}"
        same((self.end, self.missing, self.hit, self.count, self.changed), (632, 598, 5, 6, "83.3%"), "图 10")
        require(self.missing in b["changedHeadLines"][anchor["path"]] and
                anchor["line"] <= self.missing <= anchor["end"] and
                b["coverageBaseline"]["status"] == "not_imported", "变更行所在范围")
        # 仅图中出现的第 166 行与局部总分母，绑定已目视核对的原始 PNG。
        for key, fingerprint in ((5, "ee7db8048e20537c8495d0bfdeae59a5fe55c0b463c053378f6138ddfd462818"),
                                 (10, "87841920a7dfe10d4861c9162b91d2cb422b62cf0ef75272fd1ae5315f446873")):
            same(hashlib.sha256(source(key).read_bytes()).hexdigest(), fingerprint, f"图 {key} 读数发生变化，请复核")
        self.critic = 166
        self.scope = f"table.py L1–{self.end}"
        self.scope_values = f"行覆盖率 {74/155:.1%}（74 / 155 行），分支覆盖率 {14/64:.1%}（14 / 64 个分支）"
        self.phone = " × ".join(str(v//2) for v in image_size(12))

    def flow(self, method):
        a, b, c, e = self.graphs[method]
        return f"{a}→{b} 节点 / {c}→{e} 边"


def image_size(key):
    with Image.open(source(key)) as im:
        return im.size


@lru_cache(maxsize=160)
def font(px, bold=False):
    return ImageFont.truetype(str(BOLD if bold else REG), px)


@lru_cache(maxsize=2)
def cmap(bold):
    with TTFont(str(BOLD if bold else REG), fontNumber=0) as f:
        return set(f.getBestCmap())


def intersects(a, b):
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def contains(a, b):
    return a[0] <= b[0] and a[1] <= b[1] and a[2] >= b[2] and a[3] >= b[3]


class Chart:
    """以像素为坐标，排版和验收共用同一套 TrueType 字形外接框。"""

    def __init__(self, name):
        self.name = name
        self.image = Image.new("RGB", CHART_SIZES[name], WHITE)
        self.draw = ImageDraw.Draw(self.image)
        self.labels = []
        self.errors = []

    def box(self, rect, color, radius=0):
        require(contains((0, 0, *self.image.size), rect), f"{self.name} 图元越界 {rect}")
        self.draw.rounded_rectangle(rect, radius, color)

    def label(self, x, y, value, size, color=INK, bold=False, align="left", region=None):
        f = font(size, bold)
        ax, ay, bx, by = self.draw.textbbox((0, 0), value, font=f)
        offset = {"left": 0, "center": .5, "right": 1}[align]
        pos = (round(x-ax-(bx-ax)*offset), round(y-(ay+by)/2))
        r = self.draw.textbbox(pos, value, font=f)
        padded = (r[0]-4, r[1]-4, r[2]+4, r[3]+4)
        if not contains(region or (0, 0, *self.image.size), padded):
            self.errors.append(f"越界 {value} {r}")
        for other, bounds in self.labels:
            if intersects(padded, bounds):
                self.errors.append(f"文字相交 {value} / {other}")
        missing = sorted({ch for ch in value if ord(ch) not in cmap(bold)})
        if missing:
            self.errors.append(f"缺字 {missing}")
        self.draw.text(pos, value, font=f, fill=color)
        self.labels.append((value, padded))

    def png(self):
        buf = io.BytesIO()
        self.image.save(buf, format="PNG", dpi=(DPI, DPI))
        return buf.getvalue()


def architecture_chart(d):
    c = Chart(ARCH)
    rows = [
        ("交互展示层", "Vue 3 + TypeScript", "Dagre + SVG 绘图，工作台可切换纯黑和浅色主题"),
        ("应用与契约层", f"FastAPI · {d.routes} 个 API 路由",
         f"双层 RBAC 管理角色与仓库权限，SQLite 保存 {d.business} 张业务表"),
        ("静态分析与图引擎层", "Python AST + Kotlin Tree-sitter",
         "直接读取 Git 对象，构建调用图并对比双版 CFG"),
        ("增强服务与交付层", "多协议 LLM 接入", "导入覆盖率，脱敏导出报告，使用 Docker 和 CI 交付"),
    ]
    c.box((119, 186, 128, 1290), "#BBD4F7")
    for j, (layer, tech, text) in enumerate(rows):
        y = 25+365*j
        area = (245, y, 2326, y+326)
        c.box(area, "#F1F6FD" if j % 2 == 0 else "#F0F9F9", 36)
        color = BLUE if j % 2 == 0 else TEAL
        c.box((47, y+87, 199, y+239), color, 76)
        c.label(123, y+163, f"{j+1:02d}", 56, WHITE, True, "center")
        c.label(318, y+98, layer, 68, INK, True, region=area)
        c.label(2255, y+98, tech, 56, color, True, "right", area)
        c.label(318, y+230, text, 56, TEXT, region=area)
    c.box((25, 1510, 2326, 1715), "#102A4E", 32)
    c.label(1176, 1612, "权限隔离   ·   固定提交锚点   ·   审阅冻结   ·   脱敏导出", 58, WHITE, True, "center")
    return c


def coverage_chart(d):
    c = Chart(COV)
    c.label(46, 75, "平台源码覆盖率", 61, INK, True)
    c.label(1829, 76, f"课程行覆盖率门禁  {d.limit:.1f}%", 49, RED, True, "right")
    c.box((44, 148, 1830, 152), LINE)
    c.box((44, 496, 1830, 499), LINE)
    x0, width = 642, 700
    gate = x0+round(width*d.limit/100)
    for i, (name, s, gap) in enumerate(zip(("后端", "前端"), d.sides, d.gaps)):
        y = 253+346*i
        c.label(46, y+3, name, 59, INK, True)
        c.label(211, y+4, f"+{gap:.2f}pp", 47, BLUE, True)
        c.label(46, y+131, f"{s['tests_passed']} passed / {s['test_files']} 文件", 42, GRAY)
        for j, (k, item, color) in enumerate((("lines", "行", BLUE), ("branches", "分支", TEAL))):
            metric = s[k]
            cy = y+135*j
            c.label(555, cy, item, 47, color, True, "center")
            c.box((x0, cy-35, x0+width, cy+35), "#EDF2F8", 10)
            c.box((x0, cy-35, x0+round(width*metric["pct"]/100), cy+35), color, 10)
            c.label(1551, cy, f"{metric['pct']:.2f}%", 48, INK, True, "right")
            c.label(1830, cy, f"{metric['covered']}/{metric['total']}", 41, TEXT, False, "right")
            if not j:   # 分支覆盖率另报，不画行门禁线。
                c.box((gate-10, cy-64, gate+10, cy+64), WHITE)
                c.box((gate-6, cy-63, gate+6, cy+63), RED)
    return c


def benchmark_chart(d):
    c = Chart(PERF)
    c.box((1445, 42, 1449, 830), LINE)
    c.label(42, 67, "真实仓库实测耗时", 59, INK, True)
    c.label(1395, 68, "文件数按生产代码统计", 42, GRAY, False, "right")
    left = (
        (d.desktop["repo_name"], f"Kotlin · {d.dw} 万行", "冷构建拓扑", d.desktop, d.ds, BLUE),
        ("TinyDB 案例 B", "解析、拓扑、影响与导出", "新版", d.head_metrics, d.total/1000, TEAL),
        (d.nn["repo_name"], f"Python · {d.nw} 万行", "冷构建拓扑", d.nn, d.ns, BLUE),
    )
    for i, (name, what, kind, repo, t, color) in enumerate(left):
        y = 184+235*i
        c.label(42, y, name, 51, INK, True)
        c.label(1396, y, f"{t:.2f} s", 55, color, True, "right")
        c.box((44, y+53, 1395, y+88), "#EBF0F6", 12)
        c.box((44, y+53, 44+round(t/8*1351), y+88), color, 12)
        c.label(43, y+148, f"{what}  ·  {kind}  ·  {repo['files']} 文件 / {repo['lines']:,} 行", 43, TEXT)

    c.label(1504, 67, "独立 CI 构建耗时", 59, INK, True)
    c.label(2924, 67, f"-{d.saved:.1f}%", 63, TEAL, True, "right")
    colors = ("#7896BF", "#205FD1", "#008986", "#F28D2A")
    for j, text in enumerate(("安装", "编译", "测试", "打包")):
        x = 1508+354*j
        c.box((x, 157, x+42, 199), colors[j], 6)
        c.label(x+64, 178, text, 45, TEXT, True)
    for i, (name, total, phases) in enumerate(zip(("干净构建", "复用依赖"), (d.clean, d.repeat), d.builds)):
        y = 291+245*i
        c.label(1505, y, name, 49, INK, True)
        c.label(2926, y, f"{total:.3f} s", 52, BLUE if not i else TEAL, True, "right")
        start = 1508
        for j, (t, color) in enumerate(zip(phases, colors)):
            end = 1508+round(sum(phases[:j+1])/d.clean*1416)
            if t:
                c.box((start, y+52, end-1, y+110), color)
            start = end
            c.label(1508+354*j, y+165, f"{t:.3f} s" if t else "复用", 44, TEXT)
    c.box((1505, 753, 2926, 848), "#E6F7F4", 14)
    c.label(2216, 801, f"ZIP {d.zip_size:,} B 与 {d.dist} 个 dist 文件的 SHA-256 100% 一致", 43, TEAL, True, "center")
    return c


def charts(d):
    for render in (architecture_chart, coverage_chart, benchmark_chart):
        yield render(d)


def make_charts(d):
    CHARTS.mkdir(exist_ok=True)
    for chart in charts(d):
        source(chart.name).write_bytes(chart.png())


@dataclass(frozen=True)
class Page:
    title: str
    seconds: int
    speech: str
    cue: str
    operation: int = 0
    path: str = ""
    facts: str = ""


def pages(d):
    a, n, t = d.desktop, d.nn, d.tests
    p, g, f, e = d.stages
    back, front = d.sides
    return [
        Page(PRODUCT, 20,
             "各位老师、同学，大家好。我平时维护一个 Kotlin 桌面应用和一个 Python 项目。改完一段代码，我常常得沿着调用关系往回翻。为了让这一步快一点，我做了 Impact-Trace-LLM。",
             "指向居中的毛玻璃登录卡，再指向纯黑背景上的星图。借图中的亮点和波纹说明代码知识图谱的两种交互。"
             "移动鼠标会高亮依赖节点和连线，点击背景会触发影响传播波纹。"),
        Page("项目起因与课程目标", 34,
             f"左边是我平时维护的两个仓库。LimingjieDesktop 有 {d.dw} 万行 Kotlin 代码。"
             "从界面一路翻到数据库，中间会经过好几个模块。光看目录，很难把表之间的关系连起来。"
             f"LimingjieNN 有 {d.nw} 万行 Python 代码。改完一个函数，我还得把受影响的调用方和测试记录找出来，交给审阅的人。"
             "所以我把读代码和审阅改动放在了同一个工作台里。",
             "从左边两个项目移到右表，点出 Web 系统、十项功能、五个账号和行覆盖率。",
             facts=f"两个仓库的统计版本分别为 {d.dsha} 和 {d.nsha}。课程要求前后端行覆盖率分别达到 {d.limit:.1f}%。"),
        Page("系统架构与技术选型", 37,
             "这张图从上往下读。后端把模块和调用关系整理成节点和边，前端用 Dagre 排位置，用 SVG 画出来。"
             "这样，选中节点、按键操作和页面上其他控件可以共用一套样式。"
             "读取旧版本时，我让 Git 直接读提交对象，工作区里的文件保持原样。"
             "分析结果先写入 SQLite。需要解释某段代码时，再把对应的上下文交给模型。整个审阅和导出过程都可以单独运行。",
             "沿左侧四层图向下，讲到 Git 时指向右侧第二张卡片。",
             facts=f"FastAPI 提供 {d.routes} 个 API 路由，SQLite 有 {d.business} 张业务表。分支比较取 merge-base，仓库级 RLock 串行处理写操作。"),
        Page("核心机制：影响传播、控制流对比与容错设计", 44,
             "我在这里做了三个处理。第一，旧版和新版各建一张调用图，从改过的函数往回找，最后合并最短路径。"
             "这样就不会把两个版本的调用拼成一条路径。调用方自己也改过，结果里照样能看到它。"
             "第二，把函数里的判断和跳转画成控制流图。先配对节点，再比较条件相同的边，旧图上就能标出变化。"
             "第三，模型引用源码时，平台会按提交核对路径和行号。模型调用失败时，原来的静态报告仍然可以打开。",
             "分别指向最短路径、旧图标红和冻结状态。停在最短路径上，引出后面的 TinyDB 案例。",
             facts="Python 的 _owned_nodes 遍历当前作用域。签署后再次请求原地解读，接口返回 HTTP 409，重新分析会生成关联任务。"),
        Page("现场演示主线与账号分工", 29,
             "下面我切到浏览器。先用 Student1 把两个项目接进来，顺着架构图找到源码。"
             "接着换三个账号，对比同一个侧边栏里能看到的仓库。"
             "最后我会打开 TinyDB 的一条真实改动，从调用方追到具体的一行代码，再交给 Teacher1 签署。上面六步对应课程的十项功能。",
             f"表中的五个演示账号统一使用密码 {PASSWORD}。准备好各角色独立的浏览器会话、两条仓库链接、已绑定版本的问答示例和案例 B 的 XML。",
             facts="仓库范围列只列两个自维护项目。TinyDB 案例单独授权，Teacher1 在开发副本中具有审阅签署权限。"),
        Page("现场演示①：登录首页与 GitHub 实时拉取双仓库（F1–F3）", 43,
             "我把代码知识图谱画成了纯黑背景上的星图。鼠标移到这里，附近的节点和连线就亮了。"
             "再点一下背景，大家看波纹是怎么从一个节点传到下一个节点的。"
             "现在我在中间这张毛玻璃卡片上用 Student1 登录。分别贴上两个 GitHub 链接，平台就会克隆代码。"
             "点左栏的名字就能切换仓库。这里同步远端分支用的是 Git fetch，本地改动会保留。",
             "在纯黑星图上用鼠标指向 upsert，等依赖节点和连线高亮后，点击背景展示影响传播波纹。"
             f"在居中的毛玻璃登录卡上用 Student1 / {PASSWORD} 登录。点「接入仓库」，选「GitHub / Git 链接」，分别粘贴 LimingjieDesktop、LimingjieNN 的地址并点「确认接入」。"
             "在左栏切换两个仓库，回到 LimingjieDesktop。在「合并请求」点「新建分析」，选 Pull Request，点「同步远端分支」。回到「架构拓扑」。",
             30, f"鼠标指向依赖节点 → 点击星图背景看传播波纹 → 在居中的毛玻璃卡片上用 Student1 / {PASSWORD} 登录\n"
                 "点「接入仓库」→ 分别粘贴两个 GitHub 链接并确认 → 在左栏切换仓库 → 在「新建分析」里点「同步远端分支」",
             "已接入的演示环境可用现有双仓展示切换和同步。克隆耗时随网络变化，讲解时可切到已准备好的同版本工作台。"),
        Page("现场演示②：10 万行项目分层拆解与数据库表关系（F4 & F7）", 38,
             f"现在看桌面端。全仓有 {a['l1_module_count']} 个一级模块，我双击「{d.hub_name}」，"
             f"画布上就只剩这个模块里的 {d.hub['submodule_count']} 个子域。"
             f"全仓一共有 {a['l2_subdomain_count']} 个子域。再切到数据模型，大家看底部这张 accounts 表。"
             f"沿着外键往上看，就能找到和账号关联的记录。这张图一共画出了 {d.tables} 张 Room 表和 {d.keys} 条外键。",
             f"Student1 打开 LimingjieDesktop。双击左侧「{d.hub_name}」，鼠标指向中间的「界面交互」。"
             f"点「数据模型拓扑」，选择「纵向 TB」和「适应画布」。指向下方 {d.account} 主表，沿外键向上移动。",
             21, f"Student1 在 LimingjieDesktop 双击「{d.hub_name}」→ 指向 L2 子域「界面交互」\n"
                 f"切到「数据模型拓扑」→ 选「纵向 TB」→ 指向底部 {d.account} 主表和图中的 {d.keys} 条外键连线",
             f"{d.dsha} 版本有 {a['files']} 个生产文件、{a['test_files']} 个测试文件、{a['lines']:,} 行代码和 {a['l3_node_count']} 个 L3 节点。冷构建耗时 {a['build_time_ms']:,.2f} ms。"),
        Page("现场演示③：Python 项目代码浏览与自然对话问答（F4 & F8）", 36,
             f"切到 LimingjieNN，我打开 critic.py。第 {d.critic} 行是多头注意力类的定义。"
             "点行号旁边的加号，右边就带上了这个文件、这行代码和当前提交。"
             "我可以先让模型解释这段实现，再接着追问它的调用方。点回答里的源码位置就能跳回去。"
             "要留给同学一起看的内容，我会写在旁边的问题批注里。",
             f"Student1 在左栏选 LimingjieNN，点「代码仓库」，搜索 critic.py 并打开 {d.path}。点第 {d.critic} 行旁的加号，"
             f"在「问答与批注」选「对话问答」。鼠标指向右上角 {d.nsha} 和底部焦点，展示快捷提问，展开预备的多轮会话并点源码锚点，再切到「问题批注」。",
             23, f"Student1 切到 LimingjieNN → 点「代码仓库」→ 打开 critic.py 第 {d.critic} 行 → 展开「问答与批注」\n"
                 f"指向右侧固定版本 {d.nsha} → 展示多轮对话 → 点击回答里的源码锚点，跳回对应行",
             f"{n['files']} 个生产文件、{n['test_files']} 个测试文件、{n['lines']:,} 行代码，{n['l1_module_count']} 个 L1 模块、{n['l2_subdomain_count']} 个 L2 子域、{d.deps} 对文件依赖。冷构建耗时 {n['build_time_ms']:,.2f} ms。"),
        Page("现场演示④：五账号分级权限与仓库访问隔离（F1 & F2）", 37,
             "这里我用 Admin 打开成员与权限。上面选仓库，下面给每个成员分配维护、协作或只读权限。"
             "大家看左侧。换到 Student2，只剩下 Python 项目。换到 Teacher2，只有桌面端，而且只能浏览。"
             "Student1 维护两个仓库，自己的改动交给 Teacher1 审阅。这样，提交代码和签署意见就分给了两个人。",
             f"切到 Admin / {PASSWORD}，点击右上角「成员与权限」。先指向「全局用户管理」，再点「仓库成员权限」，选中仓库，展开成员旁的下拉框展示三级权限。"
             "切到已按分工配置的 Student2 和 Teacher2 会话，鼠标分别指向左侧唯一的仓库，再指向 Teacher2 的只读工作台。",
             23, f"Admin / {PASSWORD} 打开「成员与权限」→ 选仓库，展开权限列表 → 切 Student2，指向左侧的 LimingjieNN\n"
                 "再切 Teacher2 → 指向左栏唯一的 LimingjieDesktop，展示只读视图",
             "弹窗展示分配入口。切换账号时以演示环境的仓库分工为准。Admin 同时管理全局账号和 AI 模型配置。"),
        Page("现场演示⑤：固定双提交对比与调用影响链追踪（F5 & F6）", 42,
             f"接下来我换成浅色主题，打开 TinyDB 的公开改动，PR {d.pr}。这次改动让更新和删除操作跳过已经不存在的文档 ID。"
             "请看图下面这条线。左边的 update 改了，向上找一层就找到调用它的 upsert。"
             "旁边写着「自身也有改动」。点一下就到新版源码。另一个名字很像的 update_multiple，内部更新的是字典，平台把这次同名调用排除了。",
             f"回到 Student1，切换浅色主题。在 TinyDB 的「合并请求」打开任务 #1「更新和删除时跳过缺失的文档 ID」，核对 {d.pair}。"
             f"点「影响与总览」，鼠标从红色「本地存储」移到下方的 {d.chain}。指向「自身也有改动」，点新版第 {d.impact['anchor']['line']} 行的链接，查看源码后返回任务。",
             25, "Student1 切到 TinyDB → 打开任务 #1「影响与总览」→ 指向红色的「本地存储」模块\n"
                 f"沿下方的 {d.chain} 找到「自身也有改动」→ 点新版第 {d.impact['anchor']['line']} 行跳回源码",
             f"{d.location}，distance={d.impact['distance']}，alsoChanged={d.impact['alsoChanged']}。调用发生在 L{d.missing}。"),
        Page("现场演示⑥：函数前后流程图 Diff 与旧图标红（F7 进阶）", 37,
             "还是这条任务。我把 update 的两版流程图并排打开，左边是旧版，右边是新版。"
             "放大中间这一段，两边会一起动。新版先从请求的 ID 里挑出确实存在的记录，再逐条更新。"
             "切到旧图标红，就能单独看原来的路径。点一个红色节点，可以回到旧代码里核对当时的处理方式。",
             "Student1 留在 TinyDB 任务 #1。点「前后流程图 Diff」，选 Table.update 和「前后对照」。"
             "放大双图，鼠标指向中间的条件分支并展示联动高亮。点「旧图标红」，指向红色节点与删除连线，点击节点跳回旧版源码。",
             21, "Student1 在任务 #1 点「前后流程图 Diff」→ 选 Table.update → 同步缩放，指向两侧联动高亮的节点\n"
                 "切「旧图标红」→ 指向修改节点和删除的连线 → 点节点跳回旧版源码行",
             "。".join(f"Table.{k} 为 {d.flow(k)}" for k in d.graphs)+"。"),
        Page("现场演示⑦：覆盖率导入、AI 修改记录与双角色审阅导出（F8–F10）", 55,
             f"现在我导入同一提交的 Cobertura 报告。这个范围里有 {d.count} 行可执行代码发生变化，测试跑到了 {d.hit} 行，覆盖率是 {d.changed}。"
             f"点开 L{d.missing}，恰好就是刚才 upsert 调用 update 的地方。下面左边是仓库里已有的测试，右边是建议补充的测试。"
             "再看开发副本里的第二个任务。需求是重复的 ID 只处理一次。这里保留了原始要求和操作记录。"
             "现在由 Teacher1 签署通过。我切回开发者，原报告已经冻结。重新分析会另建任务，这份签过字的记录可以脱敏导出。",
             f"Student1 在任务 #1 打开「检查与覆盖率」，点「导入覆盖率报告」，选择 {d.head} 的案例 B 局部 Cobertura XML 并提交。"
             f"鼠标指向「版本匹配」和 {d.changed}，点右侧 L{d.missing}，返回后指向下方左右两栏。"
             "切到「TinyDB · 开发副本」任务 #2，指向「AI 修改记录」的原始要求和 raw_log。"
             "用 Teacher1 打开同一任务，点「审阅签署」，选「通过」，按实际情况手动记录测试状态、填写意见并提交。"
             "切回 Student1 刷新，指向顶部冻结提示和下方签名，点「导出 Markdown」和「导出 JSON」。",
             40, f"Student1 在「检查与覆盖率」导入 XML → 点 L{d.missing} → 切到开发副本任务 #2，指向「AI 修改记录」\n"
                 "切 Teacher1 签署通过 → 回到 Student1 指向冻结提示 → 点顶部导出 Markdown / JSON",
             f"图左统计 {d.scope}，{d.scope_values}。静态关联 {t['total']} 项，其中新增回归测试 {t['changedTestCount']} 项，静态调用线索 {t['staticCallTestCount']} 项。"
             "图右记录来源和缺失阶段与原始日志一同保留，测试状态标注「手动记录，平台未执行」。已签署的演示副本可直接查看签名和冻结提示。"),
        Page("工程质量验证：测试覆盖率、性能与响应式适配", 58,
             f"刚才展示的是 TinyDB 的变更行。现在看平台自己的测试。前后端共通过 {d.passed} 项单元测试。"
             f"后端行覆盖率 {d.bl:.2f}%，前端 {d.fl:.2f}%，都超过了课程要求的 {d.limit:g}%。分支覆盖率单独列在绿色的两根柱子上。"
             "我还用独立端口和临时数据库跑了浏览器验收，走了一遍开发者提交、审核者签署的流程。"
             f"看下方，两个自用仓库首次建图分别用了 {d.ds:.2f} 秒和 {d.ns:.2f} 秒。TinyDB 从解析到导出用了 {d.total/1000:.2f} 秒。"
             f"右下角这组构建复用了依赖，耗时缩短了 {d.saved:.1f}%，两次产物的哈希一致。右边是手机页面，模块改成了上下排列。",
             f"先指左上的红线，再沿下方两张图从左到右读。最后指向 {d.phone} 窄屏中的「纵向 TB」和两个模块。",
             facts=f"后端 {back['test_files']} 个文件、{back['tests_passed']} 项通过，行 {frac(back['lines'])}，分支 {d.bb:.2f}%（{frac(back['branches'])}）。"
                   f"前端 {front['test_files']} 个文件、{front['tests_passed']} 项通过，行 {frac(front['lines'])}，分支 {d.fb:.2f}%（{frac(front['branches'])}）。共 {d.files} 个文件。\n"
                   f"TinyDB 两版解析 {p:.2f} ms，拓扑 {g:.2f} ms，影响与 CFG 分析 {f:.2f} ms，核心合计 {d.core/1000:.2f} 秒。"
                   f"离线脱敏导出 {e:.2f} ms，全程 {d.total:,.2f} ms。独立 CI 干净构建 {d.clean:.3f} 秒，复用依赖 {d.repeat:.3f} 秒。"),
        Page("项目总结与后续扩展方向", 30,
             f"刚才从 update 找到 upsert，又在第 {d.missing} 行看到了测试没跑到的那次调用。把这一行交给同学复查，比发一整份代码差异更清楚。"
             "整套系统用一条 Docker 命令就能启动。接下来我想加上 TypeScript 和 JavaScript 解析，接入远端 PR，再把几次审阅的结果并排放在一起。感谢各位老师和同学，欢迎交流指导。",
             f"指向底部部署命令 {DEPLOY} 和仓库地址，停留在本页进入答辩。"),
    ]



def questions(d):
    t = d.tests
    return [
        ("两版调用图分开搜索有什么好处？",
         f"旧版和新版分别做反向 BFS，可以避免把两个时期的边拼成一条路径。合并时保留最短路径。{d.chain} 只有 {d.impact['distance']} 跳，upsert 自己也改过，所以报告同时标记 alsoChanged。"),
        ("同名的 update 调用如何区分？",
         f"_owned_nodes 在遇到嵌套函数时停止下钻。Table.update_multiple 内部处理的是字典的 dict.update，外层不会多出一条指向 Table.update 的边。真正的调用可以在新版 tinydb/table.py 的 L{d.missing} 看到。"),
        ("前后流程图怎样判断一条边发生了变化？",
         f"我先配对两版节点，再按起点、终点、标签和条件匹配连线。端点对应、条件变化的边会标成修改。以 Table.update 为例，两版分别是 {d.flow('update')}，点旧图的节点能核对源码。"),
        ("模型给出的解释和已签署的报告怎样保持一致？",
         "静态结果先保存，解释里的路径和行号按固定 SHA 核验。签署后原地解读请求返回 HTTP 409。重新分析会生成关联任务，原签名和原报告继续保留。"),
        (f"TinyDB 的 {d.changed} 和课程门禁用的是同一组数据吗？",
         f"TinyDB 统计 {d.scope} 中的 {d.count} 个变更可执行行，覆盖 {d.hit} 行。下方 {t['total']} 项是静态测试线索，其中 {t['changedTestCount']} 项是新增回归测试。课程门禁看平台前后端各自的源码行覆盖率，分别是 {d.bl:.2f}% 和 {d.fl:.2f}%。"),
        ("复用依赖后节省了哪一步，怎样核对产物？",
         f"第一轮安装花了 {d.builds[0][0]:.3f} 秒。第二轮沿用依赖，重新编译、测试和打包，总耗时从 {d.clean:.3f} 秒降到 {d.repeat:.3f} 秒，缩短 {d.saved:.1f}%。两份 ZIP 均为 {d.zip_size:,} B，ZIP 和 {d.dist} 个 dist 文件逐一比对，SHA-256 全部一致。"),
    ]


def clock(n):
    return f"{n//60:02d}:{n%60:02d}"


def schedule(plan):
    start = 0
    for i, p in enumerate(plan, 1):
        yield i, p, f"{clock(start)}–{clock(start+p.seconds)}"
        start += p.seconds


def notes(p, span):
    label = f"现场浏览器实操动作（约 {p.operation} 秒，边讲边操作）" if p.operation else "投屏提示"
    value = f"{p.title}\n建议 {p.seconds} 秒  ·  {span}\n\n{p.speech}\n\n{label}\n{p.cue}"
    return value + ("\n\n备查\n"+p.facts if p.facts else "")


def manuscript(d, plan):
    total = sum(p.seconds for p in plan)
    rows = ["# Impact-Trace-LLM 课程汇报讲稿", SUBTITLE, "## 时间安排",
            f"共 {len(plan)} 页，{total//60} 分钟（{total} 秒）。第 6–12 页边讲边操作，操作用时已计入各页。答辩单独计时。"]
    table = ["| 页码 | 标题 | 起止时间 | 用时 |", "| ---: | --- | --- | ---: |"]
    for i, p, span in schedule(plan):
        table.append(f"| {i} | {p.title} | {span} | {p.seconds} 秒 |")
    rows.append("\n".join(table))
    rows.extend(["**上台前准备**",
                 f"用本地工作台，五个账号的演示密码都是 {PASSWORD}。为每个角色准备独立浏览器会话。备好两个仓库的 GitHub 链接、固定提交上的问答记录和 {d.scope} 的覆盖率 XML。"
                 "在 TinyDB 准备历史双提交任务 #1，在开发副本准备可以签署的任务 #2。切回开发者视角就能展示签署后的页面。"])
    for i, p, span in schedule(plan):
        rows.extend([f"## 第 {i} 页 · {p.title}", f"**{span} · {p.seconds} 秒**", "**口播**", p.speech])
        if p.operation:
            rows.extend(["**现场浏览器实操动作**", f"预计 {p.operation} 秒，边讲边操作。{p.cue}"])
        else:
            rows.append(f"**投屏提示**　{p.cue}")
        if p.facts:
            rows.append("**备查**　"+p.facts.replace("\n", "  \n"))
    rows.append("## 常见答辩 Q&A")
    for i, (q, a) in enumerate(questions(d), 1):
        rows.extend([f"### {i}. {q}", a])
    return "\n\n".join(rows)+"\n"



def rgb(value):
    return RGBColor.from_string(value.lstrip("#"))


def plate(s, x, y, w, h, fill=WHITE, edge=LINE, radius=.14):
    kind = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    r = s.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    r.name = f"底板 {r.shape_id}"
    if radius:
        r.adjustments[0] = min(.5, radius/min(w, h))
    r.fill.solid()
    r.fill.fore_color.rgb = rgb(fill)
    if edge:
        r.line.color.rgb, r.line.width = rgb(edge), Pt(.8)
    else:
        r.line.fill.background()
    r.shadow.inherit = False
    return r


def style(run, size, color, bold):
    run.font.name = FACE
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = rgb(color)
    pr = run._r.get_or_add_rPr()
    pr.set("lang", "zh-CN")
    for tag in ("a:ea", "a:cs"):
        el = OxmlElement(tag)
        el.set("typeface", FACE)
        pr.append(el)


def typeset(frame, value, size, color, bold, align, lead=1.42, title=False):
    frame.clear()
    frame.word_wrap = False
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    frame.margin_top = frame.margin_bottom = Pt(0)
    frame.margin_left = frame.margin_right = Pt(0)
    for i, line in enumerate(value.split("\n")):
        p = frame.add_paragraph() if i else frame.paragraphs[0]
        p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]
        p.space_before = p.space_after = Pt(0)
        p.line_spacing = Pt(round(size*lead, 2))
        pp = p._p.get_or_add_pPr()
        pp.set("eaLnBrk", "0")
        pp.set("latinLnBrk", "0")
        pieces = [(line, size, color)]
        if title and line.startswith("现场演示") and "：" in line:
            prefix, main = line.split("：", 1)
            main, suffix = main.rsplit("（", 1)
            pieces = [(prefix+"：", 19, BLUE), (main, size, INK), ("（"+suffix, 16, TEAL)]
        for text, pts, col in pieces:
            run = p.add_run()
            run.text = text
            style(run, pts, col, bold)


def txt(s, x, y, w, h, value, size=14, color=TEXT, bold=False, align="l", *, name="", lead=1.42):
    obj = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    obj.name = name or "文字 "+value.splitlines()[0][:34]
    typeset(obj.text_frame, value, size, color, bold, align, lead, name == "标题")
    return obj


def table(s, x, y, widths, heights, rows, size=14):
    """原生可编辑表格。表头、单元格跟随字体测量和正文扫描。"""
    w, h = sum(widths), sum(heights)
    obj = s.shapes.add_table(len(rows), len(widths), Inches(x), Inches(y), Inches(w), Inches(h))
    tbl = obj.table
    tbl.first_row = tbl.horz_banding = False
    for j, width in enumerate(widths):
        tbl.columns[j].width = Inches(width)
    for i, row in enumerate(rows):
        tbl.rows[i].height = Inches(heights[i])
        for j, val in enumerate(row):
            cell = tbl.cell(i, j)
            cell.fill.solid()
            cell.fill.fore_color.rgb = rgb("#EAF1FC" if not i else WHITE if i % 2 else "#F7F9FD")
            fg = BLUE if i and not j else INK if not i else TEXT
            typeset(cell.text_frame, val, size if i else size-.5, fg, not i or not j, "l")
            cell.margin_top = cell.margin_bottom = Pt(1.5)
            cell.margin_left, cell.margin_right = Pt(8), Pt(5)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            props = cell._tc.get_or_add_tcPr()
            for side in ("L", "R", "T", "B"):
                edge = OxmlElement("a:ln"+side)
                edge.set("w", "0")
                edge.append(OxmlElement("a:noFill"))
                props.insert(0, edge)
    return obj


def picture(s, key, x, y, w):
    iw, ih = image_size(key)
    h = w*ih/iw
    obj = s.shapes.add_picture(str(source(key)), Inches(x), Inches(y), Inches(w), Inches(h))
    obj.name = source(key).name
    return h


def framed(s, key, x, y, w, pad=.052):
    iw, ih = image_size(key)
    h = w*ih/iw
    dark = isinstance(key, int) and (key <= 6 or key == 12)
    plate(s, x, y, w+2*pad, h+2*pad, DARK if dark else WHITE,
          EDGE if dark else LINE, .105 if dark else .12)
    picture(s, key, x+pad, y+pad, w)
    return h+2*pad


def add_slide(pres, no, page):
    s = pres.slides.add_slide(pres.slide_layouts[6])
    bg = s.background.fill
    bg.solid()
    bg.fore_color.rgb = rgb(BLACK if no in (1, 14) else PAPER)
    if no > 1:
        pts = (24 if no == 12 else 25) if no in DEMO else 27
        txt(s, M, .12, CW-1.05, .68, page.title, pts, WHITE if no == 14 else INK, True, name="标题")
        txt(s, W-M-.96, .255, .96, .395, f"{no:02d} / 14", 13, SKY if no == 14 else GRAY, True, "r")
    return s


def cover(s):
    txt(s, .51, .85, 5.15, .40, "软件工程课程项目汇报", 15, CYAN, True)
    txt(s, .47, 1.43, 5.36, .91, PRODUCT, 40, WHITE, True, name="标题")
    txt(s, .51, 2.51, 5.25, 1.03, "基于 LLM 与代码知识图谱的\n软件变更影响与 Git 审阅平台", 21, SILVER, True, lead=1.53)
    for i, caption in enumerate(("Python + Kotlin 双语言", "L1-L3 分层与 ER 图谱",
                                 "双版 CFG 流程图对比", "五账号分级权限审阅")):
        x, y = .51+(i%2)*2.64, 4.15+.55*(i//2)
        txt(s, x, y, 2.48, .45, caption, 13.2, "#82BDFF", True)
    framed(s, 1, 5.90, .90, 6.81, .06)
    plate(s, .5, 6.08, W-1, .014, EDGE, None, 0)
    txt(s, .51, 6.44, 5.28, .44, "Vue 3  +  FastAPI  +  SQLite  +  Docker", 15.2, SILVER)
    txt(s, 6.03, 6.44, 6.80, .44, "LimingjieDesktop  /  LimingjieNN  /  TinyDB 案例 B", 14.4, SILVER, False, "r")


def motivation(s, d):
    txt(s, M, 1.035, 5.36, .48, "我平时维护的两个仓库", 19, INK, True)
    txt(s, 6.04, 1.035, 6.82, .48, "四项课程验收结果", 19, INK, True)
    for j, (r, lang, scale, body) in enumerate((
        (d.desktop, "Kotlin", d.dw, "从界面追到数据库，要跨过几个模块。\n目录里看不到表之间的外键关系。"),
        (d.nn, "Python", d.nw, "改完一个函数，还要反查调用方，\n整理测试记录，供同学复查这次改动。"))):
        y = 1.73+j*2.77
        plate(s, M, y, 5.40, 2.56)
        txt(s, .67, y+.18, 4.85, .5, r["repo_name"], 21, INK, True)
        txt(s, .67, y+.79, 4.85, .43, f"{scale} 万行 {lang} 代码   ·   {r['files']} 个生产文件", 16.2, TEAL if j else BLUE, True)
        txt(s, .67, y+1.48, 4.9, .78, body, 15.5, TEXT, lead=1.57)
    plate(s, 6.035, 1.73, 6.89, 5.33)
    table(s, 6.15, 1.86, [1.87, 4.79], [.60, 1.12, 1.12, 1.12, 1.1], [
        ("课程目标", "交付与实测结果"),
        ("完整 Web 系统", "Vue 3、FastAPI 与 SQLite\n通过 Docker Compose 一键部署"),
        ("十大核心功能", "F1–F10 全部落地，从接入仓库\n到保存审阅结论和历史任务"),
        ("五账号分权", "管理员分配仓库权限，开发者提交改动，\n审核者独立签署"),
        ("行覆盖率", f"后端 {d.bl:.2f}%，前端 {d.fl:.2f}%\n两端均超过 {d.limit:g}% 课程门禁")], 14)


def cards(s, x, y, w, bottom, content, heading=16, size=13.3, gap=.135):
    height = (bottom-y-2*gap)/3
    for i, (head, body) in enumerate(content):
        top = y+i*(height+gap)
        plate(s, x, top, w, height)
        txt(s, x+.20, top+.105, w-.40, .44, head, heading, BLUE if i != 1 else TEAL, True)
        txt(s, x+.20, top+.565, w-.38, height-.65, body, size, TEXT, lead=1.46)


def architecture(s):
    framed(s, ARCH, M, 1.035, 7.84, .102)
    cards(s, 8.636, 1.035, W-M-8.636, 7.039, [
        ("Dagre + SVG 绘制交互图谱",
         "后端确定节点和边的含义，前端负责布局。\nSVG 节点可以直接复用 DOM 样式，\n也能响应键盘操作。"),
        ("Git 对象直读，工作区保持原样",
         "Git CLI 按固定 SHA 读取快照，\n比较分支时取 merge-base。\n同一仓库的写操作用 RLock 串行执行。"),
        ("静态结果和模型解释分开保存",
         "拓扑与影响报告分别存入数据库。\n需要时再调用模型，离线也能查看\n完整的静态报告、签署和导出。")], heading=15.7, size=13.45)


def mechanisms(s, d):
    rows = [
        ("分版本追踪调用方", "先在同一版本内搜索",
         "base 和 head 各建一张调用图，\n从变更函数做反向 BFS，\n按最短路径合并两版结果。",
         "按作用域排除同名调用",
         "_owned_nodes 跳过内部函数，\n排除 dict.update 误报。调用方\n也有修改时保留 alsoChanged。",
         d.chain, "调用方也有改动，仍保留这条路径"),
        ("两版控制流图对齐", "从语法树生成 CFG",
         "Python 用 AST，Kotlin 使用\nTree-sitter。两版分别保留\n判断条件、跳转目标和源码行。",
         "先匹配节点，再核对条件边",
         "把对应节点放在一起比较。\n旧图标出修改和删除的位置，\n点击节点可查看原来的代码。",
         "前后对照  /  旧图标红  /  原始旧图", "切换视图时沿用同一对提交"),
        ("源码校验与容错", "用提交、路径和行号定位",
         "每个源码锚点都绑定提交 SHA。\n平台核对模型引用的文件和行号，\n让审阅者能跳回当时的代码。",
         "静态报告先保存，签署后冻结",
         "模型异常或未配置时，工作台\n展示完整的静态报告。签署后\n再次分析会生成一条关联任务。",
         "HTTP 409", "已签署的报告拒绝原地重新解读"),
    ]
    width = (CW-.36)/3
    for j, (title, a, b, c, e, sample, label) in enumerate(rows):
        x = M+j*(width+.18)
        color = TEAL if j == 1 else BLUE
        plate(s, x, 1.04, width, 6.04)
        left, usable = x+.218, width-.436
        txt(s, left, 1.28, .53, .5, f"0{j+1}", 18.7, color, True)
        txt(s, left+.59, 1.28, usable-.59, .5, title, 18.8, INK, True)
        for top, head, body in ((2.07, a, b), (3.96, c, e)):
            txt(s, left, top, usable, .38, head, 14.4, color, True)
            txt(s, left, top+.48, usable, 1.08, body, 13.7, TEXT, lead=1.54)
        plate(s, x+.135, 5.85, width-.27, 1.05, "#EAF7F6" if j == 1 else "#EFF5FF", None, .105)
        txt(s, left, 5.964, usable, .375, sample, 13.7 if j != 1 else 12.95, color, True, "c")
        txt(s, left, 6.403, usable, .321, label, 12.3, TEXT, False, "c")


ROLES = [
    ("Admin", "管理员", "全部仓库", "管理账号、仓库权限和 AI 模型配置"),
    ("Student1", "开发者", "维护两个仓库", "接入仓库、创建分析，交给审核者签署"),
    ("Student2", "开发者", "仅 LimingjieNN", "演示仓库可见范围"),
    ("Teacher1", "审核者", "审阅两个仓库", "核对改动、记录测试结果并签署"),
    ("Teacher2", "只读审核者", "仅 LimingjieDesktop", "查看架构与源码，演示只读权限"),
]


def overview(s):
    flow = [("拉取双仓", "F1–F3"), ("结构与表关系", "F4 / F7"), ("源码与问答", "F4 / F8"),
            ("权限与隔离", "F1 / F2"), ("变更与流程对比", "F5–F7"), ("覆盖率与审阅导出", "F8–F10")]
    gap = .24
    w = (CW-gap*5)/6
    for i, (label, ids) in enumerate(flow):
        x = M+i*(w+gap)
        plate(s, x, 1.115, w, 1.38, WHITE, LINE)
        txt(s, x+.025, 1.335, w-.05, .39, label, 14.0, INK, True, "c")
        txt(s, x+.04, 1.89, w-.08, .355, ids, 13.7, BLUE if i < 4 else TEAL, True, "c")
        if i < len(flow)-1:
            txt(s, x+w+.005, 1.627, gap-.01, .35, "→", 13.1, BLUE, True, "c")
    txt(s, M, 2.875, 4.5, .5, "现场演示账号", 19, INK, True)
    txt(s, 5.05, 2.897, 7.87, .444, "仓库范围按两个自维护项目列出，TinyDB 案例单独授权", 13.1, GRAY, False, "r")
    plate(s, M, 3.55, CW, 3.55)
    table(s, M+.10, 3.65, [1.69, 1.67, 1.46, 2.91, CW-7.93], [.51]+[.568]*5, [
        ("账号", "角色身份", "演示密码", "可见仓库范围", "现场演示职责"),
        *((user, role, PASSWORD, scope, use) for user, role, scope, use in ROLES)], 13.55)



def action(s, p):
    plate(s, M, 6.295, CW, .935, "#102A4E", None, .12)
    txt(s, M+.09, 6.527, 1.53, .46, "现场操作路径", 15, CYAN, True, "c", name="操作标签")
    plate(s, M+1.703, 6.46, .015, .608, "#425F83", None, 0)
    txt(s, M+1.892, 6.383, CW-2.03, .749, p.path, 12.85, WHITE, False,
        name="操作步骤", lead=1.56)


def pair(s, no, columns, fractions=None):
    w = (CW-.18)/2
    for i, key in enumerate(IMAGES[no]):
        framed(s, key, M+i*(w+.18), .975, w-.105, .0525)
    y = 5.033
    plate(s, M, y, CW, 1.092)
    x = M
    for i, (head, body) in enumerate(columns):
        width = CW*(fractions[i] if fractions else 1/len(columns))
        if i:
            plate(s, x-.005, y+.184, .01, .724, LINE, None, 0)
        txt(s, x+.08, y+.102, width-.16, .406, head, 14.6, BLUE if i % 2 == 0 else TEAL, True, "c")
        txt(s, x+.06, y+.57, width-.12, .365, body, 12.35, TEXT, False, "c")
        x += width


def demos(s, no, page, d):
    a, n = d.desktop, d.nn
    x, y, w, bot = 8.598, .976, W-M-8.598, 6.103
    if no in (8, 9, 10):
        framed(s, IMAGES[no][0], M, y, 7.90, .075)
    if no == 6:
        pair(s, no, [
            ("纯黑星图与居中的毛玻璃登录卡", "悬停高亮依赖节点，点击背景看影响传播波纹"),
            ("用 GitHub 链接接入双仓", "粘贴链接并确认，平台自动克隆"),
            ("侧边栏切换仓库", "同步远端分支时保留本地工作区"),
        ])
    elif no == 7:
        pair(s, no, [
            (f"{a['files']} 个生产文件", f"另有 {a['test_files']} 个测试文件"),
            (f"{a['lines']:,} 行 Kotlin 代码", f"冷构建拓扑用时 {d.ds:.2f} 秒"),
            (f"{a['l1_module_count']} 个 L1 模块 → {a['l2_subdomain_count']} 个 L2 子域", f"全仓共 {a['l3_node_count']} 个 L3 节点"),
            (f"{d.tables} 张 Room 表", f"{d.keys} 条外键关系，沿线查看关联表"),
        ], [.215, .248, .282, .255])
    elif no == 8:
        cards(s, x, y, w, bot, [
            ("LimingjieNN 的 Python 拓扑",
             f"{n['files']} 个生产文件，{n['lines']:,} 行代码。\n{d.deps} 对文件依赖，{d.ns:.2f} 秒生成拓扑。"),
            (f"固定版本 {d.nsha}",
             f"在 critic.py 第 {d.critic} 行选中类定义，\n行级批注保留文件路径和提交版本。"),
            ("在源码旁连续追问",
             "按提交区分会话上下文。点快捷提问，\n再从回答里的锚点跳回源码。")])
    elif no == 9:
        plate(s, x, y, w, bot-y)
        txt(s, x+.20, 1.142, w-.40, .428, "按仓库分配三级权限", 17.2, INK, True)
        txt(s, x+.20, 1.695, w-.40, .399, "可维护   /   可协作   /   仅浏览", 15.6, BLUE, True)
        txt(s, x+.20, 2.276, w-.40, .397, "现场账号的仓库范围与职责", 13.6, GRAY, True)
        for i, (user, desc) in enumerate((
                ("Admin", "管理全局账号和 AI 模型配置"),
                ("Student1", "维护双仓，不能自审"),
                ("Student2", "仅能看到 LimingjieNN"),
                ("Teacher1", "审阅双仓，无开发写入入口"),
                ("Teacher2", "只读访问 LimingjieDesktop"))):
            top = 2.793+i*.624
            plate(s, x+.18, top, w-.36, .009, LINE, None, 0)
            txt(s, x+.18, top+.11, 1.02, .39, user, 13.1, TEAL if i > 2 else BLUE, True)
            txt(s, x+1.23, top+.11, w-1.32, .39, desc, 12.5, TEXT)
    elif no == 10:
        cards(s, x, y, w, bot, [
            (f"TinyDB 公开案例 B · PR {d.pr}",
             f"更新和删除时跳过缺失的文档 ID。\n{d.pair}"),
            (d.chain,
             f"直接调用方标有「自身也有改动」。\n{d.location}"),
            ("作用域剪枝排除同名误报",
             "Table.update_multiple 里调用的是\n字典的 dict.update。点节点可回看两版源码。")], size=13.05)
    elif no == 11:
        pair(s, no, [
            ("Table.update", d.flow("update")),
            (f"Table.upsert   {d.flow('upsert')}", f"Table.remove   {d.flow('remove')}"),
            ("前后对照 / 旧图标红 / 原始旧图", "双图同步缩放，点节点跳到新旧代码行"),
        ], [.242, .392, .366])
    elif no == 12:
        pair(s, no, [
            (f"Cobertura XML 匹配版本 · {d.changed}",
             f"覆盖 {d.hit}/{d.count} 个变更行，L{d.missing} 未覆盖。已有测试与建议分栏"),
            ("AI 修改记录", "保留原始要求、来源与 raw_log"),
            ("Teacher1 签署后冻结原报告", "一键脱敏导出 Markdown / JSON"),
        ], [.394, .274, .332])
    action(s, page)


def quality(s, d):
    framed(s, COV, M, 1.005, 6.25, .045)
    x, w = 6.89, 3.50
    plate(s, x, 1.005, w, 2.99)
    txt(s, x+.16, 1.131, w-.32, .49, f"{d.passed} 项单元测试全部通过", 17.2, BLUE, True)
    txt(s, x+.16, 1.735, w-.32, .355, f"前后端共 {d.files} 个测试文件", 13.4, GRAY)
    txt(s, x+.16, 2.256, w-.32, .392, "Playwright 端到端验收", 14.35, INK, True)
    txt(s, x+.16, 2.717, w-.32, .612, "独立端口和临时数据库，\n验证开发者提交与审核者签署。", 12.9)
    txt(s, x+.16, 3.464, w-.32, .368, "GitHub Actions 自动检查门禁", 13, TEAL, True)
    framed(s, PERF, M, 4.167, 9.90, .045)
    # 手机截图完整放入深色机框，不以遮罩覆盖截图四角。
    x, w = 10.548, W-M-10.548
    plate(s, x, 1.005, w, 6.152)
    plate(s, x+.068, 1.114, w-.136, 4.955, BLACK, EDGE, .218)
    picture(s, 12, x+(w-2.116)/2, 1.296, 2.116)
    txt(s, x+.04, 6.213, w-.08, .39, d.phone, 16.7, INK, True, "c")
    txt(s, x+.032, 6.686, w-.064, .327, "移动端纵向拓扑", 12.9, TEAL, True, "c")


def closing(s, d):
    txt(s, M, 1.054, 7.19, .48, "项目成果", 18.2, SKY, True)
    txt(s, 7.79, 1.054, 5.04, .48, "后续扩展方向", 18.2, CYAN, True)
    items = [
        ("Python 与 Kotlin 双语言图谱", "从架构和 ER 图追到调用链，逐个函数对比两版 CFG。", "支持 TypeScript / JavaScript 静态解析"),
        ("F1–F10 十大功能与五账号分级权限", "双主题工作台保留 AI 修改记录，审核者签署后冻结原报告。", "对接 GitHub / GitLab 的远端 PR"),
        (f"{d.passed} 项单测通过，Docker 一键部署",
         f"后端行覆盖率 {d.bl:.2f}%，前端行覆盖率 {d.fl:.2f}%。", "并排对比多个版本的历史审阅报告"),
    ]
    for i, (head, body, extension) in enumerate(items):
        y = 1.708+1.37*i
        plate(s, M, y, 7.16, 1.217, DARK, EDGE)
        txt(s, M+.22, y+.114, 6.72, .494, head, 17.2, WHITE, True)
        txt(s, M+.22, y+.694, 6.72, .364, body, 13.55, SILVER)
        plate(s, 7.785, y, W-M-7.785, 1.217, DARK, EDGE)
        txt(s, 7.966, y+.367, .47, .48, f"0{i+1}", 16, CYAN, True)
        txt(s, 8.534, y+.32, 4.31, .575, extension, 14.55, WHITE, True)
    plate(s, M, 6.009, CW, .621, "#0F2034", None, .09)
    txt(s, M+.187, 6.092, 4.69, .45, DEPLOY, 15.3, CYAN, True)
    txt(s, 5.436, 6.092, 7.28, .45, REPO_URL+" · MIT License", 14.3, SILVER, False, "r")
    txt(s, 6.17, 6.835, 6.76, .45, "感谢各位老师与同学 · 欢迎交流指导", 16.1, WHITE, True, "r")


def build_ppt(d, plan):
    doc = Presentation()
    doc.slide_width, doc.slide_height = Inches(W), Inches(H)
    doc._element.set("autoCompressPictures", "0")
    meta = doc.core_properties
    meta.title, meta.subject, meta.language = PRODUCT+" 项目汇报", SUBTITLE, "zh-CN"
    meta.author, meta.comments = PRODUCT, ""
    for i, p, span in schedule(plan):
        s = add_slide(doc, i, p)
        if i == 1:
            cover(s)
        elif i == 2:
            motivation(s, d)
        elif i == 3:
            architecture(s)
        elif i == 4:
            mechanisms(s, d)
        elif i == 5:
            overview(s)
        elif i in DEMO:
            demos(s, i, p, d)
        elif i == 13:
            quality(s, d)
        elif i == 14:
            closing(s, d)
        tf = s.notes_slide.notes_text_frame
        tf.text = notes(p, span)
        for paragraph in tf.paragraphs:
            paragraph.space_after = paragraph.space_before = Pt(0)
            paragraph.line_spacing = Pt(13.4)
            for run in paragraph.runs:
                style(run, 9.5, INK, False)
    # 在内存中构建 ZIP，再统一包内时间戳，避免临时文件与多余副本。
    raw = io.BytesIO()
    doc.save(raw)
    with ZipFile(raw) as src, ZipFile(PPT, "w", ZIP_DEFLATED) as dst:
        for name in src.namelist():
            info = ZipInfo(name, (2026, 12, 30, 0, 0, 0))
            dst.writestr(info, src.read(name), compress_type=ZIP_DEFLATED)



AI_TERMS = "赋能 闭环 全链路 范式 沉浸式 降维打击 护城河 重塑 痛点直击 以图谱之眼 一屏洞察 丝滑体验 矩阵式 三维度".split()
DEFENSE_TERMS = "尚未完成 暂未实现 存在不足 已知局限 未纳入 不代表证明 存在缺口 无法穷尽 暂不支持 待补齐 局限 缺口".split()
PLACEHOLDERS = "TODO TBD Lorem FIXME placeholder 单击此处 点击添加 待填写".split()
# 不把正常的数字、井号、向右箭头或带圈页序号当作表情。
EMOJI = re.compile(
    r"[#*0-9]\ufe0f?\u20e3|[\U0001F000-\U0001FAFF\U000E0020-\U000E007F"
    r"\u231a\u231b\u2328\u23cf\u23e9-\u23f3\u23f8-\u23fa\u24c2\u25aa\u25ab\u25b6\u25c0"
    r"\u25fb-\u25fe\u2600-\u27bf\u2934\u2935\u2b05-\u2b07\u2b1b\u2b1c\u2b50\u2b55"
    r"\u3030\u303d\u3297\u3299\ufe0f\u200d\u20e3\u203c\u2049\u2139\u2194-\u2199\u21a9\u21aa]")
OPENINGS = re.compile(r"(?:^|[。！\n])\s*(?:你是否|您是否|大家是否|你有没有|有没有想过|试想|如何才能|如何让|为什么|改了一行代码影响哪|究竟|难道|到底)", re.M)
PARALLEL = re.compile(r"(?<![\u4e00-\u9fff])(?:[\u4e00-\u9fff]{4}\s*[、，,·。]\s*){2,}[\u4e00-\u9fff]{4}(?![\u4e00-\u9fff])")


def text_scan(value, skip_titles=False):
    prose = re.sub(r"^### [1-6]\. [^\n]+$", "", value, flags=re.M) if skip_titles else value
    return {
        "ascii_question": prose.count("?"), "fullwidth_question": prose.count("？"),
        "ai_terms": sum(value.count(word) for word in AI_TERMS),
        "defensive_terms": sum(value.count(word) for word in DEFENSE_TERMS),
        "emoji": len(EMOJI.findall(value)),
        "placeholders": sum(value.casefold().count(term.casefold()) for term in PLACEHOLDERS),
        "rhetorical_openings": len(OPENINGS.findall(prose)),
        "four_character_slogans": len(PARALLEL.findall(value)),
    }


def layout_measure(frame, width, height, margins, note=False):
    """尺寸以 pt 计。正文不自动折行，按每个 run 的实际字形宽度和行高测量。
    备注允许按中英文分词换行。所有行保留至少 3% 横向余量及 1 pt 纵向余量。
    """
    left, right, top, bottom = [v/12700 for v in margins]
    available_w = width/12700-left-right
    available_h = height/12700-top-bottom
    scale = 8
    h = 0
    max_width = 0
    missing = set()
    for p in frame.paragraphs:
        line_width = ink = 0
        line_count = 1
        for run in p.runs:
            r = run.font
            require(r.name == FACE and r.size is not None, f"字体异常 {run.text}")
            f = font(round(r.size.pt*scale), bool(r.bold))
            missing.update(ch for ch in run.text if ord(ch) not in cmap(bool(r.bold)) and not ch.isspace())
            ink = max(ink, sum(f.getmetrics())/scale)
            pieces = re.findall(r"[A-Za-z0-9_]+|.", run.text) if note else [run.text]
            for piece in pieces:
                ax, ay, bx, by = f.getbbox(piece)
                dx = max(f.getlength(piece), bx-min(0, ax))/scale
                if note and line_width and (line_width+dx)*1.03+1 > available_w:
                    max_width = max(max_width, line_width)
                    line_count += 1
                    line_width = 0
                line_width += dx
        max_width = max(max_width, line_width)
        spacing = p.line_spacing
        line_height = spacing.pt if hasattr(spacing, "pt") else ink*(spacing or 1)
        h += max(line_height, ink)*line_count + ((p.space_before or 0)+(p.space_after or 0))/12700
    return (max_width*1.03+1, available_w, h+1, available_h, "".join(sorted(missing)))


def elements(collection):
    for obj in collection:
        if obj.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from elements(obj.shapes)
        else:
            yield obj


def shape_text(obj):
    if obj.has_table:
        return "\n".join(c.text for c in obj.table.iter_cells())
    return obj.text if obj.has_text_frame else ""


def verify_presentation(pptx_path=PPT, script_path=SCRIPT, build_warnings=()):
    """只用落盘产物和重新读取的源数据验收，可单独调用。"""
    d = Evidence()
    plan = pages(d)
    deck = Presentation(str(pptx_path))
    md = script_path.read_text(encoding="utf-8")
    errors = []

    def check(ok, message):
        if not ok:
            errors.append(message)

    check(len(deck.slides) == len(plan) == 14, "页数")
    check((deck.slide_width, deck.slide_height) == (Inches(W), Inches(H)), "页面尺寸")
    report = {
        "slides": len(deck.slides), "inches": [round(deck.slide_width.inches, 3), round(deck.slide_height.inches, 3)],
        "font": FACE, "inputs": {
            "metrics_and_gate": {"passed": d.passed, "files": d.files, "threshold": d.limit,
                                 "line_pct": [d.bl, d.fl], "branch_pct": [d.bb, d.fb], "margin_pp": d.gaps},
            "repo_topology_ms": {r["short_sha_8"]: r["build_time_ms"] for r in (d.desktop, d.nn)},
            "tinydb": {"pair": d.pair, "chain": d.chain, "anchor": d.location, "cfg": d.graphs,
                       "core_ms": d.core, "total_ms": d.total, "test_hints": d.tests["total"]},
            "screenshot_10": [d.scope, d.changed, f"L{d.missing}", d.scope_values],
            "ci": {"clean_s": d.clean, "repeat_s": d.repeat, "reduction_percent": d.saved,
                   "identical_zip_bytes": d.zip_size, "identical_dist_hashes": d.dist}},
        "charts": {}, "warnings": list(build_warnings)}
    labels = []
    for c in charts(d):
        path = source(c.name)
        check(path.is_file(), "缺图 "+c.name)
        if not path.is_file():
            continue
        with Image.open(path) as im:
            resolution = im.info.get("dpi", ())
            deviation = min(ImageStat.Stat(im.convert("RGB")).stddev)
            equal = im.mode == c.image.mode and im.tobytes() == c.image.tobytes()
            check(equal, f"{c.name} 像素与重绘结果不同")
            check(im.size == CHART_SIZES[c.name] and len(resolution) == 2 and
                  all(abs(v-DPI) < .01 for v in resolution) and deviation > 12, f"{c.name} 尺寸、DPI 或空白")
            report["charts"][c.name] = {"px": im.size, "dpi": [round(v, 2) for v in resolution],
                "min_stddev": round(deviation, 1), "labels": len(c.labels), "pixel_match": equal,
                "overlaps": sum("相交" in s for s in c.errors), "out_of_bounds": sum("越界" in s for s in c.errors),
                "missing_glyphs": sum("缺字" in s for s in c.errors)}
        labels.extend(v for v, r in c.labels)
        errors.extend(c.name+" "+err for err in c.errors)
    check(not build_warnings, "生成出现告警")
    check(len(report["charts"]) == 3, "图表数")
    check(all(image_size(k) == ((780, 1688) if k == 12 else (2880, 1800)) for k in SHOTS_BY_ID),
          "实机截图尺寸")
    q_section = "## 常见答辩 Q&A"
    main, _, qa_part = md.partition(q_section)
    qs = re.findall(r"^### ([1-6])\. [^?？\n]+[?？]$", qa_part, flags=re.M)
    answers = re.sub(r"^### [1-6]\. [^?？\n]+[?？]$", "", qa_part, flags=re.M)
    check(md.count(q_section) == 1 and qs == list("123456") and len(re.findall(r"^### ", md, re.M)) == 6
          and len(re.findall("[?？]", md)) == 6, "答辩六个标题")
    sections = re.split(r"(?m)^## 第 (\d+) 页 · ([^\n]+)\n", main)
    parts = {int(i): (title, body) for i, title, body in zip(sections[1::3], sections[2::3], sections[3::3])}
    times = re.findall(r"(?m)^\| (\d+) \| (.+?) \| (\d\d:\d\d–\d\d:\d\d) \| (\d+) 秒 \|$", sections[0])
    check(len(times) == len(parts) == 14 and md == manuscript(d, plan), "时间表、页标题或讲稿内容漂移")
    spoken, from_notes, actions, paths, titles = [], [], [], [], []
    slide_words, note_words = [], []
    geom = dict(shapes=0, tables=0, table_cells=0, text_boxes=0, notes_checked=0,
                out_of_bounds=0, invalid_overlaps=0, text_overflows=0, missing_glyphs=0)
    pictures = []
    image_names = set()
    ratio_errors = []

    def measure(obj, w, h, ref, note=False, cell=False):
        tf = obj.text_frame
        holder = obj if cell else tf
        margins = (holder.margin_left, holder.margin_right, holder.margin_top, holder.margin_bottom)
        need_w, actual_w, need_h, actual_h, missing = layout_measure(tf, w, h, margins, note)
        if need_w > actual_w or need_h > actual_h:
            geom["text_overflows"] += 1
            errors.append(f"{ref} 需 {need_w:.1f}×{need_h:.1f} pt，可用 {actual_w:.1f}×{actual_h:.1f} pt")
        if missing:
            geom["missing_glyphs"] += len(missing)
            errors.append(f"{ref} 缺字 {missing}")

    for no, (s, page) in enumerate(zip(deck.slides, plan), 1):
        objects = list(elements(s.shapes))
        notes_objs = list(elements(s.notes_slide.shapes))
        visible = "\n".join(shape_text(o) for o in objects)
        slide_words.append(visible)
        note_words.append("\n".join(shape_text(o) for o in notes_objs))
        geom["shapes"] += len(objects)
        boxes = []
        pix = []
        for obj in objects:
            ref = f"{no} 页 {obj.name}"
            rect = (obj.left, obj.top, obj.left+obj.width, obj.top+obj.height)
            if min(obj.width, obj.height) <= 0 or not contains((0, 0, deck.slide_width, deck.slide_height), rect):
                geom["out_of_bounds"] += 1
                errors.append(ref+" 越界")
            empty_plate = (obj.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE and not shape_text(obj).strip()
                           and obj.auto_shape_type in (MSO_SHAPE.RECTANGLE, MSO_SHAPE.ROUNDED_RECTANGLE))
            boxes.append((obj.name, rect, empty_plate))
            if obj.has_table:
                geom["tables"] += 1
                tbl = obj.table
                for i, row in enumerate(tbl.rows):
                    for j, cell in enumerate(row.cells):
                        geom["table_cells"] += 1
                        measure(cell, tbl.columns[j].width, row.height, ref+f" {i+1}/{j+1}", cell=True)
            elif obj.has_text_frame and obj.text:
                geom["text_boxes"] += 1
                measure(obj, obj.width, obj.height, ref)
            if obj.shape_type == MSO_SHAPE_TYPE.PICTURE:
                pix.append(obj)
        for (na, a, base), (nb, b, _) in combinations(boxes, 2):
            # 只豁免较低层的空底板对前景的完整包含，前景相互遮挡始终报错。
            if intersects(a, b) and not (base and contains(a, b)):
                geom["invalid_overlaps"] += 1
                errors.append(f"{no} 页重叠 {na} / {nb}")
        wanted = IMAGES.get(no, [])
        check(len(pix) == len(wanted), f"{no} 页配图数量")
        for obj, key in zip(pix, wanted):
            path = source(key)
            iw, ih = image_size(key)
            err = abs(obj.width*ih/(obj.height*iw)-1)*100
            ratio_errors.append(err)
            no_crop = not any((obj.crop_left, obj.crop_right, obj.crop_top, obj.crop_bottom))
            identical = obj.image.blob == path.read_bytes()
            check(no_crop and identical and err < .5 and obj.name == path.name, f"{no} 页配图 {path.name}")
            image_names.add(path.name)
            pictures.append((no, path.name, identical, no_crop))

        for obj in notes_objs:
            if obj.has_text_frame and obj.text:
                geom["notes_checked"] += 1
                measure(obj, obj.width, obj.height, f"{no} 页备注", note=True)
        title = [obj.text for obj in objects if obj.name == "标题"]
        titles.extend(title)
        heading, body = parts.get(no, ("", ""))
        check(title == [heading] == [page.title], f"第 {no} 页标题")
        note = s.notes_slide.notes_text_frame.text
        seconds = re.search(r"建议 (\d+) 秒  ·  (\d\d:\d\d–\d\d:\d\d)", note)
        match = re.search(r"\*\*(\d\d:\d\d–\d\d:\d\d) · (\d+) 秒\*\*", body)
        if seconds and match and no <= len(times):
            span = seconds[2]
            from_notes.append(int(seconds[1]))
            spoken.append(int(match[2]))
            check(times[no-1] == (str(no), heading, span, seconds[1]) and span == match[1] and
                  span == clock(sum(spoken[:-1]))+"–"+clock(sum(spoken)) and page.seconds == spoken[-1] and
                  note == notes(page, span) and page.speech in body and page.cue in body, f"{no} 页备注、正文或用时")
        else:
            errors.append(f"{no} 页缺少时长")
        if "**现场浏览器实操动作**" in body:
            actions.append(no)
            check(body.count("**现场浏览器实操动作**") == 1 and f"预计 {page.operation} 秒" in body
                  and 0 < page.operation <= page.seconds and "鼠标" in page.cue and "指向" in page.cue
                  and "点" in page.cue and "现场浏览器实操动作" in note, f"{no} 页实操内容")
        if "现场操作路径" in visible:
            paths.append(no)
            path = [o for o in objects if o.name == "操作步骤"]
            check(len(path) == 1 and path[0].text == page.path and path[0].top >= Inches(6.29)
                  and "→" in page.path and "指向" in page.path and
                  any(r[0] in page.path and r[0] in page.cue for r in ROLES), f"第 {no} 页操作条")
        if no == 5:
            check(visible.count(PASSWORD) == 5 and all(r[0] in visible for r in ROLES) and
                  all(group in visible for group in ("F1–F3", "F4 / F7", "F4 / F8", "F1 / F2",
                                                     "F5–F7", "F8–F10")), "功能和演示账号")
        if no in (1, 14):
            check(str(s.background.fill.fore_color.rgb) == BLACK[1:], f"{no} 页深色底")
        else:
            check(str(s.background.fill.fore_color.rgb) == PAPER[1:], f"{no} 页纸底")
        if no != 14:
            check("后续扩展方向" not in visible+note, "扩展方向位置")
    check(len(pictures) == 16 and len(image_names) == 15 and len(image_names-set(CHART_SIZES)) == 12,
          "配图去重或嵌入次数")
    check(sum(spoken) == sum(from_notes) == 540 and spoken == from_notes and len(spoken) == 14,
          "总时长或备注时长")
    check(paths == actions == list(DEMO) and len(qs) == 6 and md.count("**现场浏览器实操动作**") == 7,
          "实操页或答辩数")
    check(geom["notes_checked"] == 14 and geom["tables"] == 2, "备注或表格数量")
    raw = "\n".join(slide_words+note_words+labels)
    scores = {"pptx_including_notes_and_charts": text_scan(raw), "manuscript_except_question_marks_in_headings": text_scan(md, True),
              "body_question_marks": len(re.findall("[?？]", main)),
              "answer_question_marks": len(re.findall("[?？]", answers)),
              "notes_question_marks": len(re.findall("[?？]", "\n".join(note_words)))}
    check(not any(sum(z.values()) if isinstance(z, dict) else z for z in scores.values()), "风格扫描出现命中")
    for word in AI_TERMS+DEFENSE_TERMS+PLACEHOLDERS:
        check(word.casefold() not in (raw+"\n"+md).casefold(), f"禁词 {word}")
    check(not re.search(r"56\.0%|28\.2%", raw+md), "旧版局部覆盖率")
    report.update(style=scores, geometry=geom, titles=titles, timings={
        "script_s": spoken, "notes_s": from_notes, "total_s": sum(spoken),
        "action_blocks": actions, "operation_bars": paths, "questions": len(qs)},
        pictures={"count": len(pictures), "unique": len(image_names), "unique_screenshots": len(image_names-set(CHART_SIZES)),
                  "unique_charts": len(image_names & set(CHART_SIZES)), "identical": sum(v[2] for v in pictures),
                  "uncropped": sum(v[3] for v in pictures), "max_aspect_error_pct": round(max(ratio_errors, default=0), 7),
                  "by_page": {k: [name for i, name, _, _ in pictures if i == k] for k in IMAGES}},
        bytes={p.name: p.stat().st_size for p in [Path(__file__), pptx_path, script_path,
                                                *(source(key) for key in CHART_SIZES)] if p.is_file()},
        errors=errors, error_count=len(errors), status="FAIL" if errors else "PASS")
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    require(not errors, f"验收失败，共 {len(errors)} 项。详见 JSON。")
    return report


def main():
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        d = Evidence()
        plan = pages(d)
        make_charts(d)
        build_ppt(d, plan)
        SCRIPT.write_text(manuscript(d, plan), encoding="utf-8")
    verify_presentation(build_warnings=[str(w.message) for w in captured])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()

