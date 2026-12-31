import gzip
import shutil
from pathlib import Path


def input_files(source, *, dir_cat=False):
    source = Path(source).resolve(strict=True)
    if dir_cat and not source.is_dir():
        raise ValueError("--dir_cat 需要目录作为 -i 输入。分析单个文件请去掉 --dir_cat")
    candidates = sorted(source.iterdir()) if source.is_dir() else [source]
    files = [p for p in candidates if p.is_file() and p.name.endswith((".fastq.gz", ".fq.gz"))]
    if not files:
        raise ValueError("请提供单个样本的 .fastq.gz / .fq.gz 文件或所在目录")
    if not dir_cat and len(files) > 1:
        raise ValueError(f"目录中找到 {len(files)} 个 FASTQ 文件。请用 -i 指定单个文件，"
                         "或确认属于同一样本后加 --dir_cat 合并")
    return files


def validate_fastq(file):
    """Read through the gzip trailer and check four-line FASTQ boundaries."""
    lines, last = 0, b""
    with gzip.open(file, "rb") as data:
        while chunk := data.read(4 * 1024 * 1024):
            lines += chunk.count(b"\n")
            last = chunk[-1:]
    if not lines or lines % 4 or last != b"\n":
        raise ValueError(f"FASTQ 分片为空或记录不完整 {file}")


def merge_fastq(files, target):
    """Concatenate gzip members, checking CRC and record boundaries per shard."""
    with target.open("xb") as out:
        for file in files:
            validate_fastq(file)
            with file.open("rb") as src:
                shutil.copyfileobj(src, out, 4 * 1024 * 1024)
    return target
