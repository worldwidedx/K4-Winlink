"""Build one signed K4-Winlink release for boot and front USB installation."""
import argparse
import ast
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DIST = ROOT / "dist"
APP = DIST / "k4-pat"
NAME = "K4-Winlink"
sys.path.insert(0, str(APP))
import winlink_layout as layout
import winlink_update as updates


def archive(files, executables):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as package:
        for name in sorted(files):
            item = zipfile.ZipInfo(name)
            item.create_system = 3
            item.external_attr = (0o100755 if name in executables else 0o100644) << 16
            item.compress_type = zipfile.ZIP_STORED if name.endswith(".zip") else zipfile.ZIP_DEFLATED
            package.writestr(item, files[name])
    return stream.getvalue()


def sign(archive, key):
    """Sign offline with OpenSSL 3. The private key never enters the package."""
    body = updates.prepare(archive)
    # One-shot Ed25519 signing requires a seekable input with a known length.
    with tempfile.TemporaryDirectory() as temp:
        message = Path(temp) / "message"
        message.write_bytes(updates.DOMAIN + body)
        signature = subprocess.check_output(["openssl", "pkeyutl", "-sign", "-rawin",
                                             "-inkey", str(key), "-in", str(message)])
    signed = body + signature.hex().encode("ascii")
    # Test the real device verifier and its pinned key before replacing dist.
    version, _ = updates.verify(signed, current="v0.0.0-beta")
    if version != updates.VERSION:
        raise RuntimeError("Wrong release version.")
    return signed


def build(key, tag=updates.VERSION):
    if key.resolve().is_relative_to(ROOT):
        raise RuntimeError("Keep the private release key outside the project.")
    for name, source in (("winlink_layout.py", ROOT/"install-k4.py"),
                         ("winlink_update.py", HERE/"winlink_update.py"),
                         ("winlink_admin.py", HERE/"winlink_admin.py")):
        if (APP/name).read_bytes() != source.read_bytes():
            raise RuntimeError("Rebuild the K4 payload before packaging.")
    payload = {name:(APP/name).read_bytes() for name in layout.assets}
    sums = (APP/"SHA256SUMS").read_bytes()
    if sums != layout.manifest(payload):
        raise RuntimeError("Program inventory or checksums changed.")
    payload["SHA256SUMS"] = sums
    files = {name:(HERE/NAME/name).read_bytes().replace(b"\r\n", b"\n") for name in
             ("Install-K4-Winlink","install.sh","target_partitions.py","offline.py","README.txt")}
    files["README.txt"] = files["README.txt"].replace(b"@VERSION@", updates.VERSION.encode("ascii"))
    for name in ("README.md","OPERATING.md","BUILDING.md","UX.md","PROPAGATION.md","FEASIBILITY.md"):
        files[name] = (ROOT/name).read_bytes().replace(b"\r\n",b"\n")
    # GitHub renders relative repository links. Use the tagged copy for
    # screenshots and developer files that aren't on the rescue drive.
    tagged = ("https://github.com/worldwidedx/K4-Winlink/blob/"+tag+"/").encode()
    for name in ("README.md","BUILDING.md"):
        for prefix in (b"screenshots/",b"installer/",b"LICENSES/"):
            files[name]=files[name].replace(b"]("+prefix,b"]("+tagged+prefix)
    if any(marker in payload["xara-k4"].lower() for marker in (b"c:\\users\\",b"/users/",b"/home/")):
        raise RuntimeError("Rebuild xara-k4 with remapped source paths before publication.")
    for name in ("winlink_layout.py","winlink_update.py"):
        files[name] = payload[name]
    for name, source in {**files, **payload}.items():
        if name.endswith(".py"):
            ast.parse(source, filename=name, feature_version=(3,8))
    files["payload.zip"] = archive(payload, layout.EXECUTABLES)
    files["SHA256SUMS"] = layout.manifest(files)
    outer = archive({NAME+"/"+n:b for n,b in files.items()},
                    {NAME+"/Install-K4-Winlink",NAME+"/install.sh"})
    signed = sign(outer, key)
    with zipfile.ZipFile(io.BytesIO(signed)) as package:
        if package.testzip() is not None:
            raise RuntimeError("Archive verification failed.")
    dest = DIST/NAME
    dest.mkdir(exist_ok=True)
    if dest.is_symlink() or any(p.name not in files or p.is_symlink() or not p.is_file()
                                for p in dest.iterdir()):
        raise RuntimeError("Unexpected contents in the release folder.")
    for name, data in files.items():
        (dest/name).write_bytes(data)
    target = DIST/(NAME+"-Install.zip")
    target.write_bytes(signed)
    target.with_suffix(".zip.sha256").write_bytes((layout.sha(signed)+"  "+target.name+"\n").encode("ascii"))
    print(updates.VERSION, target, len(signed), layout.sha(signed))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sign-key", type=Path, required=True)
    parser.add_argument("--tag", default=updates.VERSION, help="GitHub tag for bundled documentation links")
    args = parser.parse_args()
    build(args.sign_key, args.tag)
