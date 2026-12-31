import gzip
import shutil
from pathlib import Path

from .utils import sample_name

FASTQ_SUFFIXES = (".fastq.gz", ".fq.gz")


def input_files(source, *, dir_cat=False):
    source = Path(source).absolute()
    if not source.exists():
        raise FileNotFoundError(source)
    if dir_cat and not source.is_dir():
        raise ValueError("--dir_cat 需要目录作为 -i 输入。分析单个文件请去掉 --dir_cat")
    candidates = sorted(source.iterdir()) if source.is_dir() else [source]
    files = [p for p in candidates if p.is_file() and p.name.endswith(FASTQ_SUFFIXES)]
    if not files:
        raise ValueError("未找到 .fastq.gz 或 .fq.gz 文件，请检查输入路径")
    return files


def plan_samples(source, sample=None, *, dir_cat=False):
    """Resolve the input paths and validate all sample IDs before running any tools."""
    source = Path(source).absolute()
    if dir_cat:
        if not source.is_dir():
            raise ValueError("--dir_cat 需要目录作为 -i 输入。分析单个文件请去掉 --dir_cat")
        default_id = source.resolve().name if source.name == ".." else source.name
        return [(source, sample_name(default_id if sample is None else sample))]

    files = input_files(source)
    if sample is not None and len(files) > 1:
        raise ValueError("多个文件分别分析时请省略 -s。若为同一样本的分片，请加 --dir_cat 合并")

    samples = []
    seen = {}
    for file in files:
        suffix = next(ext for ext in FASTQ_SUFFIXES if file.name.endswith(ext))
        name = file.name.removesuffix(suffix) if sample is None else sample
        try:
            sample_id = sample_name(name)
        except ValueError as error:
            raise ValueError(f"{file.name} 对应的样本 ID {name!r} 无效。{error}") from error
        if sample_id in seen:
            raise ValueError(f"样本 ID 重复 {sample_id}，文件为 {seen[sample_id]} 和 {file.name}")
        seen[sample_id] = file.name
        samples.append((file, sample_id))
    return samples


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
