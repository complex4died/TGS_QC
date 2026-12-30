import csv


def run_seqkit(runner, fastq, output, threads):
    runner.run("seqkit", "stats", "-aT", "-j", threads, "-o", output, fastq)
    return output


def parse_seqkit(path):
    with open(path, encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    if len(rows) != 1:
        raise ValueError(f"预期一条 SeqKit 记录 {path}")
    row = rows[0]
    fields = {"reads": "num_seqs", "bases": "sum_len", "min_length": "min_len",
              "max_length": "max_len", "n50": "N50"}
    metrics = {key: int(row[col]) for key, col in fields.items()}
    for key, col in (("avg_length", "avg_len"), ("q20_pct", "Q20(%)"),
                     ("q30_pct", "Q30(%)"), ("avg_quality", "AvgQual"), ("gc_pct", "GC(%)")):
        metrics[key] = float(row[col])
    return metrics
