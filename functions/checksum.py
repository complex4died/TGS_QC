import hashlib


def generate_md5(path, *, output_dir=None):
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as stream:
        while block := stream.read(4 * 1024 * 1024):
            digest.update(block)
    target = (output_dir or path.parent) / (path.name + ".md5")
    with target.open("x", encoding="utf-8") as out:
        out.write(f"{digest.hexdigest()}  {path.name}\n")
    return target
