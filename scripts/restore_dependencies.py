"""Restore PyQt6 to a local portable Python environment from an offline wheelhouse."""

import argparse
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def restore(platform):
    if platform == "windows":
        target = ROOT / "runtime/windows/Lib/site-packages"
        wheels = ROOT / "wheelhouse/windows-x86_64"
    else:
        target = ROOT / "runtime/linux/python/lib/python3.12/site-packages"
        wheels = ROOT / "wheelhouse/linux-x86_64"

    files = sorted(wheels.glob("*.whl"))
    if len(files) != 3:
        raise RuntimeError(f"Expected three PyQt6, Qt6, and sip wheels in {wheels}")

    target.mkdir(parents=True, exist_ok=True)
    target_root = target.resolve()
    for path in files:
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                destination = (target / info.filename).resolve()
                if not destination.is_relative_to(target_root):
                    raise RuntimeError(f"Unsafe member in {path.name}")
            archive.extractall(target)
        print(f"Restored {path.name}")
    print(f"Packages are available in {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--platform",
        choices=["windows", "linux"],
        default="windows" if sys.platform == "win32" else "linux",
    )
    restore(parser.parse_args().platform)
