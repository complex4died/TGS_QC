from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from functions.qc_summary import table_rows, validate_summary
from functions.utils import read_json

HERE = Path(__file__).resolve().parent


def context(data, settings):
    meta, software = data["metadata"], data["software"]
    fp = data["parameters"]["fastplong"]
    decimals = settings["decimal_places"]

    def fmt(n):
        if n is None:
            return "—"
        return f"{n:,}" if isinstance(n, int) else f"{n:,.{decimals}f}"

    if fp["quality_mode"] == "mean":
        rule = f"平均质量至少 Q{fp['quality']}"
    else:
        rule = f"低于 Q{fp['quality']} 的碱基占比不超过 {fp['unqualified_percent_limit']}%"
    return {
        "sample": meta["sample_id"], "project": meta["project_id"], "date": meta["analysis_date"],
        "title": settings["title"], "company": settings["company"],
        "highlights": [
            ("过滤后碱基数 (bp)", fmt(data["clean_data"]["bases"])),
            ("碱基保留率", fmt(data["retention"]["bases_pct"]) + "%"),
            ("过滤后 N50 (bp)", fmt(data["clean_data"]["n50"])),
        ],
        "rows": [(label, fmt(raw), fmt(clean)) for label, raw, clean in table_rows(data)],
        "filters": f"过滤条件    {rule}，长度至少 {fp['min_length']:,} bp",
        "versions": (f"TGS QC {meta['pipeline_version']}    /    SeqKit {software['seqkit']['version']}"
                     f"    /    fastplong {software['fastplong']['version']}    /    {software['runtime']}"),
    }


def render_pdf(view, target):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen.canvas import Canvas

    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    pdf = Canvas(target, pagesize=A4)
    pdf.setTitle(view["title"] + "  " + view["sample"])

    def line(x, y, text, size=11, color="#18323c", font="STSong-Light", width=490, right=False):
        size = min(size, size * width / max(1, pdfmetrics.stringWidth(text, font, size)))
        pdf.setFont(font, size)
        pdf.setFillColor(color)
        (pdf.drawRightString if right else pdf.drawString)(x, y, text)

    def band(y, height, color):
        pdf.setFillColor(color)
        pdf.rect(46, y, 503, height, fill=1, stroke=0)

    band(793, 4, "#087d74")
    line(46, 767, "ONT   /   TGS QC", 11, "#087d74", "Helvetica-Bold")
    line(549, 767, view["company"] + "    " + view["date"], width=330, right=True)
    line(46, 716, view["title"], 24)
    line(46, 687, "样本   " + view["sample"] + ("      项目   " + view["project"] if view["project"] else ""))
    band(590, 71, "#ecf6f3")
    for x, (label, number) in zip((58, 255, 405), view["highlights"]):
        line(x, 636, label)
        line(x, 608, number, 18, "#076e67", "Helvetica-Bold", 175 if x == 58 else 130)
    band(534, 32, "#164b55")
    for x, label in zip((58, 367, 535), ("质控指标", "原始数据 / Raw", "过滤后 / Clean")):
        line(x, 545, label, color="#ffffff", right=x != 58)
    for i, (label, raw, clean) in enumerate(view["rows"]):
        y = 513 - 31 * i
        band(y - 10, 0.5, "#d9e4e6")
        line(58, y, label, font="Helvetica")
        line(367, y, raw, font="Helvetica", right=True)
        line(535, y, clean, 11, "#086a61", "Helvetica-Bold", right=True)
    line(46, 122, view["filters"])
    line(46, 96, view["versions"], 10, "#45616d", "Helvetica")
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
