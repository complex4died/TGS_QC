import gzip
import io
import json
import random
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from jsonschema import ValidationError

from functions.cleanup import Outputs
from functions.config import load_config
from functions.docker import ToolRunner
from functions.fastplong import filter_args
from functions.merge_fastq import input_files, merge_fastq, plan_samples
from functions.pipeline import run_sample
from functions.qc_summary import build_qc_summary, summarize, validate_summary
from functions.seqkit import parse_seqkit
from functions.utils import read_json, sample_name, write_json
from main import main, parse_args, settings
from report.render import render_report


def make_reads(directory):
    directory.mkdir()
    rng = random.Random(42)
    for i in range(2):
        with gzip.open(directory / f"{i}.fastq.gz", "wt") as out:
            for n, quality in [(1200, "I"), (850, "I"), (1201, "-"), (1400, "#")]:
                seq = "".join(rng.choices("ACGT", k=n))
                out.write(f"@s_{i}_{n}\n{seq}\n+\n{quality*n}\n")


def example():
    params = load_config()["parameters"]
    raw = dict(reads=220637, bases=1149988380, min_length=5, avg_length=5212.1,
               max_length=554567, n50=7390, q20_pct=81.64, q30_pct=66.73,
               avg_quality=18.0, gc_pct=47.0)
    clean = dict(raw, reads=180260, bases=1093424140, min_length=1000, avg_length=6065.8,
                 max_length=57165, n50=7470, q20_pct=84.31, q30_pct=69.08)
    fp = {"summary": {
        "before_filtering": {"total_reads": raw["reads"], "total_bases": raw["bases"]},
        "after_filtering": {"total_reads": clean["reads"], "total_bases": clean["bases"]},
    }}
    software = {"runtime": "local", "seqkit": {"version": "2.13.0"}, "fastplong": {"version": "0.6.0"}}
    return build_qc_summary("S1", raw, clean, fp, params, software, 10.0, 2)


