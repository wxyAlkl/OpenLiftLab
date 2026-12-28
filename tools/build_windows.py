"""Build on Windows with Python 3.10+ and PyInstaller 6."""

import os
from pathlib import Path
import sys
import subprocess
import tempfile
import shutil
import zipfile
from hashlib import sha256

BASE = Path(__file__).resolve().parents[1]


def main():
    if os.name != "nt":
        raise SystemExit("Build the executable on Windows.")
    work = BASE / "build"
    work.mkdir(exist_ok=True)
    dest = BASE / "dist" / "v2.0.0"
    dest.mkdir(parents=True, exist_ok=True)
    folder = dest / "OpenLiftLab"
    if folder.exists():
        raise SystemExit(
            "Build into a clean dist/OpenLiftLab directory to avoid bundling local data."
        )
    prefix = Path(sys.prefix)
    dlls = prefix / "Library" / "bin"
    extra = []
    for name in ("libbz2.dll", "libcrypto-3-x64.dll", "libssl-3-x64.dll", "liblzma.dll"):
        if (dlls / name).is_file():
            extra.extend(["--add-binary", str(dlls / name) + ":."])
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        env = dict(
            os.environ,
            TEMP=tmp,
            TMP=tmp,
            PYINSTALLER_CONFIG_DIR=tmp,
            PATH=str(dlls) + os.pathsep + os.getenv("PATH", ""),
        )
        subprocess.run(
            [
                sys.executable,
                "-m",
                "PyInstaller",
                "--clean",
                "--noconfirm",
                "--log-level",
                "WARN",
                "--onefile",
                "--console",
                "--noupx",
                "--name",
                "OpenLiftLab",
                "--workpath",
                tmp,
                "--specpath",
                tmp,
                "--distpath",
                str(folder),
                "--add-data",
                str(BASE / "web") + ":web",
                "--add-data",
                str(BASE / "study" / "model.json") + ":study",
                "--add-data",
                str(BASE / "study" / "dashboard.json") + ":study",
                "--add-data",
                str(BASE / "study" / "measurements.csv") + ":study",
                "--add-data",
                str(BASE / "study" / "external" / "matched.csv") + ":study/external",
                "--hidden-import",
                "statistics",
                "--hidden-import",
                "random",
                "--hidden-import",
                "heapq",
                *extra,
                str(BASE / "run.py"),
            ],
            cwd=BASE,
            env=env,
            check=True,
        )
    for name in [
        "LICENSE",
        "README.md",
        "docs/API.md",
        "docs/SCORING.md",
        "docs/RESEARCH.md",
        "study/PROTOCOL.md",
        "study/model.json",
        "web/vendor/THREE-LICENSE.txt",
        "examples/my_controller.py",
        "examples/single_controller.py",
        "examples/trips.csv",
        "examples/dispatch.cpp",
    ]:
        destfile = folder / name
        destfile.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(BASE / name, destfile)
    for path in [prefix / "LICENSE_PYTHON.txt", prefix / "LICENSE.txt"]:
        if path.is_file():
            shutil.copyfile(path, folder / "LICENSE-PYTHON.txt")
            break
    for path in (prefix / "Lib" / "site-packages").glob(
        "pyinstaller-*.dist-info/licenses/COPYING.txt"
    ):
        shutil.copy2(path, folder / "PYINSTALLER-COPYING.txt")
    for part in ("openssl", "bzip2", "liblzma", "xz", "zlib", "libzlib"):
        for meta in (prefix / "conda-meta").glob(part + "-*.json"):
            licenses = prefix / "pkgs" / meta.stem / "info" / "licenses"
            if licenses.is_dir():
                shutil.copytree(licenses, folder / "licenses" / part, dirs_exist_ok=True)
    for name in ("lab.png", "research.png"):
        shutil.copy2(BASE / "docs" / name, folder / "docs" / name)
    (folder / "Run-Research.cmd").write_text(
        '@echo off\ncd /d "%~dp0"\nOpenLiftLab.exe serve --research-page --open --port 8775\nif errorlevel 1 pause\n',
        encoding="ascii",
    )
    (folder / "Run-My-Controller.cmd").write_text(
        '@echo off\ncd /d "%~dp0"\nOpenLiftLab.exe serve --plugin examples/my_controller.py --open --port 8773\nif errorlevel 1 pause\n',
        encoding="ascii",
    )

    archive = dest / "OpenLiftLab-Windows-x64.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for file in folder.rglob("*"):
            if file.is_file() and "__pycache__" not in file.parts:
                z.write(file, file.relative_to(dest))
    print(archive, sha256(archive.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
