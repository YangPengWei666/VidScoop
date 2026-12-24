#!/usr/bin/env python3
"""Build a single-file vidscoop.pyz (stdlib zipapp) + sha256 checksum.

Zero-dependency core makes this viable: users with Python 3.10+ and
ffmpeg on PATH can run `python vidscoop.pyz analyze ...` with no install.
"""
import hashlib
import pathlib
import shutil
import tempfile
import zipapp

root = pathlib.Path(__file__).resolve().parent.parent
out = root / "dist"
out.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as td:
    stage = pathlib.Path(td)
    shutil.copytree(root / "vidscoop", stage / "vidscoop",
                    ignore=shutil.ignore_patterns("__pycache__"))
    (stage / "__main__.py").write_text(
        "from vidscoop.cli import main\nraise SystemExit(main())\n")
    target = out / "vidscoop.pyz"
    zipapp.create_archive(stage, target, interpreter="/usr/bin/env python3")
digest = hashlib.sha256(target.read_bytes()).hexdigest()
(out / "checksums.txt").write_text(f"{digest}  vidscoop.pyz\n")
print(target, digest)
