"""XaraNext HF waveform selection and private VARA HF 4.9.1 table import."""
import hashlib
import os
from pathlib import Path
import stat
import tempfile

# Pat Desktop's known HF hashes. Never accept FM tables or a named keying.
TABLES={
    "Binary1.dat":"2a6778f7b7c87907c3f7237289423b66cfe88c64464667b15a3338278bbcec55",
    "Binary2.dat":"f367d7e5addfe8da3385d383998afc5f5bb1a43cc17589941fc11ddd1d0afd26",
    "Binary3.dat":"f72b321587f47142cdd45b605cf3de64f5aa961c52193fe22b520dc5ab3ac260",
    "Mod1.dat":"4e69cd7aebb0db45984409717d1d67dfc9257526fa6309bc86ad3dfaf40f4452",
    "Mod2.dat":"0887fa3e0deba8c5e65d2dcb6cc79f7fe9e8e213ceb4716e375e557068e8ad79",
}


def read_table(folder,name):
    with os.fdopen(os.open(str(folder/name),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as f:
        meta=os.fstat(f.fileno())
        if not stat.S_ISREG(meta.st_mode) or meta.st_size>4*1024*1024:
            raise ValueError("Invalid waveform file")
        data=f.read(4*1024*1024)
    if hashlib.sha256(data).hexdigest()!=TABLES[name]:
        raise ValueError("Incorrect VARA HF 4.9.1 file: "+name)
    return data


def ready(root):
    folder=root/"vara-2027"
    try:
        if folder.is_symlink() or set(p.name for p in folder.iterdir())!=set(TABLES):
            return False
        for name in TABLES:
            read_table(folder,name)
        return True
    except (OSError,ValueError):
        return False


def import_usb(root):
    from front_port import front,UsbExportError
    folder=root/"vara-2027"
    with tempfile.TemporaryDirectory(dir=str(root)) as tmp:
        staged=Path(tmp)/"verified"
        staged.mkdir(mode=0o700)
        try:
            with front(False) as (drive,_,_):
                # An installed HF directory copied intact is also accepted.
                # Never combine incomplete sets or follow directory symlinks.
                options=[drive/"K4-Pat"/"VARA-HF",drive/"VARA",drive/"VARA HF"]
                source=next((path for path in options if not path.parent.is_symlink()
                             and not path.is_symlink() and path.is_dir()
                             and all((path/name).is_file() for name in TABLES)),None)
                if source is None:
                    raise ValueError("No complete HF 4.9.1 set on front USB. Version 4.9.3 omits the files.")
                for name in TABLES:
                    (staged/name).write_bytes(read_table(source,name))
        except UsbExportError as exc:
            raise ValueError(str(exc)) from exc
        except OSError as exc:
            raise ValueError("Place the five VARA HF 4.9.1 files in K4-Pat/VARA-HF on front USB.") from exc
        if not all(read_table(staged,name) for name in TABLES):
            raise ValueError("Cannot verify the staged HF files.")
        old=Path(tmp)/"previous"
        if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
            raise ValueError("Invalid local VARA HF folder")
        if folder.exists():
            folder.rename(old)
        try:
            staged.rename(folder)
        except OSError:
            if old.exists():
                old.rename(folder)
            raise


def waveform(root,choice):
    # 4.9.3 withdrew the 4.9.1 clock switch. Freeze a concrete choice for
    # the whole session, including across New Year and an offline clock reset.
    if choice in ("Auto","Legacy"):
        return "Legacy"
    if choice!="2027":
        raise ValueError("Choose Auto, Legacy or 2027 for VARA HF.")
    if not ready(root):
        raise ValueError("2027 needs verified VARA HF 4.9.1 files. See Winlink Setup → VARA HF.")
    return "2027"
