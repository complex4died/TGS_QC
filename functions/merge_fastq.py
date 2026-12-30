import gzip
import shutil
from pathlib import Path


def input_files(source):
    source = Path(source).resolve(strict=True)
    candidates = sorted(source.iterdir()) if source.is_dir() else [source]
    files = [p for p in candidates if p.is_file() and p.name.endswith((".fastq.gz", ".fq.gz"))]
    if not files:
        raise ValueError("请提供单个样本的 .fastq.gz / .fq.gz 文件或所在目录")
    return files


def merge_fastq(files, target):
    """Concatenate gzip members, checking CRC and record boundaries per shard."""
    with target.open("xb") as out:
        for file in files:
            lines, last = 0, b""
            with gzip.open(file, "rb") as data:
                while chunk := data.read(4 * 1024 * 1024):
                    lines += chunk.count(b"\n")
                    last = chunk[-1:]
            if not lines or lines % 4 or last != b"\n":
                raise ValueError(f"FASTQ 分片为空或记录不完整 {file}")
            with file.open("rb") as src:
                shutil.copyfileobj(src, out, 4 * 1024 * 1024)
    return target
