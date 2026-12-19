"""Offline system changes are limited to the selected inactive K4 filesystem."""
from pathlib import Path
import os
import shutil
import struct
import sys

STAGE = Path("/run/k4-winlink-installer")
def check_executables():
    # The Fn host and the app are built for the K4's x86-64 Linux ABI.
    # Inspect the headers without executing either factory program.
    for name in ("/usr/sbin/kui", "/usr/sbin/ksrv"):
        path = Path(name)
        if not path.is_file() or not os.access(path, os.X_OK):
            raise RuntimeError("Missing K4 executable: " + name)
        with path.open("rb") as file:
            header = file.read(64)
        if (len(header) < 64 or header[:7] != b"\x7fELF\x02\x01\x01" or
                struct.unpack_from("<HHI", header, 16) not in ((2, 62, 1), (3, 62, 1))):
            raise RuntimeError("Expected an x86-64 K4 executable: " + name + ". Nothing installed.")
    print("K4 executable architecture verified. No firmware release restriction.")



def main():
    if (os.geteuid()!=0 or Path(__file__).resolve().parent!=STAGE or
            Path("/run/systemd/private").exists() or len(sys.argv)!=2):
        raise RuntimeError("Run Install-K4-Winlink from SystemRescue.")
    os.umask(0o022)
    # The rescue shell and the K4 don't necessarily have the same sbin path.
    os.environ["PATH"]="/usr/sbin:/usr/bin:/sbin:/bin"
    sys.path.insert(0,str(STAGE))
    import winlink_layout as layout
    import winlink_update as update
    check_executables()
    action=sys.argv[1]
    if action in ("disable-ui","enable-ui"):
        host=layout.row_state()
        disabled=layout.drop.with_suffix(".conf.disabled")
        source,dest=(layout.drop,disabled) if action=="disable-ui" else (disabled,layout.drop)
        layout.require(host==source and not layout.exists(dest),"Check current custom Fn state.")
        source.rename(dest)
        print("Changed only the shared Fn startup entry. App data preserved.")
        return
    if action in ("uninstall","uninstall-row","uninstall-delete-user","uninstall-row-delete-user"):
        identity=layout.lookup_account()
        layout.require(identity is not None,"Missing limited account.")
        digest,_=layout.check_program(layout.app)
        remove_account=action.endswith("-delete-user")
        layout.uninstall(identity,digest,action.startswith("uninstall-row"),layout.others(),
                         remove_account=remove_account)
        print("Winlink and its private data removed. Other apps and USB exports kept.")
        print("Removed k4user and its private group." if remove_account else "Kept k4user.")
        return
    layout.require(action=="install","Unknown installer action.")
    for tool in ("setpriv","systemd-run","systemctl","passwd"):
        layout.require(shutil.which(tool),"Missing K4 tool "+tool)
    layout.require(any(Path(d,"ksrv.service").is_file() for d in
                       ("/lib/systemd/system","/usr/lib/systemd/system")),"Missing K4 system service.")
    files=update.read_payload((STAGE/"payload.zip").read_bytes())
    for module in ("winlink_layout.py","winlink_update.py"):
        layout.require(files[module]==(STAGE/module).read_bytes(),"Mismatched installer files.")
    if layout.exists(layout.app):
        account=layout.lookup_account()
        layout.require(account is not None,"Missing limited account on existing installation.")
        previous,_=layout.check_program(layout.app)
        changed=layout.upgrade(files,account,previous)
        print("Winlink updated." if changed else "Winlink already current. Verified.")
        print("Mail, logs, logins, preferences and calibration preserved.")
    else:
        for path in (layout.app.parent,layout.state.parent):
            if not layout.exists(path):
                path.mkdir(mode=0o755)
        layout.provision(files)
        print("Winlink installed. Open Fn after booting the internal drive.")


if __name__=="__main__":
    try:
        main()
    except (RuntimeError,OSError,ValueError) as exc:
        raise SystemExit(str(exc))

