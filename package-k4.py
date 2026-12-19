"""Build a first-install archive from verified program files only."""
from pathlib import Path
from hashlib import sha256
from zipfile import ZIP_DEFLATED, ZipFile

here = Path(__file__).resolve().parent
payload = here/"dist/k4-pat"
target = here/"dist/K4-Winlink-standalone.zip"
manifest = (payload/"SHA256SUMS").read_bytes()
digest = sha256(manifest).hexdigest()
notes = f"""K4 Winlink · standalone ARDOP, VARA HF and Telnet · first install over SSH

This is a development package for a compatible K4 Linux system. It is
not a front USB firmware update. Keep an existing Winlink install intact.
No FT8 app is required. The installer reuses or provisions the K4 Fn
host and locked k4user service identity. Runtime workers run as k4user.

Extract into a new empty temporary directory on the K4. As the system
administrator run the following from the extracted directory.

python3 -I -B install-k4.py stage {digest}
python3 -I -B install-k4.py register {digest}

After a successful registration, use the next normal K4 startup to load
the Fn menu. Follow the Standalone setup section in README.md. The K4
TEST calibration keys the radio in TEST and can switch an amplifier relay.
Over-the-air operation is experimental.
"""
with ZipFile(target,"w",compression=ZIP_DEFLATED) as package:
    for line in manifest.decode().splitlines():
        expected,name = line.split()
        path = (payload/name).resolve()
        if payload.resolve() not in path.parents or sha256(path.read_bytes()).hexdigest()!=expected:
            raise ValueError("Unexpected build artifact "+name)
        package.write(path,name)
    package.writestr("SHA256SUMS",manifest)
    package.writestr("INSTALL.txt",notes)
    for name in ("install-k4.py","README.md","UX.md","FEASIBILITY.md","PROPAGATION.md"):
        package.write(here/name,name)
with ZipFile(target) as check:
    if check.testzip() is not None:
        raise ValueError("Archive verification failed")
checksum = sha256(target.read_bytes()).hexdigest()
target.with_suffix(".zip.sha256").write_text(checksum+"  "+target.name+"\n",encoding="ascii")
print(target,checksum)
