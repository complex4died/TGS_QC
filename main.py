"""Command-line interface for TGS QC."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

from jsonschema import ValidationError

from functions import __version__
from functions.cleanup import check_output
from functions.config import KEEP, RUNTIMES, load_config
from functions.fastplong import filter_args
from functions.merge_fastq import plan_samples
from functions.pipeline import run_sample
from functions.qc_summary import summarize, summarize_files
from report.render import render_report


def parse_args(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(description="ONT 下机数据质控与报告")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser(
        "run", help="分析单文件或批量分析目录，可选合并分片", allow_abbrev=False,
        description="分析时必填 -i 和 -o。默认每个文件独立分析，样本 ID 取自文件名。多样本完成后自动汇总。",
        epilog="优先级：命令行 > -c 目录 > 项目 config/。用 run --show-config 查看合并结果。",
    )
    report = commands.add_parser("report", help="由 QC JSON 重新生成报告")
    summary = commands.add_parser("summary", help="汇总多个 *.QC.json 至 CSV、XLSX 或 JSON")

    # Help values are display-only. Unset CLI options must never override -c.
    show_help = "-h" in argv or "--help" in argv
    defaults = load_config() if show_help and argv[0] in ("run", "report") else None

    def describe(label, *keys):
        if defaults is None:
            return label
        value = defaults
        for key in keys:
            value = value[key]
        if isinstance(value, bool):
            value = "开启" if value else "关闭"
        elif keys == ("report", "format"):
            value = "both" if len(set(value)) == 2 else value[0]
        return f"{label}（默认 {value}）"

    required = "--show-config" not in argv
    inputs = run.add_argument_group("样本与路径")
    inputs.add_argument("-i", "--input", type=Path, required=required, help="单个压缩 FASTQ 或目录（当前层每个文件一个样本）")
    inputs.add_argument("--dir_cat", "--dir-cat", action="store_true",
                        help="合并输入目录当前层的所有 .fastq.gz 和 .fq.gz（默认关闭）")
    inputs.add_argument("-s", "--sample-id",
                        help="可选，覆盖文件名推导的 ID。--dir_cat 默认用目录名，多样本时请省略")
    inputs.add_argument("-o", "--output", type=Path, required=required, help="输出根目录")
    inputs.add_argument("--project-id", default="", help="项目编号（默认留空）")

    runtime = run.add_argument_group("运行环境")
    runtime.add_argument("--runtime", choices=RUNTIMES,
                         help=describe("工具运行方式", "tools", "runtime"))
    runtime.add_argument("-t", "--threads", type=int,
                         help=describe("线程数", "parameters", "threads"))
    runtime.add_argument("--show-config", action="store_true",
                         help="打印合并后的 JSON 并退出，不读取样本或运行分析")

    filtering = run.add_argument_group("过滤条件")
    filtering.add_argument("--min-length", type=int,
                           help=describe("最短长度，单位 bp", "parameters", "fastplong", "min_length"))
    filtering.add_argument("--quality-mode", choices=["mean", "base"],
                           help=describe("mean 按平均质量，base 按低质量碱基占比",
                                         "parameters", "fastplong", "quality_mode"))
    filtering.add_argument("--quality", type=int,
                           help=describe("Phred 质量阈值", "parameters", "fastplong", "quality"))

    output = run.add_argument_group("输出与保留")
    for group in (runtime, report):
        group.add_argument("-c", "--config", type=Path,
                           help="JSON 覆盖目录（默认使用项目 config/）")
    for group in (output, report):
        group.add_argument("--format", choices=["html", "pdf", "both"],
                           help=describe("报告格式", "report", "format"))
    output.add_argument("--md5", action=argparse.BooleanOptionalAction, default=None,
                        help=describe("为保留的 FASTQ 生成 MD5", "parameters", "output", "generate_md5"))
    keep = output.add_mutually_exclusive_group()
    keep.add_argument("--keep", choices=KEEP,
                      help=describe("文件保留策略", "parameters", "output", "keep"))
    keep.add_argument("--json-only", dest="keep", action="store_const", const="json",
                      help="仅保留最终 JSON，等同于 --keep json")

    report.add_argument("-i", "--input", required=True, type=Path, help="单个 *.QC.json")
    report.add_argument("-o", "--output", required=True, type=Path, help="报告输出目录")
    summary.add_argument("-i", "--input", required=True, type=Path, help="QC JSON 文件或目录")
    summary.add_argument("-o", "--output", required=True, type=Path, help="输出 .csv、.xlsx 或 .json 文件")
    return parser.parse_args(argv)


def settings(args):
    options = {"report": {}}
    if args.format:
        options["report"]["format"] = ["html", "pdf"] if args.format == "both" else [args.format]
    if args.command == "run":
        params = {"output": {}, "fastplong": {}}
        options["parameters"] = params
        if args.runtime:
            options["tools"] = {"runtime": args.runtime}
        if args.threads is not None:
            params["threads"] = args.threads
        if args.keep:
            params["output"]["keep"] = args.keep
        if args.md5 is not None:
            params["output"]["generate_md5"] = args.md5
        for key in ("quality", "quality_mode", "min_length"):
            if getattr(args, key) is not None:
                params["fastplong"][key] = getattr(args, key)
    return load_config(args.config, options)


def run_inputs(args):
    config = settings(args)
    samples = plan_samples(args.input, args.sample_id, dir_cat=args.dir_cat)
    for _, sample_id in samples:
        check_output(args.output, sample_id)
    if len(samples) > 1:
        extension = "json" if config["parameters"]["output"]["keep"] == "json" else "xlsx"
        summary = args.output / f"QC_summary.{extension}"
        if summary.exists() or summary.is_symlink():
            raise FileExistsError(f"汇总文件已存在，请更换输出目录 {summary}")
        if any(sample_id == summary.name for _, sample_id in samples):
            raise ValueError(f"样本 ID 与汇总文件名冲突 {summary.name}")

    results = []
    for source, sample_id in samples:
        path = run_sample(source, args.output, sample_id, config, args.project_id, dir_cat=args.dir_cat)
        results.append(path)
        print(path, flush=True)
    if len(samples) > 1:
        print(summarize_files(results, summary))


def main(argv=None):
    try:
        args = parse_args(argv)
        if args.command == "summary":
            print(summarize(args.input, args.output))
        elif args.command == "report":
            for path in render_report(args.input, args.output, settings(args)["report"]):
                print(path)
        elif args.show_config:
            config = settings(args)
            params = config["parameters"]
            output = params["output"]
            config["effective"] = {
                "dir_cat": args.dir_cat,
                "fastplong_args": filter_args(params["fastplong"]),
                "generate_md5": output["generate_md5"] and output["keep"] in ("all", "clean"),
                "report_formats": [] if output["keep"] == "json" else config["report"]["format"],
            }
            print(json.dumps(config, ensure_ascii=False, indent=2))
        else:
            run_inputs(args)
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError, ValidationError) as exc:
        print(f"TGS QC: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
