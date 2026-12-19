"""Prepare a private K4 USB folder from the original VARA HF installer (Linux/WSL)."""
import argparse
import contextlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile

from vara_hf import TABLES, read_table

# Published by Pat Desktop for HF. Do not silently substitute VARA FM or v4.9.3.
SOURCE = "https://downloads.winlink.org/VARA%20Products/VARA%20HF%20v4.9.1%20%20setup.zip"
LIMIT = 64 << 20


def copy_limited(stream, path):
    with path.open("xb") as out:
        while True:
            chunk = stream.read(65536)
            if not chunk:
                return
            if out.tell() + len(chunk) > LIMIT:
                raise ValueError("Installer exceeds 64 MiB")
            out.write(chunk)


def extract(source, tmp):
    if source is None:
        source = tmp / "installer.zip"
        req = urllib.request.Request(SOURCE, headers={"User-Agent": "K4-Pat/1.0"})
        with contextlib.closing(urllib.request.urlopen(req, timeout=35)) as response:
            if not response.geturl().startswith("https://"):
                raise ValueError("Non-HTTPS installer redirect")
            copy_limited(response, source)
    if source.is_dir():
        return source
    if source.stat().st_size > LIMIT:
        raise ValueError("Installer exceeds 64 MiB")
    if source.suffix.lower() == ".zip":
        with zipfile.ZipFile(source) as archive:
            exes = [f for f in archive.infolist() if f.filename.lower().endswith(".exe")]
            if len(exes) != 1:
                raise ValueError("Expected one installer inside the ZIP")
            source = tmp / "installer.exe"
            with archive.open(exes[0]) as exe:
                copy_limited(exe, source)
    if source.suffix.lower() != ".exe":
        raise ValueError("Specify the HF setup ZIP, EXE or extracted installation folder")
    wanted = ["--include", "app/ChangeLog.txt"]
    for name in TABLES:
        wanted.extend(["--include", "app/" + name])
    subprocess.run(["innoextract", "--silent", "--output-dir", str(tmp), *wanted,
                    str(source.resolve())], check=True, timeout=90, cwd=tmp,
                   stdin=subprocess.DEVNULL)
    return tmp / "app"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Front USB root or an empty staging directory")
    parser.add_argument("--source", type=Path, help="Original setup ZIP, EXE or installed HF directory")
    args = parser.parse_args()
    os.umask(0o077)
    target = args.output / "K4-Pat/VARA-HF"
    if target.exists() or target.is_symlink():
        raise ValueError("Output already exists. Choose an empty staging directory.")
    with tempfile.TemporaryDirectory() as tmp:
        folder = extract(args.source, Path(tmp))
        if not all((folder / name).is_file() for name in TABLES):
            raise ValueError("Missing VARA HF 4.9.1 data. No table set was written.")
        files = {name: read_table(folder, name) for name in TABLES}
        target.parent.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(dir=target.parent))
        try:
            for name, data in files.items():
                (stage / name).write_bytes(data)
                read_table(stage, name)
            stage.rename(target)
        finally:
            if stage.exists():
                shutil.rmtree(stage)
    print("Verified all five HF files in", target)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc))

