"""Command-line interface for TGS QC."""
import argparse
import subprocess
import sys
from pathlib import Path

from jsonschema import ValidationError

from functions import __version__
from functions.config import KEEP, RUNTIMES, load_config
from functions.pipeline import run_sample
from functions.qc_summary import summarize
from report.render import render_report


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="ONT 下机数据质控与报告")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="合并并分析单个样本")
    report = commands.add_parser("report", help="由 QC JSON 重新生成报告")
    summary = commands.add_parser("summary", help="汇总多个 *.QC.json 至 CSV 或 XLSX")
    for sub in (run, report, summary):
        sub.add_argument("-i", "--input", required=True, type=Path)
        sub.add_argument("-o", "--output", required=True, type=Path)
    for sub in (run, report):
        sub.add_argument("-c", "--config", type=Path, help="包含 JSON 覆盖配置的目录")
        sub.add_argument("--format", choices=["html", "pdf", "both"])
    run.add_argument("-s", "--sample-id", required=True)
    run.add_argument("--project-id", default="")
    run.add_argument("--runtime", choices=RUNTIMES)
    run.add_argument("-t", "--threads", type=int)
    run.add_argument("--min-length", type=int)
    run.add_argument("--quality-mode", choices=["mean", "base"])
    run.add_argument("--quality", type=int)
    run.add_argument("--md5", action=argparse.BooleanOptionalAction, default=None)
    group = run.add_mutually_exclusive_group()
    group.add_argument("--keep", choices=KEEP)
    group.add_argument("--json-only", dest="keep", action="store_const", const="json")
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


def main(argv=None):
    args = parse_args(argv)
    try:
        if args.command == "summary":
            print(summarize(args.input, args.output))
        elif args.command == "report":
            for path in render_report(args.input, args.output, settings(args)["report"]):
                print(path)
        else:
            print(run_sample(args.input, args.output, args.sample_id, settings(args), args.project_id))
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError, ValidationError) as exc:
        print(f"TGS QC: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
