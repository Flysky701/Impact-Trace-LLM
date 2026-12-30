"""本地重建 14 页汇报和配套讲稿。入口只写 覆盖率配图、PPTX 和 Markdown。
运行 python -B scripts/build_presentation.py。验收 JSON 仅写标准输出。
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
COV = "coverage-chart.png"
DPI = 300
CHART_SIZES = {COV: (1875, 870)}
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
    "05-limingjie-nn-and-chat", "06-rbac-admin-modal", "07-update-impact",
    "08-start-compare", "09-auto-check", "10-checks-coverage",
    "11-ai-change-and-review", "12-mobile-responsive"), 1))
SHOTS_BY_ID[13] = "01-landing-hero-light"
IMAGES = {1: [13], 6: [13, 2], 7: [3, 4], 8: [5], 9: [6],
          10: [7], 11: [8, 9], 12: [10, 11], 13: [COV, 12]}
DEMO = range(6, 13)
PRODUCT = "Impact-Trace-LLM"
SUBTITLE = "基于 LLM 与代码知识图谱的软件变更影响与 Git 审阅平台"
DEPLOY = "docker compose up -d --build"
PUBLIC_URL = "https://124.220.94.156/"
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

        case = read(SHOTS/"update-case.json")
        self.base, self.head = case["base"][:8], case["head"][:8]
        same((self.base, self.head), ("5a580f70", "16439f12"), "新增检查更新功能")
        self.parse_errors = case["parseErrors"]
        self.impact = case["impact"]
        self.chain = self.impact["chain"]
        anchor = self.impact["anchor"]
        self.location = f"{anchor['path']}:L{anchor['line']}-L{anchor['end']}"
        same((self.chain, self.impact["distance"], self.location, self.impact["alsoChanged"]),
             ("DesktopAppGraph.performAppUpdateCheck → DesktopAppGraph.start", 1,
              "desktop/app/src/main/kotlin/com/landosol/toolbox/desktop/app/DesktopAppGraph.kt:L486-L546", True), "启动入口")
        self.graphs = case["nodes"] + case["edges"]
        same(self.graphs, [17, 19, 18, 21], "DesktopAppGraph.start")
        self.hit, self.count = case["hit"], case["count"]
        same((self.hit, self.count, case['rate']), (304, 749, 40.59), '检查更新定向测试')
        self.changed = f"{self.hit/self.count:.1%}"
        self.scope = "桌面端 app 与 platform 模块"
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
        self.critic = 166
        self.phone = " × ".join(str(v//2) for v in image_size(12))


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


def charts(d):
    yield coverage_chart(d)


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
    a, n = d.desktop, d.nn
    back, front = d.sides
    return [
        Page(PRODUCT, 20,
             "各位老师、同学，大家好。我平时维护一个 Kotlin 桌面应用和一个 Python 项目。改完一段代码，我常常得沿着调用关系往回翻。为了让这一步快一点，我做了 Impact-Trace-LLM。",
             "指向居中的毛玻璃登录卡，再指向浅色背景上的星图。借图中的亮点和波纹说明代码知识图谱的两种交互。"
             "移动鼠标会高亮依赖节点和连线，点击背景会触发影响传播波纹。"),
        Page("项目起因与课程目标", 34,
             f"左边是我平时维护的两个仓库。LimingjieDesktop 有 {d.dw} 万行 Kotlin 代码。"
             "从界面一路翻到数据库，中间会经过好几个模块。光看目录，很难把表之间的关系连起来。"
             f"LimingjieNN 有 {d.nw} 万行 Python 代码。改完一个函数，我还得把受影响的调用方和测试记录找出来，交给审阅的人。"
             "所以我把读代码和审阅改动放在了同一个工作台里。",
             "从左边两个项目移到右表，点出 Web 系统、十项功能、五个账号和行覆盖率。",
             facts=f"两个仓库的统计版本分别为 {d.dsha} 和 {d.nsha}。课程要求前后端行覆盖率分别达到 {d.limit:.1f}%。"),
        Page("系统架构与技术选型", 37,
             "打开架构拓扑时，浏览器向后端请求指定版本的代码。后端先检查仓库权限，再用 Git 读取对应提交。"
             "分析引擎解析源码，找出模块和调用关系，前端把它们画成图。同一个提交再打开时，后台可以直接读取缓存。"
             "这一步不用接大模型。需要解释某段代码或继续追问时，才用到右边这条分支。",
             "从浏览器沿箭头往下讲，指出左边的 Git 仓库和右边可选的模型服务。",
             facts=f"FastAPI 有 {d.routes} 个 API 路由，SQLite 有 {d.business} 张业务表。Git 按提交读取快照，不切换工作区。未接入模型也能分析、签署和导出。"),
        Page("给桌面软件加上「检查更新」功能", 44,
             "假设我们给桌面软件加一个按钮，叫检查更新。比如我装的是 2.1.1，点一下，软件查到最新版本是 2.1.2，就会提示我查看新版。"
             "如果两个版本一样，就显示已是最新版本。如果断网了，软件根本没拿到版本号，这时应该提示检查失败。"
             "只测这个按钮还不够。这次提交还加了启动时自动检查。它和按钮用的是同一段代码，但自动检查失败时只记日志，不打断用户。",
             "先指向表里的三个结果，再指向下方的启动检查。强调断网时两种入口的表现不同。",
             facts=f"LimingjieDesktop 的 {d.base} 和 {d.head} 两次提交。版本号仅为举例。AppUpdateUi.kt 第 252–258 行给出三种提示，DesktopAppGraph.kt 第 471–473 行区分手动和自动失败。"),
        Page("分配账号与操作任务", 29,
             "我用 Student1 打开两个仓库，先看桌面项目的架构，再打开 Python 源码。换到其他账号时，左边的仓库列表会跟着变。"
             "最后回到检查更新的例子，检查代码和测试结果，再由 Teacher1 签署。上面六步对应课程的十项功能。",
             f"线上学生和教师账号共用密码 {PASSWORD}，Admin 使用独立密码。提前打开各角色独立的浏览器会话，统一使用浅色主题。",
             facts="Teacher1 在 LimingjieDesktop 有协作权限，可以审阅签署。"),
        Page("登录并从 GitHub 接入两个仓库", 43,
             "登录页上这张星图展示了代码之间的依赖。鼠标移到这里，附近的节点和连线就亮了。"
             "再点一下背景，大家看波纹是怎么从一个节点传到下一个节点的。"
             "现在我在中间这张毛玻璃卡片上用 Student1 登录。管理员已经用 GitHub 链接接入了两个仓库。"
             "点左栏的名字就能切换仓库。这里同步远端分支用的是 Git fetch，本地改动会保留。",
             "确认右上角已切到浅色主题，用鼠标指向星图中的依赖节点，等依赖节点和连线高亮后，点击背景展示影响传播波纹。"
             f"在居中的毛玻璃登录卡上用 Student1 / {PASSWORD} 登录。线上已接入 LimingjieDesktop 和 LimingjieNN，直接查看左栏。"
             "在左栏切换两个仓库，回到 LimingjieDesktop。在「合并请求」点「新建分析」，选 Pull Request，点「同步远端分支」。回到「架构拓扑」。",
             30, f"鼠标指向依赖节点 → 点击星图背景看传播波纹 → 在居中的毛玻璃卡片上用 Student1 / {PASSWORD} 登录\n"
                 "在左栏切换两个已接入的仓库 → 回到 LimingjieDesktop → 在「新建分析」里点「同步远端分支」",
             "已接入的演示环境可用现有双仓展示切换和同步。克隆耗时随网络变化，讲解时可切到已准备好的同版本工作台。"),
        Page("展开项目模块，查看数据库表关系", 38,
             "第一次打开拓扑，后台会自动解析代码，按目录和文件名给模块起名，不用调用大模型。"
             f"这个项目还配了中文名称。双击「{d.hub_name}」，就能展开下面的子模块。"
             f"再看右边的数据库图。这里有 {d.tables} 张表和 {d.keys} 条外键。沿着 accounts 表的连线，就能找到相关的记录。",
             f"Student1 打开 LimingjieDesktop。双击左侧「{d.hub_name}」，鼠标指向中间的「界面交互」。"
             f"点「数据模型拓扑」，选择「纵向 TB」和「适应画布」。指向下方 {d.account} 主表，沿外键向上移动。",
             21, f"Student1 在 LimingjieDesktop 双击「{d.hub_name}」→ 指向 L2 子域「界面交互」\n"
                 f"切到「数据模型拓扑」→ 选「纵向 TB」→ 指向底部 {d.account} 主表和图中的 {d.keys} 条外键连线",
             f"仓库名默认取自链接。模块名来自已有配置、目录、文件名和代码符号，匹配不到时会显示通用名称。固定提交缓存拓扑，工作区每次重建。{d.dsha} 版本有 {a['files']} 个生产文件、{a['test_files']} 个测试文件、{a['lines']:,} 行代码和 {a['l3_node_count']} 个 L3 节点。冷构建耗时 {a['build_time_ms']:,.2f} ms。"),
        Page("打开 Python 源码，选中代码提问", 36,
             f"切到 LimingjieNN，我打开 critic.py。第 {d.critic} 行是多头注意力类的定义。"
             "点行号旁边的加号，右边就带上了这个文件、这行代码和当前提交。"
             "我可以先让模型解释这段实现，再接着追问它的调用方。点回答里的源码位置就能跳回去。"
             "要留给同学一起看的内容，我会写在旁边的问题批注里。",
             f"Student1 在左栏选 LimingjieNN，点「代码仓库」，搜索 critic.py 并打开 {d.path}。点第 {d.critic} 行旁的加号，"
             f"在「问答与批注」选「对话问答」。鼠标指向右上角 {d.nsha} 和底部焦点，展示快捷提问，展开预备的多轮会话并点源码锚点，再切到「问题批注」。",
             23, f"Student1 切到 LimingjieNN → 点「代码仓库」→ 打开 critic.py 第 {d.critic} 行 → 展开「问答与批注」\n"
                 f"指向右侧固定版本 {d.nsha} → 展示多轮对话 → 点击回答里的源码锚点，跳回对应行",
             f"{n['files']} 个生产文件、{n['test_files']} 个测试文件、{n['lines']:,} 行代码，{n['l1_module_count']} 个 L1 模块、{n['l2_subdomain_count']} 个 L2 子域、{d.deps} 对文件依赖。冷构建耗时 {n['build_time_ms']:,.2f} ms。"),
        Page("切换账号，核对各自能访问的仓库", 37,
             "这里我用 Admin 打开成员与权限。上面选仓库，下面给每个成员分配维护、协作或只读权限。"
             "大家看左侧。换到 Student2，只剩下 Python 项目。换到 Teacher2，只有桌面端，而且只能浏览。"
             "Student1 维护两个仓库，自己的改动交给 Teacher1 审阅。这样，提交代码和签署意见就分给了两个人。",
             "切到已登录的 Admin 会话，点击右上角「成员与权限」。先指向「全局用户管理」，再点「仓库成员权限」，选中仓库，展开成员旁的下拉框展示三级权限。"
             "切到已按分工配置的 Student2 和 Teacher2 会话，鼠标分别指向左侧唯一的仓库，再指向 Teacher2 的只读工作台。",
             23, "用 Admin 打开「成员与权限」→ 选仓库，展开权限列表 → 切 Student2，指向左侧的 LimingjieNN\n"
                 "再切 Teacher2 → 指向左栏唯一的 LimingjieDesktop，展示只读视图",
             "弹窗展示分配入口。切换账号时以演示环境的仓库分工为准。Admin 同时管理全局账号和 AI 模型配置。"),
        Page("找出手动检查和自动检查共用的代码", 42,
             "回到检查更新这个例子。左边是加功能之前和之后的两次提交。我们要找出改动版本检查代码后，需要重新测试的操作。"
             "看下面两行，第一行对应设置页的按钮，第二行对应软件启动。两行左边都是同一个检查函数。"
             "所以即使按钮点起来没问题，我们也得重启一次软件，看看自动检查的表现。",
             f"Student1 打开 LimingjieDesktop 的「合并请求」，点检查更新任务。鼠标指向旧版 {d.base} 和新版 {d.head}。"
             "点「影响与总览」，找到 requestAppUpdateCheck 和 start，分别打开 DesktopAppGraph.kt 第 430 行和第 486 行，核对两处调用。",
             25, f"Student1 打开 LimingjieDesktop 的检查更新任务 → 对比新增功能前后的提交 {d.base} 和 {d.head}\n"
                 "点「影响与总览」→ 指向手动请求和启动两行 → 打开 DesktopAppGraph.kt，核对两处调用",
             f"{d.location}。平台从共用函数反查调用方。第 442 行与第 537 行都调用 performAppUpdateCheck。两版合计有 {d.parse_errors} 个文件报解析错误，候选列表截断至 25 条。这两处调用已对照新版源码核实。"),
        Page("对照新旧启动流程，查看何时自动检查更新", 37,
             "左图是完整的启动流程，右图把变化放大了。看右边绿色的判断框，旧版没有这一步。"
             "新版会先看当前启动方式是否允许检查，再看用户有没有打开自动检查。条件都满足，软件等两秒半再查。"
             "所以我们可以关掉自动检查再重启一次，确认它不会自己去查，然后点设置页的按钮，确认仍能手动检查。",
             "Student1 点「前后流程图 Diff」，找到 DesktopAppGraph.start。点「前后对照」，鼠标指向新版绿色分支，放大并点击第 534 行，核对开关与延时。",
             21, "Student1 打开「前后流程图 Diff」→ 找到「启动」→ 在「前后对照」中指向新版绿色分支\n"
                 "点第 534 行查看条件 → 核对第 536 行的延时和第 537 行的自动检查调用",
             "DesktopAppGraph.kt 第 534 行要求 startupUpdates、dataOnly 和 autoCheckUpdates 同时为真。第 536 行延迟 2,500 毫秒。流程图折叠了回调，延时时长以源码为准。"),
        Page("核对检查更新的测试结果，签署并导出报告", 55,
             f"我在本机跑了 8 项测试，全部通过。测试模拟了网络响应，检查了版本号比较、主站不可用时切换备用来源等情况。"
             f"把覆盖率报告导进来，可以看到这次改动中有 {d.count} 行可执行代码，测试跑到了 {d.hit} 行。"
             "看下方的更新界面文件，283 行改动一行也没跑到。我们还得实际点按钮、重启软件，确认断网时的表现。右边是按这次改动整理的审阅练习。审核者签署后，原报告冻结，开发者就可以导出留档。",
             f"Student1 打开「检查与覆盖率」，点「导入覆盖率报告」，选择 {d.head} 的 coverage.xml，格式选自动识别。鼠标指向版本和变更行覆盖率。"
             "打开「检查更新 · 审阅练习」，查看 AI 修改记录示例。Teacher1 点「审阅签署」，如实填写测试状态和意见。"
             "切回 Student1，指向冻结提示，点「导出 Markdown」或「导出 JSON」。",
             40, "Student1 导入覆盖率 XML → 指向版本和变更行覆盖率 → 打开「检查更新 · 审阅练习」\n"
                 "Teacher1 查看修改记录并签署 → 切回 Student1 → 点「导出 Markdown」或「导出 JSON」",
             "本机用 Gradle 运行 AppUpdateCheckerTest，JaCoCo 统计 app 和 platform 模块。平台导入报告，不运行目标仓库的测试。AI 修改记录按真实差异和测试结果整理，未使用原始模型对话。"),
        Page("工程质量验证：测试覆盖率、性能与响应式适配", 58,
             f"刚才展示的是桌面软件检查更新的测试结果。现在看平台自己的测试。前后端共通过 {d.passed} 项单元测试。"
             f"后端行覆盖率 {d.bl:.2f}%，前端 {d.fl:.2f}%，都超过了课程要求的 {d.limit:g}%。分支覆盖率单独列在绿色的两根柱子上。"
             "我还用独立端口和临时数据库跑了浏览器验收，走了一遍开发者提交、审核者签署的流程。"
             f"看下方，两个自用仓库首次建图分别用了 {d.ds:.2f} 秒和 {d.ns:.2f} 秒。"
             f"右下角这组构建复用了依赖，耗时缩短了 {d.saved:.1f}%，两次产物的哈希一致。右边是手机页面，模块改成了上下排列。",
             f"先指左上的红线，再看下方的耗时对照表。最后指向 {d.phone} 窄屏中的「纵向 TB」和两个模块。",
             facts=f"后端 {back['test_files']} 个文件、{back['tests_passed']} 项通过，行 {frac(back['lines'])}，分支 {d.bb:.2f}%（{frac(back['branches'])}）。"
                   f"前端 {front['test_files']} 个文件、{front['tests_passed']} 项通过，行 {frac(front['lines'])}，分支 {d.fb:.2f}%（{frac(front['branches'])}）。共 {d.files} 个文件。\n"
                   f"独立 CI 干净构建 {d.clean:.3f} 秒，复用依赖 {d.repeat:.3f} 秒。"),
        Page("项目总结与后续扩展方向", 30,
             "刚才我们从设置页的检查更新按钮，找到了同样会检查版本的启动流程，再核对测试和审阅记录。大家可以沿着报告里的链接回到对应版本的源码。"
             "整套系统用一条 Docker 命令就能启动。接下来我想加上 TypeScript 和 JavaScript 解析，接入远端 PR，再把几次审阅的结果并排放在一起。感谢各位老师和同学，欢迎交流指导。",
             f"点击左下角的 {PUBLIC_URL} 可打开线上工作台。使用第 5 页的学生或教师账号登录。返回本页进入答辩。"),
    ]



def questions(d):
    return [
        ("新仓库建图需要接入大模型吗？",
         "不需要。首次打开架构拓扑时，后端用 Python AST 或 Kotlin Tree-sitter 解析源码。模块名来自配置、目录、文件名和代码符号。陌生仓库可能出现通用名称。大模型用于问答和可选的解读。"),
        ("为什么测过检查更新按钮，还要重启软件？",
         "手动检查和启动时自动检查共用版本检查代码。断网时，手动检查会提示失败，自动检查只记日志。两种入口都要验证。"),
        ("旧版和新版的流程图比较了什么？",
         "平台把两版启动函数的语句和分支放在一起对照。新版第 534 行增加了判断，启动方式允许且打开自动检查时，才会延迟 2.5 秒检查版本。"),
        ("模型给出的解释和已签署的报告怎样保持一致？",
         "静态结果先保存，解释里的路径和行号按固定 SHA 核验。签署后原地解读请求返回 HTTP 409。重新分析会生成关联任务，原签名和原报告继续保留。"),
        ("变更行覆盖率和课程门禁是同一组数据吗？",
         f"第 12 页只看8 项更新检查测试对应的 LimingjieDesktop 变更行，共 {d.count} 行，覆盖 {d.hit} 行。课程门禁看平台前后端各自的源码行覆盖率，分别是 {d.bl:.2f}% 和 {d.fl:.2f}%。"),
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
                 f"线上工作台 {PUBLIC_URL} 已接入两个仓库。学生和教师账号共用密码 {PASSWORD}，Admin 使用独立密码。为每个角色准备独立浏览器会话。备好两个仓库的 GitHub 链接、固定提交上的问答记录和 {d.scope} 的覆盖率 XML。"
                 "在 LimingjieDesktop 准备检查更新对比任务和一条可签署的审阅练习。浏览器使用浅色主题。切回开发者视角就能展示签署后的页面。"])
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


def typeset(frame, value, size, color, bold, align, lead=1.42):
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
        run = p.add_run()
        run.text = line
        style(run, size, color, bold)


def txt(s, x, y, w, h, value, size=14, color=TEXT, bold=False, align="l", *, name="", lead=1.42):
    obj = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    obj.name = name or "文字 "+value.splitlines()[0][:34]
    typeset(obj.text_frame, value, size, color, bold, align, lead)
    return obj


def table(s, x, y, widths, heights, rows, size=14, *, align="l"):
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
            typeset(cell.text_frame, val, size if i else size-.5, fg, not i or not j, align)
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
    dark = key == 1
    plate(s, x, y, w+2*pad, h+2*pad, DARK if dark else WHITE,
          EDGE if dark else LINE, .105 if dark else .12)
    picture(s, key, x+pad, y+pad, w)
    return h+2*pad


def add_slide(pres, no, page):
    s = pres.slides.add_slide(pres.slide_layouts[6])
    bg = s.background.fill
    bg.solid()
    bg.fore_color.rgb = rgb(WHITE if no in (1, 14) else PAPER)
    if no > 1:
        pts = (24 if no == 12 else 25) if no in DEMO else 27
        txt(s, M, .12, CW-1.05, .68, page.title, pts, INK, True, name="标题")
        txt(s, W-M-.96, .255, .96, .395, f"{no:02d} / 14", 13, GRAY, True, "r")
    return s


def cover(s):
    txt(s, .51, .85, 5.15, .40, "软件工程课程项目汇报", 15, TEAL, True)
    txt(s, .47, 1.43, 5.36, .91, PRODUCT, 40, INK, True, name="标题")
    txt(s, .51, 2.51, 5.25, 1.03, "基于 LLM 与代码知识图谱的\n软件变更影响与 Git 审阅平台", 21, TEXT, True, lead=1.53)
    for i, caption in enumerate(("Python + Kotlin 双语言", "L1-L3 分层与 ER 图谱",
                                 "双版 CFG 流程图对比", "五账号分级权限审阅")):
        x, y = .51+(i%2)*2.64, 4.15+.55*(i//2)
        txt(s, x, y, 2.48, .45, caption, 13.2, BLUE, True)
    framed(s, 13, 5.90, .90, 6.81, .06)
    plate(s, .5, 6.08, W-1, .014, LINE, None, 0)
    txt(s, .51, 6.44, 5.28, .44, "Vue 3  +  FastAPI  +  SQLite  +  Docker", 15.2, GRAY)
    txt(s, 6.03, 6.44, 6.80, .44, "LimingjieDesktop  /  LimingjieNN", 14.4, GRAY, False, "r")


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
    # 图中箭头表示请求、代码输入和结果流向，虚线表示可选路径。
    from pptx.enum.shapes import MSO_CONNECTOR

    def node(x, y, width, label, fill, color, border):
        obj = plate(s, x, y, width, .84, fill, border, 0)
        obj.name = label
        typeset(obj.text_frame, label, 16, color, True, "c")
        return obj

    def link(start, end, horizontal=False, optional=False):
        edge = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, 0, 0)
        edge.begin_connect(start, 3 if horizontal else 2)
        edge.end_connect(end, 1 if horizontal else 0)
        edge.line.color.rgb = rgb(TEAL if optional else BLUE)
        edge.line.width = Pt(1.8)
        ln = edge._element.spPr.get_or_add_ln()
        if optional:
            dash = OxmlElement("a:prstDash")
            dash.set("val", "dash")
            ln.append(dash)
        tip = OxmlElement("a:tailEnd")
        tip.set("type", "triangle")
        ln.append(tip)

    ui = node(2.57, 1.25, 3.10, "浏览器工作台", "#EAF1FC", BLUE, "#9DBCF2")
    api = node(2.57, 2.77, 3.10, "接口与权限校验", "#EAF1FC", BLUE, "#9DBCF2")
    engine = node(2.57, 4.29, 3.10, "静态分析引擎", BLUE, WHITE, BLUE)
    db = node(2.57, 5.81, 3.10, "图谱与审阅记录", "#EAF1FC", BLUE, "#9DBCF2")
    repo = node(.40, 4.29, 1.72, "Git 仓库", WHITE, INK, "#9DBCF2")
    model = node(6.12, 4.29, 1.93, "LLM（可选）", "#E4F6F3", TEAL, TEAL)
    link(ui, api)
    link(api, engine)
    link(repo, engine, True)
    link(engine, model, True, True)
    link(engine, db)
    for y, label in ((2.43, "请求指定版本"), (3.95, "发起分析"), (5.47, "保存结果")):
        txt(s, 4.29, y-.21, 1.72, .42, label, 13.5, GRAY)
    txt(s, .40, 5.24, 1.72, .43, "Git CLI 读快照", 13.3, GRAY, False, "c")
    txt(s, 6.12, 5.24, 1.93, .43, "问答与解读", 13.3, TEAL, False, "c")
    for i, (name, detail) in enumerate((
        ("Vue 3 + TypeScript", "Dagre 排列节点，SVG 绘制图谱。"),
        ("FastAPI", "校验登录身份和仓库访问权限。"),
        ("Python AST / Kotlin Tree-sitter", "自动建图和命名，无需大模型。"),
        ("SQLAlchemy + SQLite", "缓存图谱，保存分析和审阅记录。"),
    )):
        y = 1.10 + i*1.52
        txt(s, 8.36, y, 4.62, .51, name, 16.8, BLUE, True)
        txt(s, 8.36, y+.53, 4.62, .55, detail, 14.3, TEXT)


def mechanisms(s, d):
    txt(s, M, 1.03, CW, .55, "用户在设置里点击「检查更新」，软件就会比较本机版本和最新发布的版本。", 19, TEXT)
    txt(s, M, 1.94, CW, .53, "假设本机装的是 2.1.1 版", 18.5, BLUE, True)
    table(s, M, 2.65, [4.13, 4.15, CW-8.28], [.55, .58, .58, .58], [
        ("软件查到的结果", "设置页提示", "用户接下来可以做什么"),
        ("最新版是 2.1.2", "发现新版本 2.1.2", "查看新版详情"),
        ("最新版也是 2.1.1", "已是最新版本", "继续使用当前版本"),
        ("断网，无法获取版本号", "检查失败", "联网后再试"),
    ], 17, align="c")
    txt(s, M, 5.34, CW, .51, "除了手动点击，还要检查软件启动时的表现", 19, TEAL, True)
    txt(s, M, 6.00, CW, .93,
        "这次提交还加了启动时自动检查。两个入口共用同一段版本检查代码。\n"
        "如果断网，手动检查会提示失败，启动时自动检查只记日志，不打断用户。", 17.5, TEXT)


ROLES = [
    ("Admin", "管理员", "全部仓库", "管理账号、仓库权限和 AI 模型配置"),
    ("Student1", "开发者", "维护两个仓库", "创建分析，交给审核者签署"),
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
    txt(s, M, 2.875, 4.5, .5, "线上账号分工", 19, INK, True)
    txt(s, 5.05, 2.897, 7.87, .444, "Teacher1 在 LimingjieDesktop 中签署审阅意见", 13, GRAY, False, "r")
    plate(s, M, 3.55, CW, 3.55)
    table(s, M+.10, 3.65, [1.69, 1.67, 1.46, 2.91, CW-7.93], [.51]+[.568]*5, [
        ("账号", "角色身份", "演示密码", "可见仓库范围", "操作任务"),
        *((user, role, "独立密码" if user == "Admin" else PASSWORD, scope, use) for user, role, scope, use in ROLES)], 13.55)



def action(s, p, size=12.85):
    plate(s, M, 6.295, CW, .935, "#102A4E", None, .12)
    txt(s, M+.09, 6.527, 1.53, .46, "操作步骤", 15, CYAN, True, "c", name="操作标签")
    plate(s, M+1.703, 6.46, .015, .608, "#425F83", None, 0)
    txt(s, M+1.892, 6.383, CW-2.03, .749, p.path, size, WHITE, False,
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
        txt(s, x+.08, y+.102, width-.16, .406, head, 14.5 if no >= 10 else 14.6, BLUE if i % 2 == 0 else TEAL, True, "c")
        txt(s, x+.06, y+.57, width-.12, .365, body, 12.5 if no >= 10 else 12.35, TEXT, False, "c")
        x += width


def demos(s, no, page, d):
    a, n = d.desktop, d.nn
    x, y, w, bot = 8.598, .976, W-M-8.598, 6.103
    if no in (8, 9, 10):
        framed(s, IMAGES[no][0], M, y, 7.90, .075)
    if no == 6:
        pair(s, no, [
            ("在星图中央登录", "悬停高亮依赖节点，点击背景看影响传播波纹"),
            ("用 GitHub 链接接入双仓", "粘贴链接并确认，平台自动克隆"),
            ("侧边栏切换仓库", "同步远端分支时保留本地工作区"),
        ])
    elif no == 7:
        pair(s, no, [
            (f"{a['files']} 个生产文件", f"后台自动建图，无需大模型"),
            (f"{a['lines']:,} 行 Kotlin 代码", f"冷构建拓扑用时 {d.ds:.2f} 秒"),
            (f"{a['l1_module_count']} 个 L1 模块 → {a['l2_subdomain_count']} 个 L2 子域", f"根据目录和代码符号为模块命名"),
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
        txt(s, x+.20, 2.276, w-.40, .397, "各账号的仓库范围与职责", 13.6, GRAY, True)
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
            ("对比加功能前后的版本",
             f"旧版 {d.base}，新版 {d.head}。\n两次提交都来自 LimingjieDesktop。"),
            ("手动检查", "用户点击设置页的「检查更新」。\n第 442 行调用版本检查函数。"),
            ("启动时自动检查", "满足启动条件时自动检查。\n第 537 行调用同一个函数。")], size=14)
    elif no == 11:
        pair(s, no, [
            ("左图对照两版启动流程", "新版多了一步判断，图中用绿色标出"),
            ("右图放大新增条件", "启动方式允许，且已打开自动检查"),
            ("条件满足后等待 2.5 秒", "随后在后台检查新版本"),
        ], [.367, .338, .295])
    elif no == 12:
        pair(s, no, [
            (f"变更行覆盖率 {d.changed}", f"8 项测试通过，覆盖 {d.count} 个变更行中的 {d.hit} 行"),
            ("AI 修改记录示例", "按提交差异与测试结果整理"),
            ("Teacher1 签署后冻结原报告", "可导出 Markdown 或 JSON"),
        ], [.363, .289, .348])
    action(s, page, 13 if no >= 10 else 12.85)


def quality(s, d):
    framed(s, COV, M, 1.005, 6.25, .045)
    x, w = 6.89, 3.50
    plate(s, x, 1.005, w, 2.99)
    txt(s, x+.16, 1.131, w-.32, .49, f"{d.passed} 项单元测试全部通过", 17.2, BLUE, True)
    txt(s, x+.16, 1.735, w-.32, .355, f"前后端共 {d.files} 个测试文件", 13.4, GRAY)
    txt(s, x+.16, 2.256, w-.32, .392, "Playwright 端到端验收", 14.35, INK, True)
    txt(s, x+.16, 2.717, w-.32, .612, "独立端口和临时数据库，\n验证开发者提交与审核者签署。", 12.9)
    txt(s, x+.16, 3.464, w-.32, .368, "GitHub Actions 自动检查门禁", 13, TEAL, True)
    txt(s, M, 4.18, 9.99, .48, "首次建图与平台构建耗时", 17, INK, True)
    table(s, M, 4.79, [2.99, 4.94, 2.06], [.53, .60, .60, .60], [
        ("项目", "测量范围", "用时"),
        ("LimingjieDesktop", "首次建图，109,456 行 Kotlin 代码", f"{d.ds:.2f} 秒"),
        ("LimingjieNN", "首次建图，15,789 行 Python 代码", f"{d.ns:.2f} 秒"),
        ("平台 CI", f"复用依赖，较首次构建节省 {d.saved:.1f}%", f"{d.repeat:.3f} 秒"),
    ], 14.5, align="c")
    # 手机截图完整放入深色机框，不以遮罩覆盖截图四角。
    x, w = 10.548, W-M-10.548
    plate(s, x, 1.005, w, 6.152)
    plate(s, x+.068, 1.114, w-.136, 4.955, BLACK, EDGE, .218)
    picture(s, 12, x+(w-2.116)/2, 1.296, 2.116)
    txt(s, x+.04, 6.213, w-.08, .39, d.phone, 16.7, INK, True, "c")
    txt(s, x+.032, 6.686, w-.064, .327, "移动端纵向拓扑", 12.9, TEAL, True, "c")


def closing(s, d):
    txt(s, M, 1.054, 7.19, .48, "项目成果", 18.2, BLUE, True)
    txt(s, 7.79, 1.054, 5.04, .48, "后续扩展方向", 18.2, TEAL, True)
    items = [
        ("Python 与 Kotlin 双语言图谱", "从架构和 ER 图追到调用链，逐个函数对比两版 CFG。", "支持 TypeScript / JavaScript 静态解析"),
        ("F1–F10 十大功能与五账号分级权限", "双主题工作台保留 AI 修改记录，审核者签署后冻结原报告。", "对接 GitHub / GitLab 的远端 PR"),
        (f"{d.passed} 项单测通过，Docker 一键部署",
         f"后端行覆盖率 {d.bl:.2f}%，前端行覆盖率 {d.fl:.2f}%。", "并排对比多个版本的历史审阅报告"),
    ]
    for i, (head, body, extension) in enumerate(items):
        y = 1.708+1.37*i
        plate(s, M, y, 7.16, 1.217, WHITE, LINE)
        txt(s, M+.22, y+.114, 6.72, .494, head, 17.2, INK, True)
        txt(s, M+.22, y+.694, 6.72, .364, body, 13.55, TEXT)
        plate(s, 7.785, y, W-M-7.785, 1.217, WHITE, LINE)
        txt(s, 7.966, y+.367, .47, .48, f"0{i+1}", 16, TEAL, True)
        txt(s, 8.534, y+.32, 4.31, .575, extension, 14.55, INK, True)
    plate(s, M, 6.009, CW, .621, "#EFF5FF", None, .09)
    txt(s, M+.187, 6.092, 4.69, .45, DEPLOY, 15.3, BLUE, True)
    txt(s, 5.436, 6.092, 7.28, .45, REPO_URL+" · MIT License", 14.3, TEXT, False, "r")
    link = txt(s, M+.187, 6.835, 5.48, .45, "线上工作台  "+PUBLIC_URL, 15.5, BLUE, True)
    link.click_action.hyperlink.address = PUBLIC_URL
    txt(s, 6.17, 6.835, 6.76, .45, "感谢各位老师与同学 · 欢迎交流指导", 16.1, INK, True, "r")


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
            "update": {"base": d.base, "head": d.head, "chain": d.chain, "anchor": d.location, "cfg": d.graphs},
            "screenshot_10": [d.scope, d.changed, d.hit, d.count],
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
    check(len(report["charts"]) == 1, "图表数")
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
            if (min(obj.width, obj.height) <= 0 and obj.shape_type != MSO_SHAPE_TYPE.LINE) or not contains((0, 0, deck.slide_width, deck.slide_height), rect):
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
        if no == 3:
            check(sum(o.shape_type == MSO_SHAPE_TYPE.LINE for o in objects) == 5, "架构图连线")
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
        if "操作步骤" in visible:
            paths.append(no)
            path = [o for o in objects if o.name == "操作步骤"]
            check(len(path) == 1 and path[0].text == page.path and path[0].top >= Inches(6.29)
                  and "→" in page.path and "指向" in page.path and
                  any(r[0] in page.path and r[0] in page.cue for r in ROLES), f"第 {no} 页操作条")
        if no == 5:
            check(visible.count(PASSWORD) == 4 and "独立密码" in visible and all(r[0] in visible for r in ROLES) and
                  all(group in visible for group in ("F1–F3", "F4 / F7", "F4 / F8", "F1 / F2",
                                                     "F5–F7", "F8–F10")), "功能和演示账号")
        if no in (1, 14):
            check(str(s.background.fill.fore_color.rgb) == WHITE[1:], f"{no} 页白底")
        else:
            check(str(s.background.fill.fore_color.rgb) == PAPER[1:], f"{no} 页纸底")
        if no != 14:
            check("后续扩展方向" not in visible+note, "扩展方向位置")
    check(len(pictures) == 14 and len(image_names) == 13 and len(image_names-set(CHART_SIZES)) == 12,
          "配图去重或嵌入次数")
    check(sum(spoken) == sum(from_notes) == 540 and spoken == from_notes and len(spoken) == 14,
          "总时长或备注时长")
    check(paths == actions == list(DEMO) and len(qs) == 6 and md.count("**现场浏览器实操动作**") == 7,
          "实操页或答辩数")
    check(geom["notes_checked"] == 14 and geom["tables"] == 4, "备注或表格数量")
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

