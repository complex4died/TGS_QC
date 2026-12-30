from .utils import read_json


def filter_args(settings):
    args = ["-l", settings["min_length"]]
    if settings["quality_mode"] == "mean":
        # Disable the separate default Q15/40% rule for read-mean filtering.
        args.extend(["-m", settings["quality"], "-u", 100])
    else:
        args.extend(["-q", settings["quality"], "-u", settings["unqualified_percent_limit"]])
    return args


def run_fastplong(runner, raw, clean, html, json_file, parameters):
    runner.run("fastplong", "-i", raw, "-o", clean, "-h", html, "-j", json_file,
               "-w", parameters["threads"], *filter_args(parameters["fastplong"]))
    result = read_json(json_file)
    if not html.stat().st_size or not clean.is_file():
        raise ValueError("fastplong 输出不完整")
    return result
