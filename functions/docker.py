"""Run the same tool arguments locally or inside a restricted Docker mount."""
import os
import re
import shlex
import subprocess
from pathlib import Path


class ToolRunner:
    def __init__(self, settings, workspace, log):
        self.runtime = settings["runtime"]
        self.tools = settings["tools"]
        self.root = Path(workspace).resolve()
        self.log = log

    def command(self, name, *args):
        spec = self.tools[name]
        command = []
        if self.runtime == "docker":
            command = [
                "docker", "run", "--rm", "--network", "none",
                "--user", f"{os.getuid()}:{os.getgid()}",
                "-v", f"{self.root}:/work", "-w", "/work",
                f"{spec['image']}:{spec['version']}",
            ]
        command.append(spec["executable"])
        for arg in args:
            if isinstance(arg, Path):
                arg = arg.resolve().relative_to(self.root)
            command.append(str(arg))
        return command

    def run(self, name, *args):
        command = self.command(name, *args)
        print(shlex.join(command), file=self.log, flush=True)
        result = subprocess.run(command, cwd=self.root, text=True, capture_output=True)
        print(result.stdout, result.stderr, file=self.log, flush=True)
        if result.returncode:
            raise RuntimeError(f"{name} 执行失败 ({result.returncode}) {result.stderr[-600:]}")
        return result.stdout + "\n" + result.stderr

    def versions(self):
        versions = {"runtime": self.runtime}
        for name, flag in (("seqkit", "version"), ("fastplong", "--version")):
            spec = self.tools[name]
            text = self.run(name, flag)
            match = re.search(rf"(?i){name}\s+v?(\d+\.\d+(?:\.\d+)*)", text)
            if not match:
                raise ValueError(f"无法识别 {name} 版本，请检查日志")
            info = {"version": match[1], "configured_version": spec["version"]}
            if self.runtime == "docker":
                image = f"{spec['image']}:{spec['version']}"
                info["image"] = image
                info["image_id"] = subprocess.check_output(
                    ["docker", "image", "inspect", "--format", "{{.Id}}", image], text=True
                ).strip()
                if match[1] != spec["version"]:
                    raise ValueError(f"{image} 内软件版本为 {match[1]}，与配置不符")
            versions[name] = info
        return versions
