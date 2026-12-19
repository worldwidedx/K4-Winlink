"""Private JSON request over stdin. The USB volume is data only."""
import base64
import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import sys
import tempfile

LIMIT = 32 * 1024 * 1024
ATTACH_LIMIT = 1024 * 1024
FOLDERS = ("Inbox", "Outbox", "Drafts", "Sent", "Trash")
NAME = r"\d{8}-\d{6}-[a-f0-9]{8}\.k4pat"


def encode(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), allow_nan=False).encode()


def check_rows(kind, rows):
    fields = ({"id", "time", "station", "mode", "status", "body"} if kind == "Logs"
              else {"id", "time", "from", "to", "cc", "subject", "body", "folder", "files"})
    seen = set()
    if not isinstance(rows, list) or not 0 < len(rows) <= 10000:
        raise ValueError("Empty or oversized backup.")
    for row in rows:
        expected = fields
        if kind == "Messages" and isinstance(row, dict):
            if "trashFrom" in row:
                if row.get("folder") != "Trash" or row["trashFrom"] not in ("Inbox","Outbox","Drafts","Sent"):
                    raise ValueError("Invalid original folder in Trash.")
                expected = expected | {"trashFrom"}
            if "read" in row:
                if row.get("trashFrom", row.get("folder")) != "Inbox" or not isinstance(row["read"], bool):
                    raise ValueError("Invalid Inbox read status.")
                expected = expected | {"read"}
        if (not isinstance(row, dict) or set(row) != expected or
                any(not isinstance(row[k], str) for k in fields - {"files"}) or
                not re.fullmatch("[a-f0-9-]{32,36}", row["id"]) or row["id"] in seen):
            raise ValueError("Invalid record in backup.")
        seen.add(row["id"])
        if kind == "Logs":
            # Structured app events only. Never copy settings or authentication traces.
            row["body"] = re.sub(r"(?im)^.*(?:password|secret|token|auth|;PR:|;PQ:).*$",
                                 "[redacted]", row["body"])
        else:
            if row["folder"] not in FOLDERS or not isinstance(row["files"], list):
                raise ValueError("Invalid mailbox or attachments.")
            for f in row["files"]:
                if (not isinstance(f, dict) or set(f) != {"name", "data"} or
                        not isinstance(f["name"], str) or not isinstance(f["data"], str) or
                        not re.fullmatch(r"[^/\\:\x00-\x1f]{1,255}", f["name"]) or
                        f["name"] in (".", "..")):
                    raise ValueError("Invalid attachment name.")
                base64.b64decode(f["data"], validate=True)
    return rows


@contextlib.contextmanager
def medium(req, folder):
    if folder:
        root = Path(folder).resolve(strict=True)
        st = root.stat()
        token = hashlib.sha256(repr((str(root), st.st_dev, st.st_ino)).encode()).hexdigest()
        yield root, token, root.name or str(root)
    else:
        import front_port as port
        with port.front(req["action"] in ("export", "saveFile")) as mounted:
            yield mounted


def valid_component(name):
    return (isinstance(name, str) and
            bool(re.fullmatch(r'[^/\\:*?"<>|\x00-\x1f\x7f]{1,255}', name)) and
            not name.startswith(".") and name == name.rstrip(" .") and
            not re.match(r"(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)", name))


def link(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def subfolder(root, parts, create=False):
    if not isinstance(parts, list) or len(parts) > 64:
        raise ValueError("Invalid USB folder.")
    path = root
    for part in parts:
        if not valid_component(part):
            raise ValueError("Invalid USB folder.")
        path = path / part
        if link(path):
            raise ValueError("Use regular USB folders.")
        if create:
            path.mkdir(exist_ok=True)
        if not path.is_dir():
            raise ValueError("Folder unavailable. Refresh the USB list.")
    return path


def file_stamp(st):
    # A FAT automount can assign fresh inode numbers between taps.
    return "%d-%d" % (st.st_size, st.st_mtime_ns)


def browse(path):
    entries = []
    for item in path.iterdir():
        if (not valid_component(item.name) or
                item.name.casefold() in ("system volume information", "$recycle.bin") or link(item)):
            continue
        st = item.stat()
        if stat.S_ISDIR(st.st_mode):
            entries.append(dict(name=item.name, folder=True))
        elif stat.S_ISREG(st.st_mode):
            entries.append(dict(name=item.name, bytes=st.st_size, stamp=file_stamp(st)))
        if len(entries) > 2048:
            raise ValueError("Over 2,048 entries. Use a smaller USB folder.")
    return sorted(entries, key=lambda f: (not f.get("folder"), f["name"].casefold()))


def attach(path, name, stamp):
    if not valid_component(name) or link(path / name):
        raise ValueError("Invalid attachment name.")
    if len(name.encode("utf-8")) > 255:
        raise ValueError("Shorten the filename to 255 bytes or less for Pat.")
    flags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
             | getattr(os, "O_BINARY", 0))
    with os.fdopen(os.open(path / name, flags), "rb") as src:
        st = os.fstat(src.fileno())
        if not stat.S_ISREG(st.st_mode) or file_stamp(st) != stamp:
            raise ValueError("File changed. Refresh the USB list.")
        if st.st_size > ATTACH_LIMIT:
            raise ValueError("Choose a file of 1 MiB or less.")
        data = src.read(ATTACH_LIMIT + 1)
        if len(data) != st.st_size or file_stamp(os.fstat(src.fileno())) != stamp:
            raise ValueError("USB file changed while reading it.")
    return dict(name=name, data=base64.b64encode(data).decode("ascii"))


