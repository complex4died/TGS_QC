import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$"


def sample_name(value):
    if not re.fullmatch(SAMPLE_PATTERN, value):
        raise ValueError("样本名须以字母或数字开头，只能含字母、数字、_、-、.，最多 100 字符")
    return value


def read_json(path):
    with Path(path).open(encoding="utf-8") as stream:
        return json.load(stream)


def write_json(data, path):
    """Publish a complete JSON file without replacing an existing result."""
    path = Path(path)
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as tmp:
        tmp.write(payload + "\n")
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        os.link(tmp.name, path)
    finally:
        Path(tmp.name).unlink()
