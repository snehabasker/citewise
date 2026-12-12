"""Assemble dist/function/ (function_app.py + host.json + requirements.txt + citewise/) and zip it.

Deploy with remote build:
  az functionapp deployment source config-zip -g <rg> -n <func> --src dist/function.zip \
      --build-remote true
"""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def package(out: Path = ROOT / "dist" / "function") -> Path:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for name in ("function_app.py", "host.json", "requirements.txt"):
        shutil.copy2(ROOT / "functions" / name, out / name)
    shutil.copytree(ROOT / "src" / "citewise", out / "citewise",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "api.py", "cli.py"))
    return Path(shutil.make_archive(str(out), "zip", out))


if __name__ == "__main__":
    print(package())