def save_attachment(root, file):
    name = file["name"]
    if not valid_component(name):
        raise ValueError("This filename is not safe for FAT32. Export the whole message instead.")
    data = base64.b64decode(file["data"], validate=True)
    if len(data) > shutil.disk_usage(root).free:
        raise ValueError("Not enough free space on the front drive.")
    dest = subfolder(root, ["K4-Pat", "Attachments"], create=True)
    stem, ext = os.path.splitext(name)
    for i in range(1000):
        target = dest / (name if not i else "%s (%d)%s" % (stem, i, ext))
        try:
            out = target.open("xb")
        except FileExistsError:
            continue
        try:
            with out:
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
            with target.open("rb") as check:
                if check.read(len(data)+1) != data:
                    raise ValueError("Could not verify the saved attachment.")
        except Exception:
            target.unlink()
            raise
        return dict(file=target.name)
    raise ValueError("Too many copies of this file. Use another drive.")


def read_bundle(path, kind):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > LIMIT:
        raise ValueError("Invalid backup file or larger than 32 MiB.")
    with path.open("rb") as src:
        data = src.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("Backup is too large.")
    doc = json.loads(data)
    if (doc.get("format") != "K4-Pat/1" or doc.get("kind") != kind or
            doc.get("sha256") != hashlib.sha256(encode(doc["rows"])).hexdigest()):
        raise ValueError("Backup type or checksum mismatch.")
    return check_rows(kind, doc["rows"])


def run(req, folder=None):
    kind, action = req["kind"], req["action"]
    if kind not in ("Messages", "Logs"):
        raise ValueError("Unknown backup type.")
    with medium(req, folder) as (root, token, name):
        initial = action in ("probe", "attachmentDrive") or (action == "browse" and not req.get("parts"))
        if not initial and token != req.get("token"):
            raise ValueError("Drive changed. Check the drive again.")
        # Compose can open from either tab. Only backups use the selected tab.
        if action == "browse":
            path = subfolder(root, req.get("parts", []))
            return dict(token=token, entries=browse(path))
        if action == "attach":
            return attach(subfolder(root, req["parts"]), req["file"], req["stamp"])
        if action == "attachmentDrive":
            return dict(token=token, free=shutil.disk_usage(root).free)
        if action == "saveFile":
            return save_attachment(root, req["file"])
        dest = root / "K4-Pat" / kind
        for p in (dest.parent, dest):
            if link(p):
                raise ValueError("Use regular USB folders.")
        free = shutil.disk_usage(root).free
        if action == "probe":
            files = sorted((p.name for p in dest.glob("*.k4pat")
                            if re.fullmatch(NAME, p.name) and not p.is_symlink()), reverse=True)
            return dict(name=name, token=token, free=free, backups=files)
        if action == "read":
            if not re.fullmatch(NAME, req["file"]):
                raise ValueError("Invalid backup name.")
            return dict(rows=read_bundle(dest / req["file"], kind))
        if action != "export":
            raise ValueError("Unknown operation.")
        rows = check_rows(kind, req["rows"])
        data = encode(dict(format="K4-Pat/1", kind=kind, rows=rows,
                           sha256=hashlib.sha256(encode(rows)).hexdigest()))
        if len(data) > min(free, LIMIT):
            raise ValueError("Not enough space or over 32 MiB. Export a smaller set.")
        dest.mkdir(parents=True, exist_ok=True)
        name = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(4) + ".k4pat"
        out = tempfile.NamedTemporaryFile(dir=dest, delete=False, suffix=".partial")
        temp = Path(out.name)
        try:
            with out:
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
            if read_bundle(temp, kind) != rows:
                raise ValueError("USB verification failed.")
            temp.rename(dest / name)
        finally:
            if temp.exists():
                temp.unlink()
        return dict(file=name, count=len(rows))


if __name__ == "__main__":
    try:
        result = run(json.load(sys.stdin.buffer), sys.argv[1] if len(sys.argv) == 2 else None)
    except Exception as error:
        result = dict(error=str(error) or "USB transfer failed.")
    sys.stdout.buffer.write(encode(result))
