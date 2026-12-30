"""Locations shared by source builds and installed copies."""
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
ASSETS = ROOT / "assets"
DATA_DIR = Path(os.environ.get("THUNDECKY_DATA_DIR") or
                Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ThunDecky").resolve()


def media_executable(name):
    bundled = ROOT / "ffmpeg" / f"{name}.exe"
    if bundled.is_file():
        return str(bundled)
    binary = shutil.which(name)
    if binary:
        return binary
    raise FileNotFoundError(f"{name} was not found in the application or on PATH")
