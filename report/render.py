import re
from functools import lru_cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from functions.qc_summary import METRICS, validate_summary
from functions.utils import read_json

HERE = Path(__file__).resolve().parent
METRIC_LABELS = {
    "reads": "读段数", "bases": "总碱基数", "min_length": "最短读长",
    "max_length": "最长读长", "avg_length": "平均读长", "n50": "读长 N50",
    "q20_pct": "Q20 碱基占比", "q30_pct": "Q30 碱基占比",
    "avg_quality": "平均质量值", "gc_pct": "GC 含量",
}


def context(data, settings):
    meta, software = data["metadata"], data["software"]
    fp = data["parameters"]["fastplong"]
    decimals = settings["decimal_places"]

    def fmt(n):
        return f"{n:,}" if isinstance(n, int) else f"{n:,.{decimals}f}"

    if fp["quality_mode"] == "mean":
        quality = ("单条读段平均质量", f"≥ Q{fp['quality']}")
    else:
        quality = (f"低于 Q{fp['quality']} 的碱基占比", f"≤ {fp['unqualified_percent_limit']}%")

    rows = [
        (METRIC_LABELS[key], label, fmt(data["raw_data"][key]), fmt(data["clean_data"][key]))
        for key, label in METRICS.items()
    ]
    rows.extend([
        ("读段保留率", "Reads retention (%)", "—", fmt(data["retention"]["reads_pct"])),
        ("碱基保留率", "Bases retention (%)", "—", fmt(data["retention"]["bases_pct"])),
    ])
    return {
        "sample": meta["sample_id"], "project": meta["project_id"],
        "date": meta["analysis_date"].replace("-", " / "),
        "title": settings["title"], "company": settings["company"],
        "highlights": [
            ("过滤后碱基数 (bp)", fmt(data["clean_data"]["bases"])),
            ("碱基保留率", fmt(data["retention"]["bases_pct"]) + "%"),
            ("过滤后 N50 (bp)", fmt(data["clean_data"]["n50"])),
        ],
        "criteria": [quality, ("读段长度", f"≥ {fp['min_length']:,} bp")],
        "rows": rows,
        "software": [
            ("SeqKit", software["seqkit"]["version"], "过滤前后的读长、碱基数和质量统计"),
            ("fastplong", software["fastplong"]["version"], "读段质量与长度过滤"),
        ],
    }


