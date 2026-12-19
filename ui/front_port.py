"""Use only verified front-port volumes as the unprivileged mapper account."""

import contextlib
import hashlib
import os
from pathlib import Path
import re
import stat
import time


BLOCKS = Path("/sys/class/block")
MOUNTINFO = Path("/proc/self/mountinfo")
FRONT_PORT = "1-3.1"


class UsbExportError(RuntimeError):
    pass


def _mounts():
    # Self-created mountpoint names contain no mountinfo escape characters.
    for line in MOUNTINFO.read_text(errors="replace").splitlines():
        fields = line.split()
        yield fields[4], (fields[2], fields[fields.index("-") + 1], fields[5].split(","))


def _identify(writing=False):
    drives = []
    for block in BLOCKS.glob("sd*"):
        if not re.fullmatch(r"sd[a-z]+", block.name) or block.name == "sda":
            continue
        disk = block.resolve(strict=True)
        interface = next((p for p in disk.parents if (p / "bInterfaceClass").is_file()), None)
        if (interface and interface.parent.name == FRONT_PORT and
                (interface / "bInterfaceClass").read_text().strip() == "08" and
                (disk / "removable").read_text().strip() == "1"):
            drives.append((disk, interface.parent))
    if len(drives) != 1:
        raise UsbExportError("Insert one FAT32 flash drive in the front USB port.")
    disk, usb = drives[0]
    partitions = [p for p in disk.glob(disk.name + "*") if (p / "partition").exists()]
    if len(partitions)>1 or (partitions and partitions[0].name!=disk.name+"1"):
        raise UsbExportError("Use one FAT32 volume on the front drive.")
    volume = partitions[0] if partitions else disk
    mount = "/run/k4patusb" if partitions else "/run/k4patdisk"
    node = (Path("/dev") / volume.name).lstat()
    number = (volume / "dev").read_text().strip()
    if not stat.S_ISBLK(node.st_mode) or number != "%d:%d" % (os.major(node.st_rdev),os.minor(node.st_rdev)):
        raise UsbExportError("Drive changed. Check again.")
    occupied = {m[0] for path, m in _mounts() if path != mount}
    for block in [disk] + partitions:
        if (block / "dev").read_text().strip() in occupied or any((block / "holders").iterdir()):
            raise UsbExportError("Front USB is busy. Wait a few seconds and retry.")
        if writing and (block / "ro").read_text().strip() != "0":
            raise UsbExportError("USB drive is read-only.")
    identity = (str(volume), number, node.st_ino, node.st_ctime_ns,
                (usb / "devnum").read_text().strip(), (volume / "size").read_text().strip())
    return mount, number, hashlib.sha256(repr(identity).encode()).hexdigest()


def _verify(mount, number, fd, writing):
    actual, fs, opts = dict(_mounts()).get(mount, (None,None,[]))
    device = os.fstat(fd).st_dev
    if (actual != number or fs != "vfat" or not {"nodev","nosuid","noexec"}.issubset(opts)
            or (writing and "rw" not in opts) or number != "%d:%d" % (os.major(device), os.minor(device))):
        raise UsbExportError("Cannot verify the front FAT32 volume.")


@contextlib.contextmanager
def front(writing):
    # Only use the OS-managed front-port automounts. Never run mount or open raw disks.
    identity = _identify(writing)
    mount, number, token = identity
    if not any(p==mount and fs=="autofs" for p,(_,fs,_) in _mounts()):
        raise UsbExportError("Front USB automount unavailable.")
    try:
        fd = os.open(mount,os.O_DIRECTORY|os.O_RDONLY|os.O_NOFOLLOW)
    except OSError as err:
        raise UsbExportError("Cannot open the front drive. Check FAT32 and retry.") from err
    try:
        _verify(mount,number,fd,writing)
        if _identify(writing) != identity:
            raise UsbExportError("Drive changed. Check again.")
        yield Path("/proc/self/fd") / str(fd), token, "Front USB"
        if _identify(writing) != identity:
            raise UsbExportError("Drive changed during transfer.")
        _verify(mount,number,fd,writing)
    finally:
        os.close(fd)
    if writing:
        # Return 'safe to remove' only after the OS has released the filesystem.
        until = time.monotonic()+12
        while any(dev==number for _,(dev,_,_) in _mounts()):
            if time.monotonic()>=until:
                raise UsbExportError("Drive still mounted. Leave it connected until idle.")
            time.sleep(.25)