class TestQC(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def test_s1_and_schema(self):
        data = example()
        self.assertEqual(data["retention"], {"reads_pct": 81.7, "bases_pct": 95.08})
        data["raw_data"].pop("n50")
        with self.assertRaises(ValidationError):
            validate_summary(data)

    def test_seqkit_columns(self):
        tsv = self.root / "raw.tsv"
        tsv.write_text("num_seqs\tsum_len\tavg_len\tmax_len\tmin_len\tN50_num\tN50\tQ30(%)\tQ20(%)\tGC(%)\tAvgQual\n"
                       "220637\t1149988380\t5212.1\t554567\t5\t100\t7390\t66.73\t81.64\t47\t18\n")
        self.assertEqual(parse_seqkit(tsv), example()["raw_data"])

    def test_config_overrides(self):
        write_json({"threads": 3, "fastplong": {"min_length": 700}}, self.root / "parameters.json")
        cfg = settings(parse_args(["run", "-i", "i", "-s", "S", "-o", "o", "--json-only",
                                   "-c", str(self.root), "-t", "4", "--no-md5"]))
        p = cfg["parameters"]
        self.assertEqual(p["threads"], 4)
        self.assertEqual(p["output"], {"keep": "json", "generate_md5": False})
        self.assertEqual(filter_args(p["fastplong"]), ["-l", 700, "-m", 10, "-u", 100])
        p["fastplong"]["quality_mode"] = "base"
        self.assertEqual(filter_args(p["fastplong"]), ["-l", 700, "-q", 10, "-u", 40])
        with self.assertRaises(ValueError):
            load_config(overrides={"parameters": {"threads": 0}})

    def test_help_tracks_project_defaults(self):
        defaults = load_config()
        defaults["parameters"]["threads"] = 29
        defaults["parameters"]["fastplong"]["min_length"] = 825
        defaults["parameters"]["output"]["generate_md5"] = False
        defaults["report"]["format"] = ["pdf"]
        defaults["tools"]["runtime"] = "local"
        config_dir = self.root / "config"
        config_dir.mkdir()
        for name, values in defaults.items():
            write_json(values, config_dir / (name + ".json"))
        for command in ("run", "report"):
            text = io.StringIO()
            with patch("functions.config.ROOT", self.root), redirect_stdout(text), self.assertRaises(SystemExit) as result:
                parse_args([command, "--help"])
            self.assertEqual(result.exception.code, 0)
            self.assertIn("默认 pdf", text.getvalue())
            if command == "run":
                for value in ("29", "825", "关闭", "local"):
                    self.assertIn("默认 " + value, text.getvalue())

    def test_preview_only_needs_config(self):
        text = io.StringIO()
        with patch("main.run_sample") as run, redirect_stdout(text):
            self.assertEqual(main(["run", "--show-config"]), 0)
        run.assert_not_called()
        data = json.loads(text.getvalue())
        plan = data.pop("effective")
        self.assertEqual(data, load_config())
        self.assertFalse(plan["dir_cat"])
        self.assertEqual(plan["fastplong_args"], filter_args(data["parameters"]["fastplong"]))

    def test_preview_overrides_without_io(self):
        write_json({"threads": 8, "fastplong": {"min_length": 500}}, self.root / "parameters.json")
        text = io.StringIO()
        result = self.root / "result"
        with redirect_stdout(text):
            status = main(["run", "-c", str(self.root), "-t", "32", "--show-config",
                           "--quality-mode", "base", "--quality", "12", "--json-only",
                           "--dir_cat", "-i", "missing_dir", "-s", "S", "-o", str(result)])
        self.assertEqual(status, 0)
        self.assertFalse(result.exists())
        data = json.loads(text.getvalue())
        self.assertEqual(data["parameters"]["threads"], 32)
        self.assertEqual(data["effective"], {"dir_cat": True,
                                             "fastplong_args": ["-l", 500, "-q", 12, "-u", 40],
                                             "generate_md5": False, "report_formats": []})

    def test_preview_and_run_validation(self):
        with redirect_stderr(io.StringIO()):
            self.assertEqual(main(["run", "--show-config", "-t", "0"]), 1)
            for args in (["run"], ["run", "--show-config", "--keep", "all", "--json-only"],
                         ["report"], ["summary"]):
                with self.assertRaises(SystemExit) as error:
                    parse_args(args)
                self.assertEqual(error.exception.code, 2)

    def test_docker_paths(self):
        runner = ToolRunner(load_config()["tools"], self.root, io.StringIO())
        cmd = runner.command("seqkit", "stats", self.root / "folder/file.fq.gz")
        self.assertIn("staphb/seqkit:2.13.0", cmd)
        self.assertEqual(cmd[-1], "folder/file.fq.gz")
        with self.assertRaises(ValueError):
            runner.command("seqkit", self.root.parent / "foreign")

    def test_automatic_ids_and_overrides(self):
        source = self.root / "barcode01"
        source.mkdir()
        raw = source / "S1.raw_2.fastq.gz"
        raw.touch()
        self.assertEqual(plan_samples(raw), [(raw, "S1.raw_2")])
        self.assertEqual(plan_samples(source), [(raw, "S1.raw_2")])
        self.assertEqual(plan_samples(raw, "Custom"), [(raw, "Custom")])
        self.assertEqual(plan_samples(source, "Single"), [(raw, "Single")])
        self.assertEqual(plan_samples(source, dir_cat=True), [(source, "barcode01")])
        self.assertEqual(plan_samples(source, "Merged", dir_cat=True), [(source, "Merged")])
        short = source / "A.2.fq.gz"
        short.touch()
        self.assertEqual(plan_samples(source), [(short, "A.2"), (raw, "S1.raw_2")])
        with self.assertRaisesRegex(ValueError, "-s"):
            plan_samples(source, "Ambiguous")

    def test_batch_preflight_prevents_partial_runs(self):
        source, out = self.root / "files", self.root / "out"
        source.mkdir()
        for filename in ("A.fastq.gz", "B.fastq.gz", "B.fq.gz"):
            (source / filename).touch()
        args = ["run", "-i", str(source), "-o", str(out)]
        with patch("main.run_sample") as run:
            error = io.StringIO()
            with redirect_stderr(error):
                self.assertEqual(main(args), 1)
            self.assertIn("B.fastq.gz", error.getvalue())
            self.assertIn("B.fq.gz", error.getvalue())
            self.assertFalse(out.exists())
            (source / "B.fq.gz").rename(source / "bad name.fq.gz")
            with redirect_stderr(io.StringIO()):
                self.assertEqual(main(args), 1)
            self.assertFalse(out.exists())
            (source / "bad name.fq.gz").unlink()
            out.mkdir()
            existing = out / "B.QC.json"
            existing.write_text("previous result")
            with redirect_stderr(io.StringIO()):
                self.assertEqual(main(args), 1)
            self.assertEqual(existing.read_text(), "previous result")
            run.assert_not_called()

    def test_automatic_summary_uses_only_current_results(self):
        from openpyxl import load_workbook

        source, out = self.root / "input", self.root / "results"
        make_reads(source)
        out.mkdir()
        write_json(example(), out / "previous.QC.json")

        def save_sample(raw, output, sample_id, *args, **kwargs):
            data = example()
            data["metadata"]["sample_id"] = sample_id
            path = output / sample_id / "03.QC" / f"{sample_id}.QC.json"
            path.parent.mkdir(parents=True)
            write_json(data, path)
            return path

        args = ["run", "-i", str(source), "-o", str(out)]
        with patch("main.run_sample", side_effect=save_sample), redirect_stdout(io.StringIO()):
            self.assertEqual(main(args), 0)
        book = load_workbook(out / "QC_summary.xlsx")
        self.assertEqual([c.value for c in book.active["A"]], ["sample_id", "0", "1"])
        self.assertEqual(book.active["G3"].value, 220637)
        book.close()
        records = read_json(summarize(out, out / "all.json"))
        self.assertEqual(records["sample_count"], 3)

    def test_batch_failure_does_not_publish_partial_summary(self):
        source, out = self.root / "input", self.root / "out"
        make_reads(source)
        args = ["run", "-i", str(source), "-o", str(out)]
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            with patch("main.run_sample", side_effect=[Path("first.QC.json"), ValueError("failed")]):
                self.assertEqual(main(args), 1)
            target = out / "QC_summary.xlsx"
            self.assertFalse(target.exists())
            out.mkdir()
            target.write_bytes(b"previous")
            with patch("main.run_sample") as run:
                self.assertEqual(main(args), 1)
                run.assert_not_called()
            self.assertEqual(target.read_bytes(), b"previous")

    def test_directory_merge_is_explicit(self):
        source = self.root / "in"
        make_reads(source)
        first = source / "0.fastq.gz"
        second = (source / "1.fastq.gz").rename(source / "1.fq.gz")
        (source / "notes.txt").write_text("ignored")
        make_reads(source / "nested")
        out = self.root / "out"
        args = ["run", "-i", str(source), "-s", "S", "-o", str(out)]
        errors = io.StringIO()
        with redirect_stderr(errors):
            self.assertEqual(main(args), 1)
        self.assertIn("--dir_cat", errors.getvalue())
        self.assertFalse(out.exists())
        with patch("main.run_sample") as run, redirect_stdout(io.StringIO()):
            self.assertEqual(main(args + ["--dir_cat"]), 0)
            self.assertTrue(run.call_args.kwargs["dir_cat"])
        self.assertEqual(input_files(first), [first])
        with self.assertRaisesRegex(ValueError, "--dir_cat"):
            input_files(first, dir_cat=True)
        files = input_files(source, dir_cat=True)
        self.assertEqual(files, [first, second])
        merged = merge_fastq(files, self.root / "merged.fastq.gz")
        self.assertEqual(merged.read_bytes(), first.read_bytes() + second.read_bytes())
        second.unlink()
        self.assertEqual(input_files(source), [first])
        first.unlink()
        with self.assertRaises(ValueError):
            input_files(source, dir_cat=True)

    def test_docker_single_input_is_read_only(self):
        raw = self.root / "external reads.fq.gz"
        raw.touch()
        workspace = self.root / "output"
        runner = ToolRunner(load_config()["tools"], workspace, io.StringIO(), input_file=raw)
        mount = f"{raw}:/input.fastq.gz:ro"
        for tool in ("seqkit", "fastplong"):
            cmd = runner.command(tool, raw)
            self.assertIn(mount, cmd)
            self.assertEqual(cmd[-1], "/input.fastq.gz")
        self.assertNotIn(mount, runner.command("seqkit", "version"))
        with self.assertRaises(ValueError):
            runner.command("seqkit", self.root / "other.fq.gz")

    def test_invalid_sample_and_corrupt_input(self):
        for value in ["..", "a/b", ".", "-flag", "a\n"]:
            with self.assertRaises(ValueError):
                sample_name(value)
        file = self.root / "bad.fq.gz"
        file.write_bytes(gzip.compress(b"@a\nACG\n+\n"))
        with self.assertRaises(ValueError):
            merge_fastq([file], self.root / "merged.fq.gz")

    def test_json_cleanup_preserves_unregistered(self):
        paths = Outputs(self.root, "S")
        target = paths.raw / "generated"
        foreign = paths.raw / "other"
        target.write_text("temp")
        paths.record(target)
        foreign.write_text("keep")
        summary = paths.qc / "S.QC.json"
        data = example()
        data["execution"]["keep"] = "json"
        data["metadata"]["sample_id"] = "S"
        write_json(data, summary)
        paths.record(summary, ("clean", "report"))
        paths.finish(summary, "json")
        self.assertTrue(foreign.exists())
        self.assertFalse(target.exists())
        self.assertEqual(read_json(paths.compact), data)
        with self.assertRaises(FileExistsError):
            Outputs(self.root, "S")

    def test_modified_files_abort_cleanup(self):
        paths = Outputs(self.root, "S1")
        generated = paths.raw / "raw.fastq.gz"
        generated.write_text("original")
        paths.record(generated)
        summary = paths.qc / "S1.QC.json"
        data = example()
        data["execution"]["keep"] = "json"
        write_json(data, summary)
        paths.record(summary)
        generated.write_text("unrelated replacement")
        with self.assertRaises(ValueError):
            paths.finish(summary, "json")
        self.assertEqual(generated.read_text(), "unrelated replacement")
        self.assertTrue(summary.exists())
        self.assertFalse(paths.compact.exists())

    def test_corrupt_json_keeps_files(self):
        paths = Outputs(self.root, "S")
        raw = paths.raw / "generated"
        raw.write_text("temp")
        paths.record(raw)
        summary = paths.qc / "S.QC.json"
        summary.write_text("{}")
        paths.record(summary)
        with self.assertRaises(ValidationError):
            paths.finish(summary, "json")
        self.assertTrue(raw.exists())

    def test_report_uses_recorded_filters_and_versions(self):
        from reportlab.pdfgen.canvas import Canvas

        settings = load_config()["report"]
        settings.update(title="报告测试", company="测序中心", decimal_places=1)
        for mode, label, value in (("mean", "单条读段平均质量", "≥ Q12"),
                                   ("base", "低于 Q12 的碱基占比", "≤ 35%")):
            with self.subTest(mode=mode):
                data = example()
                data["metadata"].update(project_id="Project01", pipeline_version="9.9.9")
                data["software"]["runtime"] = "docker"
                data["software"]["seqkit"]["version"] = "2.8.0"
                data["software"]["fastplong"]["version"] = "0.6.0"
                data["parameters"]["fastplong"].update(
                    quality_mode=mode, quality=12, min_length=500, unqualified_percent_limit=35)
                path = self.root / f"{mode}.QC.json"
                write_json(data, path)
                # Capture the text passed to ReportLab without requiring a PDF reader.
                draw = Canvas.drawString
                with patch.object(Canvas, "drawString", autospec=True, side_effect=draw) as recorded:
                    html, pdf = render_report(path, self.root / mode, settings)
                self.assertTrue(pdf.read_bytes().startswith(b"%PDF"))
                markup = html.read_text()
                pdf_text = "".join(call.args[3] for call in recorded.call_args_list)
                for text in (markup, pdf_text):
                    for item in (label, value, "≥ 500 bp", "Project01", "报告测试", "测序中心",
                                 "95.1%", "读段保留率", "分析软件", "SeqKit", "2.8.0",
                                 "fastplong", "0.6.0", "读段质量与长度过滤"):
                        self.assertIn(item, text)
                    for item in ("docker", "9.9.9", "流程调度", "示例报告", "长度至少"):
                        self.assertNotIn(item, text)
                    if mode == "base":
                        self.assertNotIn("单条读段平均质量", text)
                table = markup.split('class="software"', 1)[1].split("</table>", 1)[0]
                self.assertEqual(table.count('scope="row"'), 2)
                self.assertNotIn("TGS QC", table)
                self.assertEqual(read_json(path), data)

    def test_report_and_summary(self):
        from openpyxl import load_workbook
        path = self.root / "S1.QC.json"
        data = example()
        data["metadata"]["project_id"] = "<demo>"
        write_json(data, path)
        html, pdf = render_report(path, self.root, load_config()["report"])
        self.assertIn("&lt;demo&gt;", html.read_text())
        self.assertIn("1,093,424,140", html.read_text())
        self.assertTrue(pdf.read_bytes().startswith(b"%PDF"))
        book = load_workbook(summarize(self.root, self.root / "total.xlsx"))
        self.assertEqual(book.active["G2"].value, 220637)
        book.close()
        write_json(data, self.root / "dup.QC.json")
        with self.assertRaises(ValueError):
            summarize(self.root, self.root / "summary.csv")

    @unittest.skipUnless(shutil.which("seqkit") and shutil.which("fastplong"), "requires local tools")
    def test_cli_batch_and_merged_directory(self):
        source = self.root / "barcode12"
        make_reads(source)
        first = (source / "0.fastq.gz").rename(source / "Sample.01.fastq.gz")
        (source / "1.fastq.gz").rename(source / "Sample_02.fq.gz")
        (source / "readme.txt").touch()
        make_reads(source / "nested")
        original = {p: p.read_bytes() for p in source.iterdir() if p.is_file()}
        cases = [
            (first, [], {"Sample.01": 1}),
            (first, ["-s", "Manual"], {"Manual": 1}),
            (source, [], {"Sample.01": 1, "Sample_02": 1}),
            (source, ["--dir_cat"], {"barcode12": 2}),
            (source, ["--dir-cat", "-s", "Combined"], {"Combined": 2}),
        ]
        for index, (raw, extra, expected) in enumerate(cases):
            with self.subTest(raw=raw, options=extra), redirect_stdout(io.StringIO()) as stdout:
                out = self.root / f"batch_{index}"
                self.assertEqual(main(["run", "-i", str(raw), "-o", str(out), "--runtime", "local",
                                       "-t", "2", "--keep", "json", "--project-id", "P1", *extra]), 0)
                paths = [out / f"{name}.QC.json" for name in expected]
                if len(expected) > 1:
                    paths.append(out / "QC_summary.json")
                    batch = read_json(paths[-1])
                    self.assertEqual(batch["sample_count"], 2)
                    self.assertEqual([row["sample_id"] for row in batch["samples"]], list(expected))
                    self.assertEqual([row["raw_reads"] for row in batch["samples"]], [4, 4])
                self.assertEqual(sorted(out.iterdir()), sorted(paths))
                self.assertEqual(stdout.getvalue().splitlines(), list(map(str, paths)))
                for name, count in expected.items():
                    data = validate_summary(read_json(out / f"{name}.QC.json"))
                    self.assertEqual(data["metadata"]["sample_id"], name)
                    self.assertEqual(data["metadata"]["project_id"], "P1")
                    self.assertEqual(data["metadata"]["input_files"], count)
                    self.assertEqual(data["raw_data"]["reads"], count * 4)
                    self.assertEqual(data["clean_data"]["reads"], count * 2)
        self.assertEqual({p: p.read_bytes() for p in source.iterdir() if p.is_file()}, original)

    @unittest.skipUnless(shutil.which("seqkit") and shutil.which("fastplong"), "requires local tools")
    def test_direct_single_input(self):
        source = self.root / "reads"
        make_reads(source)
        raw = source / "0.fastq.gz"
        original = {p: p.read_bytes() for p in source.iterdir()}
        cfg = load_config(overrides={"tools": {"runtime": "local"}, "parameters": {"threads": 2}})
        for keep in ("all", "json"):
            cfg["parameters"]["output"]["keep"] = keep
            out = self.root / keep
            with patch("functions.pipeline.merge_fastq", side_effect=AssertionError("unexpected cat")):
                result = run_sample(raw, out, "Single", cfg)
            data = read_json(result)
            self.assertFalse(data["parameters"]["dir_cat"])
            self.assertEqual(data["metadata"]["input_files"], 1)
            self.assertEqual(data["raw_data"]["reads"], 4)
            self.assertEqual(data["clean_data"]["reads"], 2)
            self.assertFalse(list(out.rglob("*.raw.fastq.gz")))
            if keep == "all":
                self.assertTrue((out / "Single/01.RawData/0.fastq.gz.md5").is_file())
            else:
                self.assertEqual(list(out.iterdir()), [result])
        self.assertEqual({p: p.read_bytes() for p in source.iterdir()}, original)

    @unittest.skipUnless(shutil.which("seqkit") and shutil.which("fastplong"), "requires local tools")
    def test_real_pipeline(self):
        source = self.root / "input"
        make_reads(source)
        original = {p: p.read_bytes() for p in source.iterdir()}
        cfg = load_config(overrides={"tools": {"runtime": "local"}, "parameters": {"threads": 2}})
        for mode in ("all", "clean", "report", "json"):
            with self.subTest(mode=mode):
                output = self.root / mode
                cfg["parameters"]["output"]["keep"] = mode
                final = run_sample(source, output, "S1", cfg, dir_cat=True)
                data = validate_summary(read_json(final))
                self.assertTrue(data["parameters"]["dir_cat"])
                self.assertEqual(data["metadata"]["input_files"], 2)
                self.assertEqual(data["raw_data"]["reads"], 8)
                self.assertEqual(data["clean_data"]["reads"], 4)
                self.assertEqual(data["clean_data"]["bases"], 4802)
                self.assertEqual(bool(list(output.rglob("*.raw.fastq.gz"))), mode == "all")
                self.assertEqual(bool(list(output.rglob("*.clean.fastq.gz"))), mode in ("all", "clean"))
                self.assertEqual(bool(list(output.rglob("*.stats.tsv"))), mode in ("all", "clean"))
                self.assertEqual(bool(list(output.rglob("*.QC.pdf"))), mode != "json")
                self.assertEqual(bool(list(output.rglob("*.fastplong.html"))), mode != "json")
                if mode == "json":
                    self.assertEqual(list(output.iterdir()), [output / "S1.QC.json"])
                with self.assertRaises(FileExistsError):
                    run_sample(source, output, "S1", cfg, dir_cat=True)
        cfg["parameters"]["fastplong"]["quality_mode"] = "base"
        legacy = run_sample(source, self.root / "legacy", "S1", cfg, dir_cat=True)
        self.assertEqual(read_json(legacy)["clean_data"]["reads"], 4)
        cfg["parameters"]["output"]["keep"] = "report"
        with patch("functions.pipeline.render_report", side_effect=RuntimeError("report failed")):
            with self.assertRaises(RuntimeError):
                run_sample(source, self.root / "fail", "S1", cfg, dir_cat=True)
        self.assertTrue(list((self.root / "fail").rglob("*.raw.fastq.gz")))
        self.assertFalse(list((self.root / "fail").rglob("*.QC.json")))
        self.assertEqual({p: p.read_bytes() for p in source.iterdir()}, original)


if __name__ == "__main__":
    unittest.main()
