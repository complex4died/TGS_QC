from time import monotonic

from report.render import render_report

from .checksum import generate_md5
from .cleanup import Outputs
from .docker import ToolRunner
from .fastplong import run_fastplong
from .merge_fastq import input_files, merge_fastq
from .qc_summary import build_qc_summary, write_table
from .seqkit import parse_seqkit, run_seqkit
from .utils import sample_name, write_json


def run_sample(source, output, sample, config, project_id=""):
    start = monotonic()
    files = input_files(source)
    paths = Outputs(output, sample_name(sample))
    params = config["parameters"]
    keep = params["output"]["keep"]
    log_path = paths.logs / "pipeline.log"
    with log_path.open("x", encoding="utf-8") as log:
        try:
            runner = ToolRunner(config["tools"], paths.root, log)
            versions = runner.versions()
            config_file = paths.logs / "config.json"
            write_json(config, config_file)
            paths.record(config_file, ("clean", "report"))
            raw = paths.raw / f"{sample}.raw.fastq.gz"
            clean = paths.clean / f"{sample}.clean.fastq.gz"
            html = paths.qc / f"{sample}.fastplong.html"
            fp_json = paths.qc / f"{sample}.fastplong.json"

            def stats(fastq, stage):
                target = paths.qc / f"{sample}.{stage}.stats.tsv"
                run_seqkit(runner, fastq, target, params["threads"])
                paths.record(target, ("clean",))
                return parse_seqkit(target)

            print(f"Merging {len(files)} file(s)", file=log, flush=True)
            paths.record(merge_fastq(files, raw))
            raw_stats = stats(raw, "raw")
            fp = run_fastplong(runner, raw, clean, html, fp_json, params)
            paths.record(clean, ("clean",))
            paths.record(html, ("clean", "report"))
            paths.record(fp_json, ("clean",))
            if not fp["summary"]["after_filtering"]["total_reads"]:
                raise ValueError("所有 reads 均已过滤，保留现场，请检查参数")
            clean_stats = stats(clean, "clean")
            if params["output"]["generate_md5"]:
                if keep == "all":
                    paths.record(generate_md5(raw))
                if keep in ("all", "clean"):
                    paths.record(generate_md5(clean), ("clean",))

            data = build_qc_summary(sample, raw_stats, clean_stats, fp, params, versions,
                                    monotonic() - start, len(files), project_id)
            pending = paths.qc / f"{sample}.pending.json"
            write_json(data, pending)
            if keep != "json":
                write_table(data, paths.qc / f"{sample}.QC.csv")
                render_report(pending, paths.root / "04.Report", config["report"])
            summary = paths.qc / f"{sample}.QC.json"
            summary.hardlink_to(pending)
            pending.unlink()
            paths.record(summary, ("clean", "report"))
            print("Analysis complete", file=log)
        except Exception as error:
            print(f"Failed: {error}", file=log)
            raise
    paths.record(log_path, ("clean", "report"))
    return paths.finish(summary, keep)
