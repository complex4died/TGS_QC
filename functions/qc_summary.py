import csv
import json
from datetime import date
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from . import __version__
from .utils import ROOT, read_json, sample_name, write_json

VALIDATOR = Draft202012Validator(read_json(ROOT / "schemas/qc_summary.schema.json"),
                                 format_checker=FormatChecker())
METRICS = {
    "reads": "Reads", "bases": "Bases (bp)", "min_length": "Min length (bp)",
    "max_length": "Max length (bp)", "avg_length": "Mean length (bp)", "n50": "N50 (bp)",
    "q20_pct": "Q20 (%)", "q30_pct": "Q30 (%)", "avg_quality": "AvgQual", "gc_pct": "GC (%)",
}


def validate_summary(data):
    json.dumps(data, allow_nan=False)
    VALIDATOR.validate(data)
    sample_name(data["metadata"]["sample_id"])
    raw, clean = data["raw_data"], data["clean_data"]
    for row in (raw, clean):
        if not row["min_length"] <= row["n50"] <= row["max_length"]:
            raise ValueError("N50 超出长度范围")
        if abs(row["bases"] / row["reads"] - row["avg_length"]) > 0.051:
            raise ValueError("总碱基数、读数与均长不一致")
        if row["q30_pct"] > row["q20_pct"]:
            raise ValueError("Q30 不应大于 Q20")
    if clean["min_length"] < data["parameters"]["fastplong"]["min_length"]:
        raise ValueError("Clean 最短序列未达到设定长度")
    for key in ("reads", "bases"):
        expected = 100 * clean[key] / raw[key]
        if expected > 100 or abs(expected - data["retention"][key + "_pct"]) > 0.0051:
            raise ValueError(f"{key} 保留率异常")
    return data


def build_qc_summary(sample_id, raw, clean, fp, params, software, elapsed, count, project_id=""):
    for row, key in ((raw, "before_filtering"), (clean, "after_filtering")):
        stats = fp["summary"][key]
        if (row["reads"], row["bases"]) != (stats["total_reads"], stats["total_bases"]):
            raise ValueError(f"SeqKit 与 fastplong 的 {key} 统计不一致")
        if not row["reads"]:
            raise ValueError("未检出有效 reads，保留运行现场")
    settings = params["fastplong"].copy()
    if settings["quality_mode"] == "mean":
        settings["unqualified_percent_limit"] = 100
    return validate_summary({
        "schema_version": "1.0",
        "metadata": {"sample_id": sample_id, "project_id": project_id, "input_files": count,
                     "pipeline_version": __version__, "analysis_date": date.today().isoformat()},
        "software": software,
        "parameters": {"threads": params["threads"], "fastplong": settings,
                       "dir_cat": params.get("dir_cat", False)},
        "raw_data": raw, "clean_data": clean,
        "filtering_result": fp.get("filtering_result", {}),
        "retention": {k + "_pct": round(100 * clean[k] / raw[k], 2) for k in ("reads", "bases")},
        "execution": {"status": "completed", "keep": params["output"]["keep"],
                      "duration_seconds": round(elapsed, 3)},
    })


def table_rows(data):
    for key, label in METRICS.items():
        yield label, data["raw_data"][key], data["clean_data"][key]
    for key in ("reads", "bases"):
        yield key.capitalize() + " retention (%)", None, data["retention"][key + "_pct"]


def write_table(data, path):
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["Metric", "raw_data", "clean_data"])
        writer.writerow(["SampleID"] + [data["metadata"]["sample_id"]] * 2)
        writer.writerows(table_rows(data))


def summarize(source, output):
    source, output = Path(source), Path(output)
    files = sorted(source.rglob("*.QC.json")) if source.is_dir() else [source]
    return summarize_files(files, output)


def summarize_files(files, output):
    """Summarize an explicit set of sample results, excluding other runs."""
    output = Path(output)
    if not files or output.suffix not in (".csv", ".xlsx", ".json"):
        raise ValueError("需要 *.QC.json 输入，以及 .csv、.xlsx 或 .json 输出")
    if output.name.endswith(".QC.json"):
        raise ValueError("*.QC.json 为单样本结果专用后缀，请使用 QC_summary.json 等文件名")
    header = ["sample_id", "project_id", "analysis_date", "quality_mode", "quality", "min_length"]
    header += [f"{prefix}_{k}" for prefix in ("raw", "clean") for k in METRICS]
    rows = [header + ["reads_retention_pct", "bases_retention_pct"]]
    seen = set()
    for path in files:
        data = validate_summary(read_json(path))
        meta, params = data["metadata"], data["parameters"]["fastplong"]
        key = (meta["project_id"], meta["sample_id"])
        if key in seen:
            raise ValueError(f"重复项目和样本 {key}")
        seen.add(key)
        project = meta["project_id"]
        if output.suffix != ".json" and project.lstrip().startswith(("=", "+", "-", "@")):
            project = "'" + project
        row = [meta["sample_id"], project, meta["analysis_date"], params["quality_mode"],
               params["quality"], params["min_length"]]
        row.extend(data[stage][k] for stage in ("raw_data", "clean_data") for k in METRICS)
        rows.append(row + [data["retention"]["reads_pct"], data["retention"]["bases_pct"]])
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.suffix == ".json":
        samples = [dict(zip(rows[0], row)) for row in rows[1:]]
        write_json({"sample_count": len(samples), "samples": samples}, output)
    elif output.suffix == ".csv":
        with output.open("x", encoding="utf-8-sig", newline="") as stream:
            csv.writer(stream).writerows(rows)
    else:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        book = Workbook()
        sheet = book.active
        sheet.title = "QC"
        for row in rows:
            sheet.append(row)
        sheet.freeze_panes = "C2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="164B55")
            sheet.column_dimensions[cell.column_letter].width = max(len(cell.value) + 4, 18)
        with output.open("xb") as stream:
            book.save(stream)
    return output
