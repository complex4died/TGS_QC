from pathlib import Path

from .utils import ROOT, read_json

KEEP = ("all", "clean", "report", "json")
RUNTIMES = ("docker", "local")


def _merge(base, changes):
    if not isinstance(changes, dict):
        raise ValueError("配置必须是 JSON 对象")
    for key, value in changes.items():
        if key not in base:
            raise ValueError(f"未知配置项 {key}")
        if isinstance(base[key], dict):
            _merge(base[key], value)
        elif type(value) is not type(base[key]):
            raise ValueError(f"配置类型错误 {key}")
        else:
            base[key] = value


def load_config(directory=None, overrides=None):
    """Overlay partial JSON config files, then CLI overrides."""
    config = {}
    if directory and not Path(directory).is_dir():
        raise NotADirectoryError(directory)
    for name in ("parameters", "tools", "report"):
        filename = name + ".json"
        settings = read_json(ROOT / "config" / filename)
        if directory:
            custom = Path(directory) / filename
            if custom.exists():
                _merge(settings, read_json(custom))
        config[name] = settings
    _merge(config, overrides or {})
    params, tools, report = config["parameters"], config["tools"], config["report"]
    fp = params["fastplong"]
    if params["output"]["keep"] not in KEEP or tools["runtime"] not in RUNTIMES:
        raise ValueError("无效的 keep 或 runtime")
    if params["threads"] < 1 or fp["min_length"] < 1:
        raise ValueError("线程数和最短长度必须大于 0")
    if fp["quality_mode"] not in ("mean", "base") or not 0 <= fp["quality"] <= 36:
        raise ValueError("quality_mode 选择 mean/base，quality 应在 0–36 之间")
    if not 0 <= fp["unqualified_percent_limit"] <= 100:
        raise ValueError("低质量碱基比例应在 0–100 之间")
    if not report["format"] or not set(report["format"]) <= {"html", "pdf"}:
        raise ValueError("报告格式仅支持 html、pdf")
    if not 0 <= report["decimal_places"] <= 6:
        raise ValueError("decimal_places 应在 0–6 之间")
    return config