@lru_cache(maxsize=1)
def _chinese_fonts():
    """Embed available TrueType fonts, with ReportLab's CID font as a fallback."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfbase.ttfonts import TTFont, TTFError

    candidates = [
        ("/System/Library/Fonts/STHeiti Light.ttc", "/System/Library/Fonts/STHeiti Medium.ttc", 1),
        ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
    ]
    for light, medium, index in candidates:
        if not (Path(light).is_file() and Path(medium).is_file()):
            continue
        try:
            regular = TTFont("TGS-CN", light, subfontIndex=index)
            bold = TTFont("TGS-CN-Bold", medium, subfontIndex=index)
        except (TTFError, OSError):
            continue
        pdfmetrics.registerFont(regular)
        pdfmetrics.registerFont(bold)
        return regular.fontName, bold.fontName
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    return "STSong-Light", "STSong-Light"


def render_pdf(view, target):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfgen.canvas import Canvas

    cn_fonts = _chinese_fonts()
    latin_fonts = ("Helvetica", "Helvetica-Bold")
    width, height = A4
    pdf = Canvas(target, pagesize=A4)
    pdf.setTitle(f"{view['sample']} · {view['title']}")
    ink, muted, teal, green = "#153743", "#506c78", "#087d74", "#006e64"
    edge = "#d6e4e5"
    left, right = 36, width - 36

    def text(x, top, value, size=10, color=ink, *, bold=False, align_right=False, limit=None):
        # Measure each font run before right-aligning mixed Chinese and Latin text.
        runs = []
        for part in re.findall(r"[\x00-\x7f]+|[^\x00-\x7f]+", value):
            font = (latin_fonts if part.isascii() else cn_fonts)[int(bold)]
            runs.append((part, font, pdfmetrics.stringWidth(part, font, size)))
        total = sum(run[2] for run in runs)
        scale = limit / total if limit and total > limit else 1
        if align_right:
            x -= total * scale
        pdf.setFillColor(color)
        for part, font, advance in runs:
            pdf.setFont(font, size * scale)
            pdf.drawString(x, height - top, part)
            x += advance * scale

    def band(top, depth, color, x=left, span=right-left):
        pdf.setFillColor(color)
        pdf.rect(x, height - top - depth, span, depth, stroke=0, fill=1)

    def section(top, number, label):
        text(left, top - 0.4, number, 10, teal, bold=True)
        text(left + 22, top, label, 13, bold=True)

    band(26, 3.2, teal)
    text(left, 48, "ONT   /   TGS QC", 10, teal, bold=True)
    heading = "    /    ".join(filter(None, [view["company"], view["date"]]))
    text(right, 48, heading, 9.2, muted, align_right=True, limit=365)

    # Move long identifiers below the title rather than squeezing them into a narrow cell.
    own_line = len(view["sample"]) > 18
    extra = 18 * (int(own_line) + int(bool(view["project"])))
    text(left, 84, view["title"], 22, bold=True, limit=510 if own_line else 310)
    if own_line:
        text(left, 105, "样本编号    " + view["sample"], 10, muted, limit=515)
    else:
        sid_width = min(142, pdfmetrics.stringWidth(view["sample"], "Helvetica-Bold", 16))
        text(right - sid_width - 10, 83, "样本编号", 10, muted, align_right=True)
        text(right, 84, view["sample"], 16, bold=True, align_right=True, limit=142)
    if view["project"]:
        text(left, 87 + extra, "项目编号    " + view["project"], 10, muted, limit=515)

    band(103 + extra, 61, "#eaf6f3")
    for x, space, (label, number) in zip((50, 257, 412), (182, 135, 138), view["highlights"]):
        text(x, 124 + extra, label, 10, muted)
        text(x, 151 + extra, number, 18, green, bold=True, limit=space)
        if x != 50:
            band(115 + extra, 37, "#bfdbd6", x - 16, 0.75)

    section(190 + extra, "01", "过滤条件")
    for y in (201, 238):
        band(y + extra, 0.8, "#b6cdd0")
    band(209 + extra, 21, "#b6cdd0", width / 2, 0.7)
    columns = [(46, width / 2 - 15), (width / 2 + 14, right - 10)]
    for (x, end), (label, value) in zip(columns, view["criteria"]):
        text(x, 223 + extra, label, 10.5, limit=140)
        text(end, 224 + extra, value, 13, green, bold=True, align_right=True, limit=96)

    section(266 + extra, "02", "过滤前后统计")
    band(277 + extra, 25, "#164b55")
    text(46, 293.5 + extra, "质控指标", 10, "#ffffff", bold=True)
    for end, label in [(381, "原始数据  Raw"), (right - 10, "过滤后  Clean")]:
        text(end, 293.5 + extra, label, 10, "#ffffff", bold=True, align_right=True)
    row_height = 288 / len(view["rows"])
    for i, (label, english, raw, clean) in enumerate(view["rows"]):
        top = 302 + extra + i * row_height
        if i >= len(view["rows"]) - 2:
            band(top, row_height, "#f2f8f7")
        text(46, top + 15.7, label, 10.3)
        text(127, top + 15.5, english, 8.8, muted)
        text(381, top + 15.7, raw, 10.5, align_right=True, limit=145)
        text(right - 10, top + 15.7, clean, 10.5, green, bold=True, align_right=True, limit=145)
        band(top + row_height - 0.4, 0.5, edge)

    section(619 + extra, "03", "分析软件")
    band(630 + extra, 25, "#e9f0f1")
    for x, label in zip((46, 172, 265), ("软件名称", "版本", "用途")):
        text(x, 646.5 + extra, label, 10, "#164b55", bold=True)
    for i, (name, version, purpose) in enumerate(view["software"]):
        top = 655 + extra + 27 * i
        text(46, top + 17.5, name, 10.4, bold=True)
        text(172, top + 17.5, version, 10.3, limit=83)
        text(265, top + 17.5, purpose, 10.1, limit=280)
        band(top + 26.4, 0.5, edge)
    text(right, 770 + extra, "ONT   /   " + view["sample"], 9, muted, align_right=True, limit=515)
    pdf.save()


def render_report(json_file, output, settings):
    view = context(validate_summary(read_json(json_file)), settings)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    paths = []
    for extension in dict.fromkeys(settings["format"]):
        path = output / f"{view['sample']}.QC.{extension}"
        if extension == "html":
            env = Environment(loader=FileSystemLoader([HERE / "templates", HERE / "static"]),
                              autoescape=True, undefined=StrictUndefined)
            text = env.get_template("report.html").render(**view)
            with path.open("x", encoding="utf-8") as stream:
                stream.write(text)
        else:
            with path.open("xb") as stream:
                render_pdf(view, stream)
        if not path.stat().st_size:
            raise ValueError(f"报告为空 {path}")
        paths.append(path)
    return paths
