"""Track individual outputs of an exclusive, newly created sample directory."""
from pathlib import Path

from .config import KEEP
from .qc_summary import validate_summary
from .utils import read_json, sample_name


def identity(path):
    stat = path.lstat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


def check_output(output, sample):
    parent = Path(output).resolve()
    root = parent / sample_name(sample)
    compact = parent / f"{sample}.QC.json"
    for target in (root, compact):
        if target.exists() or target.is_symlink():
            raise FileExistsError(f"样本 {sample} 的输出已存在 {target}")
    return root, compact


class Outputs:
    def __init__(self, output, sample):
        self.root, self.compact = check_output(output, sample)
        self.parent = self.root.parent
        self.root.mkdir(parents=True, mode=0o700, exist_ok=False)
        self.files = {}
        self.directories = []
        for name in ("01.RawData", "02.CleanData", "03.QC", "logs"):
            directory = self.root / name
            directory.mkdir()
            self.directories.append(directory)
        self.raw, self.clean, self.qc, self.logs = self.directories

    def record(self, path, keep_in=()):
        if path.parent not in self.directories or path.resolve() != path or not path.is_file():
            raise ValueError(f"异常输出路径 {path}")
        self.files[path] = (identity(path), keep_in)
        return path

    def finish(self, summary, keep):
        # Validate the actual published bytes before removing any intermediates.
        if summary not in self.files:
            raise ValueError("未登记 JSON")
        data = validate_summary(read_json(summary))
        if (keep not in KEEP or data["execution"]["keep"] != keep
                or data["metadata"]["sample_id"] != self.root.name):
            raise ValueError("保留模式或样本与 JSON 不一致，停止清理")
        if keep == "all":
            return summary
        for path, (original, _) in self.files.items():
            if path.resolve() != path or identity(path) != original:
                raise ValueError(f"文件已变化，停止清理 {path}")
        if keep == "json":
            self.compact.hardlink_to(summary)
            validate_summary(read_json(self.compact))
        for path, (_, modes) in self.files.items():
            if keep not in modes and (path != summary or keep == "json"):
                path.unlink()
        for directory in self.directories + [self.root]:
            if not any(directory.iterdir()):
                directory.rmdir()
        return self.compact if keep == "json" else summary
